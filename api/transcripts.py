"""轉錄 API：開始處理某個音檔、查詢進度與結果，以及網頁下拉選單用的模型與語言清單。"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

import config
import jobs
import storage
from pipeline import summary

router = APIRouter(prefix="/api", tags=["transcripts"])


class StartRequest(BaseModel):
    model: str = config.DEFAULT_SUMMARY_MODEL  # 摘要用的模型
    language: str = config.DEFAULT_LANGUAGE  # 轉錄語言，config.LANGUAGES 的代碼
    system_prompt: str = config.SUMMARY_SYSTEM_PROMPT


def _ensure_exists(name: str) -> None:
    try:
        storage.recording_path(name)
    except FileNotFoundError:
        raise HTTPException(404, "找不到音檔")


@router.get("/languages")
def list_languages():
    """轉錄可選的語言與預設值（來自 config.LANGUAGES）。"""
    return {
        "languages": [{"code": code, "label": label} for code, label in config.LANGUAGES.items()],
        "default": config.DEFAULT_LANGUAGE,
    }


@router.get("/models")
def list_models():
    """摘要可選的模型（從 Ollama gateway 取得）與預設值。"""
    try:
        models = summary.list_models()
    except Exception as e:
        raise HTTPException(502, f"無法從 gateway 取得模型清單：{e}")
    return {"models": models, "default": config.DEFAULT_SUMMARY_MODEL}


@router.get("/prompts")
def get_summary_prompts():
    """提供目前摘要預設 prompt 給網頁編輯；不會儲存網頁修改。"""
    return {
        "system_prompt": config.SUMMARY_SYSTEM_PROMPT,
    }


@router.post("/transcripts/{name}")
def start_transcript(name: str, req: StartRequest):
    """開始（或重新）處理這個音檔：轉錄 + 摘要。"""
    _ensure_exists(name)
    if req.language not in config.LANGUAGES:
        raise HTTPException(422, f"不支援的語言：{req.language}")
    jobs.submit(name, req.model, req.language, system_prompt=req.system_prompt)
    return {"status": jobs.get_status(name)}


@router.post("/transcripts/{name}/summary")
def start_summary(name: str, req: StartRequest):
    """沿用已有的逐字稿，只重跑摘要（例如換一個模型）。"""
    _ensure_exists(name)
    if not storage.has_result(name):
        raise HTTPException(409, "還沒有逐字稿，請先轉錄")
    jobs.submit(name, req.model, req.language, summary_only=True,
                system_prompt=req.system_prompt)  # 只摘要時不會用到 language
    return {"status": jobs.get_status(name)}


@router.get("/transcripts/{name}")
def get_transcript(name: str):
    """回傳處理進度；不在處理中時，一併回傳逐字稿和摘要。"""
    _ensure_exists(name)
    status = jobs.get_status(name)
    busy = status["state"] in ("queued", "running")
    return {
        "status": status,
        "result": None if busy else storage.load_result(name),
        "summary": None if busy else storage.load_summary(name),
    }
