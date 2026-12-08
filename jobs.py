"""背景工作：處理音檔要花幾分鐘，所以丟到背景執行，網頁再來查進度。

一個工作分兩階段：
  1. 轉錄（pipeline/runner.py，步驟見 runner.STEPS）→ data/results/
  2. 摘要（pipeline/summary.py）→ data/summaries/
摘要失敗不會讓轉錄結果不見，只會記在 summary_error，之後可以單獨重跑摘要。

一次只跑一個工作（模型共用同一張 GPU），其他的排隊。
進度只存在記憶體，重啟後消失；但完成的結果已存成檔案，不會不見。
"""
import logging
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import storage
from pipeline import runner, summary

FULL_STEPS = [*runner.STEPS, "摘要"]
SUMMARY_STEPS = ["摘要"]

log = logging.getLogger("uvicorn.error")  # 借用 uvicorn 的 logger，訊息才會印在終端機
_executor = ThreadPoolExecutor(max_workers=1)
_lock = threading.Lock()
_status: dict[str, dict] = {}  # 檔名 → 狀態，欄位見 _new_status()


def _new_status(state: str) -> dict:
    return {
        "state": state,  # none（沒處理過）/ queued / running / done / error
        "step": None,  # 目前步驟名稱
        "step_index": None,  # 目前是第幾步（從 0 開始）
        "step_total": None,  # 總共幾步
        "progress": None,  # 目前步驟的完成比例 0～1；無法得知時是 None
        "step_started": None,  # 目前步驟開始的時間（time.time()）
        "error": None,
        "summary_error": None,
    }


def submit(name: str, model: str, language: str, summary_only: bool = False,
           system_prompt: str | None = None) -> None:
    """排入轉錄或摘要工作；prompt 僅供這次工作使用，不會保存成預設。"""
    with _lock:
        if _status.get(name, {}).get("state") in ("queued", "running"):
            return  # 已經在處理，不重複送
        _status[name] = _new_status("queued")
    _executor.submit(_run, name, model, language, summary_only, system_prompt)


def is_busy(name: str) -> bool:
    with _lock:
        return _status.get(name, {}).get("state") in ("queued", "running")


def forget(name: str) -> None:
    """檔案刪除後，清掉記憶體裡的狀態。"""
    with _lock:
        _status.pop(name, None)


def get_status(name: str) -> dict:
    """回傳狀態，另外算好 step_elapsed（目前步驟已經過幾秒）給網頁顯示。"""
    with _lock:
        status = dict(_status[name]) if name in _status else None
    if status is None:
        status = _new_status("done" if storage.has_result(name) else "none")
    started = status.pop("step_started")
    status["step_elapsed"] = round(time.time() - started) if started else None
    return status


def _available_memory() -> str:
    """系統剩餘可用記憶體（Spark 的 CPU/GPU 共用同一塊），印在 log 方便查被系統強制結束的原因。"""
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return f"{int(line.split()[1]) / 1024 / 1024:.1f} GB"
    except OSError:
        pass
    return "未知"


def _update(name: str, **fields) -> None:
    with _lock:
        _status[name].update(fields)


def _run(name: str, model: str, language: str, summary_only: bool,
         system_prompt: str | None) -> None:
    steps = SUMMARY_STEPS if summary_only else FULL_STEPS
    job_started = time.time()

    def enter_step(step: str) -> None:
        log.info("[%s] 第 %d/%d 步：%s（可用記憶體 %s）",
                 name, steps.index(step) + 1, len(steps), step, _available_memory())
        _update(name, step=step, step_index=steps.index(step), step_total=len(steps),
                progress=None, step_started=time.time())

    def set_progress(fraction: float) -> None:
        log.info("[%s] 進度 %d%%（可用記憶體 %s）", name, round(fraction * 100), _available_memory())
        _update(name, progress=fraction)

    _update(name, state="running")

    # 階段 1：轉錄
    try:
        if summary_only:
            result = storage.load_result(name)
            if result is None:
                raise RuntimeError("還沒有逐字稿，請先轉錄")
        else:
            result = runner.run(storage.recording_path(name), language, enter_step, set_progress)
            storage.save_result(name, result)
    except Exception as e:
        traceback.print_exc()
        _update(name, **{**_new_status("error"), "error": str(e)})
        return

    # 階段 2：摘要
    enter_step("摘要")
    summary_error = None
    try:
        storage.save_summary(name, summary.summarize(
            name, result["utterances"], model, system_prompt=system_prompt,
        ))
    except Exception as e:
        traceback.print_exc()
        summary_error = str(e)

    _update(name, **{**_new_status("done"), "summary_error": summary_error})
    log.info("[%s] 完成，共 %d 秒", name, round(time.time() - job_started))
