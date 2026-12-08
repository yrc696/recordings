"""音檔轉檔與讀取。分人與 ASR 模型都吃 16kHz 單聲道 wav。"""
import subprocess
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000


def to_wav16k(src: Path, dst: Path) -> Path:
    """用 ffmpeg 把任何音檔轉成 16kHz 單聲道 16-bit wav。"""
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(src),
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
        str(dst),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg 轉檔失敗：{result.stderr.strip()}")
    return dst


def read_wav16k(path: Path) -> np.ndarray:
    """讀取 to_wav16k 產生的檔案，回傳 -1～1 的 float32 陣列。"""
    with wave.open(str(path)) as f:
        if f.getframerate() != SAMPLE_RATE or f.getnchannels() != 1 or f.getsampwidth() != 2:
            raise ValueError("音檔必須是 16kHz 單聲道 16-bit wav")
        raw = f.readframes(f.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
