"""所有可調整的設定都集中在這裡，其他檔案只讀取、不寫死數值。"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# ── 伺服器 ───────────────────────────────────────────────
HOST = "0.0.0.0"
PORT = 8002

# 瀏覽器只允許在 https 或 localhost 使用麥克風。
# 這兩個檔案存在時會自動用 https 啟動（產生方式見 README）。
SSL_CERTFILE = BASE_DIR / "certs" / "cert.pem"
SSL_KEYFILE = BASE_DIR / "certs" / "key.pem"

# ── 資料夾 ───────────────────────────────────────────────
RECORDINGS_DIR = BASE_DIR / "data" / "recordings"  # 錄音檔，以「日期_時間」命名
RESULTS_DIR = BASE_DIR / "data" / "results"  # 轉錄結果 JSON
SUMMARIES_DIR = BASE_DIR / "data" / "summaries"  # 結論摘要（JSON + CSV），檔名同錄音的日期_時間
FAILED_UPLOADS_DIR = BASE_DIR / "data" / "failed_uploads"  # 轉檔失敗的原始上傳檔，留著除錯用
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".webm"}
RECENT_DAYS = 7  # 轉錄頁預設只列出幾天內的錄音（依檔案修改時間），按「顯示全部」才列出全部

# ── 分人（Speaker Diarization）───────────────────────────
DIARIZATION_MODEL = "nvidia/Nemotron-3-Diarization"  # 最多 8 人
# 串流參數（照官方 model card）；需要 NeMo GitHub main 版，PyPI 3.0.0 不支援這個模型
DIAR_CHUNK_LEN = 340
DIAR_CHUNK_RIGHT_CONTEXT = 40
DIAR_FIFO_LEN = 40
DIAR_SPKCACHE_UPDATE_PERIOD = 300

# ── 語音轉文字（ASR）────────────────────────────────────
# "faster-whisper"：較快、較省記憶體。但 PyPI 上 ARM（aarch64）版的 CTranslate2 只有 CPU，
#                   Spark 上要用 GPU 必須自己從原始碼編譯 CTranslate2（CUDA 13）

# "transformers"   ：Hugging Face 版 Whisper，用 PyTorch，ARM 上較不會有相容問題
ASR_BACKEND = "transformers"  # Spark 上 ctranslate2 抓不到 CUDA，所以用這個
WHISPER_MODEL_FASTER = "large-v3"  # faster-whisper 用的模型名稱
WHISPER_MODEL_HF = "openai/whisper-large-v3"  # transformers 用的模型名稱
# 網頁上「語言」下拉選單的選項：代碼 → 顯示名稱。代碼會直接傳給 Whisper，"auto" 代表自動偵測。
# 要加英文就加一行 "en": "English"。
LANGUAGES = {
    "zh": "中文",
    "auto": "自動偵測",
}
DEFAULT_LANGUAGE = "zh"
INITIAL_PROMPT = "以下是繁體中文的逐字稿。"  # 選中文時引導輸出繁體（僅 faster-whisper 使用；transformers 後端不會用到）

# 依分人結果，在沒人講話的空檔把音檔切成小段，一段一段轉（可以顯示進度，也不會把靜音送進 Whisper）
ASR_CHUNK_SEC = 28  # 每段上限秒數；Whisper 一次最多看 30 秒
ASR_BATCH_SIZE = 2  # 一次送幾段進 GPU；每做完一批更新一次進度。越大越快但越吃記憶體

# ── 對齊 ─────────────────────────────────────────────────
# 同一人連續講話，中間停頓超過這個秒數就切成新的一句
MAX_PAUSE_SEC = 1.5

# ── 摘要（透過同台 server 的 Ollama gateway）────────────────
GATEWAY_URL = "http://localhost:8000"  # 用到 /v1/chat/completions 和 /models
DEFAULT_SUMMARY_MODEL = "gemma4:e4b-original"  # 網頁下拉選單的預設值（微調過的 gemma4:e4b 不適合摘要）
SUMMARY_CTX_LEN = 32768  # 逐字稿很長時要夠大（傳給 gateway 的 length = num_ctx）
SUMMARY_MAX_TOKENS = 2048
SUMMARY_TIMEOUT = 600  # 秒

# 摘要的 system prompt。
# 用「一行一項」的純文字格式，不用 JSON：小模型寫 JSON 常漏逗號、引號沒跳脫，整份就解析失敗。
# 注意：pipeline/summary.py 的解析程式靠「- 」開頭和「｜」分隔，改格式要一起改。
SUMMARY_SYSTEM_PROMPT = """你是會議紀錄助理，根據逐字稿整理出結論。
規則：
- 每一項只寫一個結論，用一句完整的繁體中文句子。
- 只根據逐字稿內容，不要推測或補充逐字稿沒有的資訊。
- 每行一項，行首用「- 」開頭。
- 結論後面用「｜」接上提出或決定這個結論的說話者代號（例如 speaker_0），多人用逗號分隔。
- 不要輸出標題、說明或其他文字。
- 沒有任何結論時只輸出「無」。
格式範例：
- 預算在下週五前定案。｜speaker_0
- 新功能延到下一季再上線。｜speaker_1, speaker_2"""

# 摘要的 user 訊息：{transcript} 會換成逐字稿，每行格式是「[01:23] speaker_0：內容」
SUMMARY_USER_PROMPT = "逐字稿：\n{transcript}"
