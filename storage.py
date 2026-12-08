"""檔案存取：錄音檔、結果檔、摘要檔的路徑、命名、讀寫都在這裡處理。"""
import csv
import json
import zipfile
from datetime import datetime
from pathlib import Path

import config


def new_recording_name() -> str:
    """新錄音的檔名主體，例如 2026-11-30_14-05-33。"""
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def list_recordings() -> list[Path]:
    """列出所有錄音檔，依修改時間新的排前面（上傳的檔案檔名不一定是日期，所以不用檔名排）。"""
    files = [
        p for p in config.RECORDINGS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in config.AUDIO_EXTENSIONS
    ]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


def delete_recording(name: str) -> None:
    """刪除錄音檔，以及它的逐字稿和摘要（JSON、CSV）。錄音不存在時丟出 FileNotFoundError。"""
    recording_path(name).unlink()
    for path in (_result_path(name), _summary_path(name, "json"), _summary_path(name, "csv")):
        path.unlink(missing_ok=True)


def rename_recording(name: str, new_stem: str) -> str:
    """把錄音改名（副檔名不變），逐字稿和摘要跟著改名。回傳新檔名。

    錄音不存在時丟出 FileNotFoundError；新名稱不合法或已被使用時丟出 ValueError。
    """
    old_path = recording_path(name)
    new_stem = new_stem.strip()
    if not new_stem or any(c in new_stem for c in '/\\\0') or new_stem.startswith("."):
        raise ValueError("名稱不能是空的，也不能有 / 或 \\，不能用 . 開頭")
    new_name = new_stem + old_path.suffix
    if new_name == name:
        return name
    new_path = config.RECORDINGS_DIR / new_name
    if new_path.exists() or _summary_path(new_name, "json").exists():
        raise ValueError(f"「{new_stem}」已經有人用了，請換一個名稱")

    old_path.rename(new_path)  # rename 會保留修改時間，清單順序不變
    _rename_json(_result_path(name), _result_path(new_name), new_name)
    _rename_json(_summary_path(name, "json"), _summary_path(new_name, "json"), new_name)
    old_csv = _summary_path(name, "csv")
    if old_csv.is_file():
        old_csv.rename(_summary_path(new_name, "csv"))
    return new_name


def _rename_json(old: Path, new: Path, new_name: str) -> None:
    """搬移結果或摘要 JSON，並把裡面記的音檔名稱（audio 欄位）改成新的。"""
    if not old.is_file():
        return
    data = json.loads(old.read_text(encoding="utf-8"))
    data["audio"] = new_name
    new.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    old.unlink()


def build_zip(name: str, dst: Path) -> None:
    """把一個錄音的所有檔案打包成 zip：音檔、逐字稿（JSON 和好讀的 TXT）、摘要（JSON 和 CSV）。

    錄音不存在時丟出 FileNotFoundError。
    """
    audio = recording_path(name)
    stem = audio.stem
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(audio, audio.name)
        result = load_result(name)
        if result:
            z.write(_result_path(name), f"{stem}_逐字稿.json")
            z.writestr(f"{stem}_逐字稿.txt", _transcript_text(result))
        for ext in ("json", "csv"):
            path = _summary_path(name, ext)
            if path.is_file():
                z.write(path, f"{stem}_摘要.{ext}")


def _transcript_text(result: dict) -> str:
    """逐字稿轉成一行一句的純文字：[mm:ss] speaker_0：內容"""
    lines = []
    for u in result["utterances"]:
        m, s = divmod(int(u["start"]), 60)
        lines.append(f"[{m:02d}:{s:02d}] {u['speaker']}：{u['text']}")
    return "\n".join(lines) + "\n"


def recording_path(name: str) -> Path:
    """取得錄音檔路徑。檔名不合法或不存在時丟出 FileNotFoundError。"""
    if Path(name).name != name:  # 擋掉 ../ 之類的路徑
        raise FileNotFoundError(name)
    path = config.RECORDINGS_DIR / name
    if not path.is_file():
        raise FileNotFoundError(name)
    return path


def _result_path(name: str) -> Path:
    return config.RESULTS_DIR / f"{name}.json"


def has_result(name: str) -> bool:
    return _result_path(name).is_file()


def save_result(name: str, result: dict) -> None:
    _result_path(name).write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def load_result(name: str) -> dict | None:
    path = _result_path(name)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


# ── 摘要：data/summaries/<日期_時間>.json 與 .csv ──

def _summary_path(name: str, ext: str) -> Path:
    return config.SUMMARIES_DIR / f"{Path(name).stem}.{ext}"


def save_summary(name: str, summary: dict) -> None:
    """存成兩份：JSON 給程式和網頁讀，CSV 給 Excel 開（一項結論一列）。"""
    _summary_path(name, "json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # utf-8-sig：Excel 才不會把中文顯示成亂碼
    with _summary_path(name, "csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["編號", "結論", "相關說話者"])
        for item in summary["items"]:
            writer.writerow([item["編號"], item["結論"], "、".join(item["相關說話者"])])


def load_summary(name: str) -> dict | None:
    path = _summary_path(name, "json")
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))
