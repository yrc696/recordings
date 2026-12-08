"""流程中傳遞的資料型別。時間單位都是秒。"""
from dataclasses import dataclass


@dataclass
class Segment:
    """分人結果：某段時間是誰在講。"""
    start: float
    end: float
    speaker: str


@dataclass
class Word:
    """ASR 結果：一個字（詞）和它的時間。"""
    start: float
    end: float
    text: str


@dataclass
class Utterance:
    """最終結果：某人講的一句話。"""
    speaker: str
    start: float
    end: float
    text: str
