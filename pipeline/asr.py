"""語音轉文字：用 Whisper 轉出每個字和它的時間戳記。

流程：
  1. chunking.py 依分人結果決定怎麼切段（每段 ≤ config.ASR_CHUNK_SEC 秒）
  2. 每次送 config.ASR_BATCH_SIZE 段給 Whisper，做完一批就回報一次進度
  3. 把每段裡的字的時間，加上該段的開始時間，換回整段音檔的時間

支援兩種後端（在 config.ASR_BACKEND 切換），輸出格式相同：list[Word]。
模型第一次使用時才載入，之後常駐記憶體。
"""
from pathlib import Path
from typing import Callable

import numpy as np

import config
from pipeline import chunking
from pipeline.audio import SAMPLE_RATE, read_wav16k
from pipeline.schema import Segment, Word

_model = None


def transcribe(
    wav: Path,
    segments: list[Segment],
    language: str,
    on_progress: Callable[[float], None] = lambda fraction: None,
) -> list[Word]:
    """language 是 config.LANGUAGES 的代碼（"auto" = 自動偵測）；on_progress 會收到 0～1 的完成比例。"""
    audio = read_wav16k(wav)
    chunks = chunking.plan_chunks(segments, len(audio) / SAMPLE_RATE, config.ASR_CHUNK_SEC)
    backend = _backend()
    whisper_language = None if language == "auto" else language  # Whisper 用 None 表示自動偵測

    words: list[Word] = []
    batch_size = config.ASR_BATCH_SIZE
    for i in range(0, len(chunks), batch_size):
        batch = chunks[i:i + batch_size]
        arrays = [audio[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)] for start, end in batch]
        for (offset, _end), chunk_words in zip(batch, backend(arrays, whisper_language)):
            words.extend(
                Word(start=w.start + offset, end=w.end + offset, text=w.text) for w in chunk_words
            )
        on_progress(min(i + batch_size, len(chunks)) / len(chunks))
    return words


def _backend() -> Callable[[list[np.ndarray], str | None], list[list[Word]]]:
    if config.ASR_BACKEND == "faster-whisper":
        return _transcribe_faster_whisper
    if config.ASR_BACKEND == "transformers":
        return _transcribe_transformers
    raise ValueError(f"未知的 ASR_BACKEND：{config.ASR_BACKEND}")


# ── 以下兩個後端：輸入一批音訊片段和語言（None = 自動），回傳每段各自的字（時間從該段開頭算）──

def _transcribe_transformers(arrays: list[np.ndarray], language: str | None) -> list[list[Word]]:
    global _model
    if _model is None:
        import torch
        from transformers import pipeline

        _model = pipeline(
            "automatic-speech-recognition",
            model=config.WHISPER_MODEL_HF,
            dtype=torch.float16,
            device="cuda:0",
        )

    generate_kwargs = {"task": "transcribe"}
    if language:
        generate_kwargs["language"] = language

    outputs = _model(
        [{"raw": a, "sampling_rate": SAMPLE_RATE} for a in arrays],
        batch_size=len(arrays),
        return_timestamps="word",  # 對齊分人結果需要每個字的時間
        generate_kwargs=generate_kwargs,
    )
    results = []
    for output in outputs:
        words = []
        for chunk in output["chunks"]:
            start, end = chunk["timestamp"]
            start = start or 0.0
            words.append(Word(start=start, end=end if end is not None else start, text=chunk["text"]))
        results.append(words)
    return results


def _transcribe_faster_whisper(arrays: list[np.ndarray], language: str | None) -> list[list[Word]]:
    global _model
    if _model is None:
        from faster_whisper import WhisperModel

        _model = WhisperModel(config.WHISPER_MODEL_FASTER, device="cuda", compute_type="float16")

    results = []
    for a in arrays:
        segments, _info = _model.transcribe(
            a,
            language=language,
            initial_prompt=config.INITIAL_PROMPT if language == "zh" else None,  # 繁體提示只在中文時用
            word_timestamps=True,
            condition_on_previous_text=False,
        )
        results.append([Word(start=w.start, end=w.end, text=w.word) for s in segments for w in (s.words or [])])
    return results
