"""分人：用 NVIDIA Nemotron 3 Diarization 找出「幾秒到幾秒是誰在講」。

模型第一次使用時才載入，之後常駐記憶體。
"""
from pathlib import Path

import config
from pipeline.schema import Segment

_model = None


def _load_model():
    global _model
    if _model is None:
        from nemo.collections.asr.models import SortformerEncLabelModel

        _model = SortformerEncLabelModel.from_pretrained(config.DIARIZATION_MODEL)
        _model.eval()

        # 串流參數，數值照官方 model card
        modules = _model.sortformer_modules
        modules.chunk_len = config.DIAR_CHUNK_LEN
        modules.chunk_right_context = config.DIAR_CHUNK_RIGHT_CONTEXT
        modules.fifo_len = config.DIAR_FIFO_LEN
        modules.spkcache_update_period = config.DIAR_SPKCACHE_UPDATE_PERIOD
        _model._check_streaming_parameters()
    return _model


def diarize(wav: Path) -> list[Segment]:
    model = _load_model()
    output = model.diarize(audio=[str(wav)], batch_size=1)
    segments = [_parse(item) for item in output[0]]  # output[0] = 第一個（唯一）檔案
    return sorted(segments, key=lambda s: s.start)


def _parse(item) -> Segment:
    """NeMo 回傳的每一段通常是字串 "0.240 4.320 speaker_0"，也相容 tuple/list。"""
    start, end, speaker = item.split() if isinstance(item, str) else item[:3]
    speaker = str(speaker)
    if speaker.isdigit():
        speaker = f"speaker_{speaker}"
    return Segment(start=float(start), end=float(end), speaker=speaker)
