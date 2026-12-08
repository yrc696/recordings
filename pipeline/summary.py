"""摘要：把逐字稿送到同台 server 的 Ollama gateway，整理成一項一項的結論。"""
import re
from datetime import datetime

import requests

import config

# prompt 寫在 config.py 的 SUMMARY_SYSTEM_PROMPT / SUMMARY_USER_PROMPT


def list_models() -> list[str]:
    """gateway 上可用的模型名稱（gateway 的 /models 轉發 Ollama /api/tags）。"""
    response = requests.get(f"{config.GATEWAY_URL}/models", timeout=10)
    _check(response)
    return sorted(m["name"] for m in response.json().get("models", []))


def summarize(audio_name: str, utterances: list[dict], model: str,
              system_prompt: str | None = None) -> dict:
    """回傳可直接存檔的摘要。utterances 是轉錄結果裡的同名欄位。"""
    items = _ask_llm(_format_transcript(utterances), model, system_prompt) if utterances else []
    return {
        "audio": audio_name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "model": model,
        "items": [{"編號": i, **item} for i, item in enumerate(items, 1)],
    }


def _format_transcript(utterances: list[dict]) -> str:
    """轉成模型好讀的格式：[01:23] speaker_0：內容"""
    lines = []
    for u in utterances:
        minutes, seconds = divmod(int(u["start"]), 60)
        lines.append(f"[{minutes:02d}:{seconds:02d}] {u['speaker']}：{u['text']}")
    return "\n".join(lines)


def _ask_llm(transcript: str, model: str, system_prompt: str | None = None) -> list[dict]:
    response = requests.post(
        f"{config.GATEWAY_URL}/v1/chat/completions",
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt if system_prompt is not None else config.SUMMARY_SYSTEM_PROMPT},
                {"role": "user", "content": config.SUMMARY_USER_PROMPT.format(transcript=transcript)},
            ],
            "temperature": 0.0,
            "max_tokens": config.SUMMARY_MAX_TOKENS,
            "length": config.SUMMARY_CTX_LEN,
            "timeout": config.SUMMARY_TIMEOUT,
        },
        timeout=config.SUMMARY_TIMEOUT + 30,
    )
    _check(response)
    content = response.json()["choices"][0]["message"]["content"]
    return _parse_items(content)


def _check(response: requests.Response) -> None:
    if not response.ok:
        raise RuntimeError(f"Gateway 錯誤 {response.status_code}：{response.text[:300]}")


# 一行結論的開頭：「- 」「* 」「• 」或「1. 」「1、」，模型偶爾不照範例用 -，都接受
_BULLET = re.compile(r"^\s*(?:[-*•‧·]|\d+[.、)])\s*")
_SPEAKER = re.compile(r"speaker_\d+")


def _parse_items(content: str) -> list[dict]:
    """解析模型輸出，每行一項：「- 結論｜speaker_0, speaker_1」。

    沒有項目符號的行（模型多寫的標題、說明）直接略過。
    """
    if content.strip() in ("無", "無。", ""):
        return []

    items = []
    for line in content.splitlines():
        if not _BULLET.match(line):
            continue
        text = _BULLET.sub("", line, count=1).strip()
        # 用最後一個分隔符切開，結論文字裡就算有「|」也不會切錯
        conclusion, sep, speakers_part = text.replace("|", "｜").rpartition("｜")
        if not sep:  # 模型沒寫說話者
            conclusion, speakers_part = text, ""
        conclusion = conclusion.strip()
        if conclusion:
            items.append({"結論": conclusion, "相關說話者": _SPEAKER.findall(speakers_part)})

    if not items:
        raise ValueError(f"模型輸出的格式看不懂：{content[:300]!r}")
    return items
