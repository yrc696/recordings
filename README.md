# 錄音分人轉文字

在網頁上錄音，選一個音檔後自動分出「誰在什麼時候說了什麼」。全部在地端（DGX Spark）執行，port 8002。

## 整體流程

```
瀏覽器錄音 ──上傳──▶ data/recordings/2026-11-30_14-05-33.wav
                              │
                     在轉錄頁選取並按下處理
                              ▼
   ┌───────────── pipeline/runner.py ─────────────┐
   │ 1. audio.py        轉成 16kHz 單聲道 wav       │
   │ 2. diarization.py  分人：幾秒到幾秒是誰         │
   │ 3. asr.py          依分人結果切段（chunking.py），│
   │                    逐批送 Whisper：每個字和時間  │
   │ 4. alignment.py    每個字依時間對到說話者，合併成句 │
   └──────────────────────────────────────────────┘
                              ▼
                   data/results/<音檔名>.json（逐字稿）
                              │
   pipeline/summary.py  送到 Ollama gateway（port 8000），用網頁上選的模型整理結論
                              ▼
                   data/summaries/<日期_時間>.json / .csv（一項結論一列）──▶ 網頁顯示
```

`jobs.py` 依序跑這兩個階段。摘要失敗不會影響逐字稿，網頁上可以按「只重新摘要」換個模型再跑一次。

## 檔案結構

```
app.py              進入點：建立 FastAPI、掛上 API 與網頁
config.py           所有設定（port、路徑、模型名稱、語言）
storage.py          錄音檔與結果檔的命名、路徑、讀寫
jobs.py             背景工作佇列（一次跑一個）：轉錄 → 摘要，並記錄進度

api/
  recordings.py     /api/recordings     上傳、列出、播放音檔
  transcripts.py    /api/transcripts    開始處理、查詢進度與結果；/api/models 摘要模型清單

pipeline/           真正的處理邏輯，跟網頁無關，可以單獨拿來用
  runner.py         總流程，從這裡看起
  schema.py         資料型別：Segment（分人）、Word（ASR）、Utterance（結果）
  audio.py          ffmpeg 轉檔
  diarization.py    Nemotron 3 Diarization
  chunking.py       決定怎麼切段：只送有人講話的部分，盡量在空檔切，每段 ≤ 28 秒
  asr.py            Whisper（faster-whisper 或 transformers），逐批轉並回報進度
  alignment.py      對齊與合併成句
  summary.py        呼叫 Ollama gateway，把逐字稿整理成結論

static/
  record.html + js/record.js          錄音頁
  transcribe.html + js/transcribe.js  轉錄頁
  style.css

data/               執行時自動建立
  recordings/       錄音檔
  results/          轉錄結果 JSON
  summaries/        結論摘要，JSON 和 CSV（CSV 可直接用 Excel 開）
```

分層原則：`static/` 只呼叫 `api/`，`api/` 只呼叫 `storage.py` 和 `jobs.py`，`jobs.py` 呼叫 `pipeline/`。`pipeline/` 不認識網頁。

## API

| 方法 | 路徑 | 用途 |
|---|---|---|
| POST | `/api/recordings` | 上傳錄音（form 欄位 `file`），回傳 `{name}` |
| GET | `/api/recordings?all=false` | 列出音檔 `{recordings: [{name, modified, has_result}], total, recent_days}`；預設只列 `config.RECENT_DAYS` 天內（依修改時間），`all=true` 列全部 |
| GET | `/api/recordings/{name}` | 下載或播放音檔 |
| GET | `/api/recordings/{name}/download` | 打包成 zip 下載：音檔、`_逐字稿.json`、`_逐字稿.txt`、`_摘要.json`、`_摘要.csv`（沒轉錄過的只有音檔） |
| POST | `/api/recordings/{name}/rename` | 改名，body `{"new_name": "不含副檔名"}`，逐字稿和摘要跟著改；名稱重複回 400，處理中回 409 |
| DELETE | `/api/recordings/{name}` | 刪除音檔和它的逐字稿、摘要；處理中的檔案會回 409 |
| GET | `/api/models` | 摘要可選的模型 `{models, default}` |
| GET | `/api/prompts` | 取得摘要預設 system prompt；網頁編輯值只用於當次工作，不會改動預設 |
| GET | `/api/languages` | 轉錄可選的語言 `{languages: [{code, label}], default}` |
| POST | `/api/transcripts/{name}` | 轉錄並摘要，body 可帶 `model`、`language`、`system_prompt`；prompt 僅供當次工作使用 |
| POST | `/api/transcripts/{name}/summary` | 沿用逐字稿，只重跑摘要；可帶 `model`、`system_prompt` |
| GET | `/api/transcripts/{name}` | 查詢 `{status, result, summary}`，status.state 是 none / queued / running / done / error；處理中時 status 另有 step、step_index、step_total、progress（0～1，只有語音轉文字有）、step_elapsed（秒） |

API 的互動式文件在 `/docs`。

## 結果格式（data/results/*.json）

```json
{
  "audio": "2026-11-30_14-05-33.wav",
  "speakers": ["speaker_0", "speaker_1"],
  "utterances": [
    {"speaker": "speaker_0", "start": 0.24, "end": 3.1, "text": "今天會議先討論…"}
  ],
  "segments": [...],   // 原始分人結果（除錯用）
  "words": [...]       // 原始 ASR 結果（除錯用）
}
```

## 摘要格式（data/summaries/*.json）

```json
{
  "audio": "2026-11-30_14-05-33.wav",
  "model": "gemma4:e4b-original",
  "items": [
    {"編號": 1, "結論": "預算下週五前定案。", "相關說話者": ["speaker_0"]}
  ]
}
```

同名的 `.csv` 欄位是「編號、結論、相關說話者」。

## 安裝與啟動（DGX Spark）

建議在 NVIDIA NeMo 容器裡跑（已含 NeMo 和支援 Spark 的 PyTorch）：

```bash
docker run --gpus all -it -p 8002:8002 -v $PWD:/app -w /app nvcr.io/nvidia/nemo:<版本> bash
apt update && apt install -y ffmpeg
pip install -r requirements.txt
python app.py
```

第一次處理音檔時才會下載和載入模型，所以會比較久。之後模型會常駐記憶體。

### 開 https（從別台電腦錄音必須要）

瀏覽器只允許在 `https` 或 `localhost` 使用麥克風。產生自簽憑證放在 `certs/`，重新啟動後就會自動改用 https：

```bash
mkdir -p certs
openssl req -x509 -newkey rsa:2048 -nodes -days 3650 \
  -keyout certs/key.pem -out certs/cert.pem \
  -subj "/CN=192.168.1.19" -addext "subjectAltName=IP:192.168.1.19"
```

接著開啟 `https://192.168.1.19:8002`。瀏覽器會警告憑證不受信任，選「繼續前往」即可。

## 可能要調整的地方

- **faster-whisper 在 ARM 上沒用到 GPU**：PyPI 上 ARM 版本的 CTranslate2 可能不支援 CUDA。如果載入時出現 CUDA 錯誤，把 `config.ASR_BACKEND` 改成 `"transformers"`，並 `pip install transformers`。
- **NeMo 版本**：Nemotron 3 Diarization 用了 RoPE，PyPI 上的 nemo_toolkit 3.0.0 不支援（錯誤訊息是 `self_attention_model='rope' is not supported`），要裝 GitHub main 版，`requirements.txt` 已經這樣寫。等 NeMo 出了支援 RoPE 的正式版，就可以改回一般的 `nemo_toolkit[asr]`。
- **語言**：轉錄頁可以選「中文」或「自動偵測」，選項在 `config.LANGUAGES`，預設值是 `config.DEFAULT_LANGUAGE`。要加其他語言就在 `LANGUAGES` 多加一行，例如 `"en": "English"`。
- **摘要**：需要 Ollama gateway 在同一台的 port 8000 執行（位址在 `config.GATEWAY_URL`）。逐字稿很長時，如果結論漏掉後段內容，可以調大 `config.SUMMARY_CTX_LEN`。
- **說話者名稱**：模型只會給 speaker_0、speaker_1 這種代號，不知道誰是誰。同一人在不同音檔的代號也可能不一樣。
