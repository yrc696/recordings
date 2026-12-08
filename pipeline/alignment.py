"""對齊：把 ASR 的每個字，依時間對到分人結果，判斷是誰講的，再合併成句子。"""
import config
from pipeline.schema import Segment, Utterance, Word


def assign_speakers(words: list[Word], segments: list[Segment]) -> list[Utterance]:
    labeled = [(word, _speaker_of(word, segments)) for word in words]
    return _merge_into_utterances(labeled)


def _speaker_of(word: Word, segments: list[Segment]) -> str:
    """跟這個字時間重疊最多的說話者；都沒重疊就找時間最近的那段。"""
    if not segments:
        return "unknown"

    best_speaker, best_overlap = None, 0.0
    for seg in segments:
        overlap = min(word.end, seg.end) - max(word.start, seg.start)
        if overlap > best_overlap:
            best_speaker, best_overlap = seg.speaker, overlap
    if best_speaker is not None:
        return best_speaker

    middle = (word.start + word.end) / 2
    return min(segments, key=lambda seg: _distance(middle, seg)).speaker


def _distance(t: float, seg: Segment) -> float:
    if seg.start <= t <= seg.end:
        return 0.0
    return min(abs(t - seg.start), abs(t - seg.end))


def _merge_into_utterances(labeled: list[tuple[Word, str]]) -> list[Utterance]:
    """同一人連續的字合成一句；換人或停頓太久就開新的一句。"""
    utterances: list[Utterance] = []
    for word, speaker in labeled:
        last = utterances[-1] if utterances else None
        if last and last.speaker == speaker and word.start - last.end <= config.MAX_PAUSE_SEC:
            last.text += word.text
            last.end = word.end
        else:
            utterances.append(Utterance(speaker=speaker, start=word.start, end=word.end, text=word.text))

    for u in utterances:
        u.text = u.text.strip()
    return utterances
