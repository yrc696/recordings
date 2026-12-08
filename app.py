"""程式進入點：建立 FastAPI app，掛上 API 與網頁。

啟動：python app.py
"""
import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

import config
from api import recordings, transcripts

config.RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
config.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
config.SUMMARIES_DIR.mkdir(parents=True, exist_ok=True)
config.FAILED_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


class _HidePolling(logging.Filter):
    """網頁每 2 秒查一次進度，成功的 GET /api/... 不印，終端機才看得到處理步驟。"""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        return not ('"GET /api/' in message and '" 200' in message)


class _NoCacheStaticFiles(StaticFiles):
    """網頁檔案每次都跟 server 確認有沒有新版，更新 static/ 後不會卡在瀏覽器快取的舊版。"""

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    # uvicorn 啟動時才設定好 logger，所以在這裡加 filter
    logging.getLogger("uvicorn.access").addFilter(_HidePolling())
    yield


app = FastAPI(title="錄音分人轉文字", lifespan=lifespan)
app.include_router(recordings.router)
app.include_router(transcripts.router)
app.mount("/static", _NoCacheStaticFiles(directory=config.BASE_DIR / "static"), name="static")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/static/record.html")


if __name__ == "__main__":
    ssl = {}
    if config.SSL_CERTFILE.exists() and config.SSL_KEYFILE.exists():
        ssl = {"ssl_certfile": str(config.SSL_CERTFILE), "ssl_keyfile": str(config.SSL_KEYFILE)}
    print(f"啟動於 {'https' if ssl else 'http'}://{config.HOST}:{config.PORT}")
    uvicorn.run(app, host=config.HOST, port=config.PORT, **ssl)
