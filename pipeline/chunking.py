"""切段：依分人結果，決定要把音檔切成哪些小段送給 Whisper。

原則：
- 只送有人講話的部分（靜音不送，減少 Whisper 亂編句子）
- 盡量在沒人講話的空檔切，避免把一句話切成兩半
- 每段不超過 max_len 秒（Whisper 一次最多看 30 秒）；一直有人講話超過 max_len 才硬切
"""
from pipeline.schema import Segment

PAD_SEC = 0.2  # 每段講話前後多留一點，避免切掉字頭字尾
MERGE_GAP_SEC = 0.5  # 兩段講話間隔小於這個秒數，視為同一段
JOIN_GAP_SEC = 3.0  # 兩段講話間隔小於這個秒數，才併進同一個 chunk（避免 chunk 裡夾一大段靜音）
MIN_LEN_SEC = 0.1  # 太短的片段直接略過


def plan_chunks(segments: list[Segment], duration: float, max_len: float) -> list[tuple[float, float]]:
    """回傳 [(開始秒數, 結束秒數), ...]。分人沒找到任何人講話時，整段固定切。"""
    if not segments:
        return _fixed_windows(0.0, duration, max_len)

    chunks: list[tuple[float, float]] = []
    for start, end in _speech_regions(segments, duration):
        if chunks:
            last_start, last_end = chunks[-1]
            if start - last_end <= JOIN_GAP_SEC and end - last_start <= max_len:
                chunks[-1] = (last_start, end)  # 併進上一個 chunk
                continue
        chunks.extend(_fixed_windows(start, end, max_len))
    return chunks


def _speech_regions(segments: list[Segment], duration: float) -> list[tuple[float, float]]:
    """把所有說話者的片段合併成「有人在講話」的時間區間（不分是誰）。"""
    spans = sorted(
        (max(0.0, s.start - PAD_SEC), min(duration, s.end + PAD_SEC)) for s in segments
    )
    regions = [list(spans[0])]
    for start, end in spans[1:]:
        if start - regions[-1][1] <= MERGE_GAP_SEC:
            regions[-1][1] = max(regions[-1][1], end)
        else:
            regions.append([start, end])
    return [(s, e) for s, e in regions if e - s >= MIN_LEN_SEC]


def _fixed_windows(start: float, end: float, max_len: float) -> list[tuple[float, float]]:
    """把 [start, end] 每 max_len 秒硬切一刀。"""
    windows = []
    t = start
    while end - t >= MIN_LEN_SEC:
        windows.append((t, min(t + max_len, end)))
        t += max_len
    return windows
