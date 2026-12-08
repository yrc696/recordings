"""總流程：轉檔 → 分人 → 語音轉文字 → 對齊。要了解整體流程，從這裡看起。"""
import tempfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Callable

from pipeline import alignment, asr, audio, diarization

STEPS = ["轉檔", "分人", "語音轉文字", "對齊"]  # 進度條用，順序要和下面 run() 一致


def run(
    audio_path: Path,
    language: str,
    on_step: Callable[[str], None] = lambda step: None,
    on_progress: Callable[[float], None] = lambda fraction: None,
) -> dict:
    """處理一個音檔，回傳可直接存成 JSON 的結果。

    language：config.LANGUAGES 的代碼（"auto" = 自動偵測）
    on_step：進入下一步時呼叫，參數是 STEPS 裡的名稱
    on_progress：目前這一步的完成比例（0～1），只有語音轉文字會回報
    """
    with tempfile.TemporaryDirectory() as tmp:
        on_step("轉檔")
        wav = audio.to_wav16k(audio_path, Path(tmp) / "audio.wav")

        on_step("分人")
        segments = diarization.diarize(wav)

        on_step("語音轉文字")
        words = asr.transcribe(wav, segments, language, on_progress)

    on_step("對齊")
    utterances = alignment.assign_speakers(words, segments)

    return {
        "audio": audio_path.name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "language": language,
        "speakers": sorted({s.speaker for s in segments}),
        "utterances": [asdict(u) for u in utterances],  # 最終結果
        "segments": [asdict(s) for s in segments],  # 原始分人結果（除錯用）
        "words": [asdict(w) for w in words],  # 原始 ASR 結果（除錯用）
    }
