"""錄音檔 API：上傳、列出、播放、打包下載、改名、刪除。"""
import logging
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

import config
import jobs
import storage
from pipeline import audio

router = APIRouter(prefix="/api/recordings", tags=["recordings"])
log = logging.getLogger("uvicorn.error")  # 借用 uvicorn 的 logger，訊息才會印在終端機


@router.post("")
def upload_recording(file: UploadFile):
    """接收瀏覽器錄好的音檔，以「日期_時間」命名，轉成 wav 存檔。"""
    name = storage.new_recording_name()
    # 保留瀏覽器給的副檔名（.webm / .ogg / .m4a），讓 ffmpeg 比較好判斷格式
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in config.AUDIO_EXTENSIONS:
        suffix = ".webm"
    raw_path = config.FAILED_UPLOADS_DIR / f"{name}{suffix}"
    wav_path = config.RECORDINGS_DIR / f"{name}.wav"

    with raw_path.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    size = raw_path.stat().st_size
    info = f"大小 {size} bytes，格式 {file.content_type}"
    log.info("收到錄音 %s：%s", raw_path.name, info)

    if size == 0:
        raw_path.unlink()
        raise HTTPException(400, f"收到的錄音是空的（{info}）")
    try:
        audio.to_wav16k(raw_path, wav_path)
    except RuntimeError as e:
        # 失敗的原始檔留在 data/failed_uploads/，方便用 ffprobe 檢查
        raise HTTPException(400, f"{e}（{info}，原始檔保留在 data/failed_uploads/{raw_path.name}）")

    raw_path.unlink()
    return {"name": wav_path.name}


@router.get("")
def list_recordings(all: bool = False):
    """預設只列出 config.RECENT_DAYS 天內的錄音；all=true 列出全部。"""
    files = storage.list_recordings()
    if not all:
        cutoff = time.time() - config.RECENT_DAYS * 86400
        files_shown = [p for p in files if p.stat().st_mtime >= cutoff]
    else:
        files_shown = files
    return {
        "recordings": [
            {
                "name": p.name,
                "modified": datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                "has_result": storage.has_result(p.name),
            }
            for p in files_shown
        ],
        "total": len(files),  # 全部共幾個（「顯示全部」按鈕用）
        "recent_days": config.RECENT_DAYS,
    }


@router.delete("/{name}")
def delete_recording(name: str):
    """刪除錄音檔和它的逐字稿、摘要。處理中的檔案不能刪。"""
    if jobs.is_busy(name):
        raise HTTPException(409, "這個檔案正在處理中，請等處理完再刪除")
    try:
        storage.delete_recording(name)
    except FileNotFoundError:
        raise HTTPException(404, "找不到音檔")
    jobs.forget(name)
    log.info("已刪除 %s（含逐字稿與摘要）", name)
    return {"deleted": name}


class RenameRequest(BaseModel):
    new_name: str  # 不含副檔名，副檔名維持原本的


@router.post("/{name}/rename")
def rename_recording(name: str, req: RenameRequest):
    """改名錄音檔，逐字稿和摘要跟著改。處理中的檔案不能改。"""
    if jobs.is_busy(name):
        raise HTTPException(409, "這個檔案正在處理中，請等處理完再改名")
    try:
        new_name = storage.rename_recording(name, req.new_name)
    except FileNotFoundError:
        raise HTTPException(404, "找不到音檔")
    except ValueError as e:
        raise HTTPException(400, str(e))
    jobs.forget(name)
    log.info("已改名 %s → %s", name, new_name)
    return {"name": new_name}


@router.get("/{name}/download")
def download_recording(name: str):
    """把音檔、逐字稿、摘要打包成一個 zip 下載。"""
    fd, tmp = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    tmp = Path(tmp)
    try:
        storage.build_zip(name, tmp)
    except FileNotFoundError:
        tmp.unlink(missing_ok=True)
        raise HTTPException(404, "找不到音檔")
    # 傳完之後刪掉暫存的 zip
    return FileResponse(tmp, filename=f"{Path(name).stem}.zip", media_type="application/zip",
                        background=BackgroundTask(tmp.unlink, missing_ok=True))


@router.get("/{name}")
def get_recording(name: str):
    """回傳音檔本身，給網頁播放器用。"""
    try:
        return FileResponse(storage.recording_path(name))
    except FileNotFoundError:
        raise HTTPException(404, "找不到音檔")
