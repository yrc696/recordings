// 錄音頁：用瀏覽器的 MediaRecorder 錄音，停止後上傳到伺服器存檔。

const startBtn = document.getElementById("start");
const stopBtn = document.getElementById("stop");
const timerEl = document.getElementById("timer");
const statusEl = document.getElementById("status");

// 錄太短（不到 1 秒）時，瀏覽器常只產生檔頭、沒有音訊資料，ffmpeg 會讀不出來
const MIN_RECORD_MS = 1500;

let recorder = null;
let chunks = [];
let timerId = null;

function showStatus(text, isError = false) {
  statusEl.textContent = text;
  statusEl.className = "status " + (isError ? "error" : "muted");
}

// ── 計時器 ──
function startTimer() {
  const startedAt = Date.now();
  timerId = setInterval(() => {
    const sec = Math.floor((Date.now() - startedAt) / 1000);
    const mm = String(Math.floor(sec / 60)).padStart(2, "0");
    const ss = String(sec % 60).padStart(2, "0");
    timerEl.textContent = `${mm}:${ss}`;
  }, 250);
}

function stopTimer() {
  clearInterval(timerId);
}

// ── 即時波形：用 Web Audio 的 AnalyserNode 讀麥克風訊號，畫在 canvas 上 ──
const canvas = document.getElementById("waveform");
let audioCtx = null;
let drawId = null;

function startWaveform(stream) {
  audioCtx = new AudioContext();
  const analyser = audioCtx.createAnalyser();
  analyser.fftSize = 2048; // 每次取 2048 個取樣點來畫
  audioCtx.createMediaStreamSource(stream).connect(analyser);

  const samples = new Uint8Array(analyser.fftSize);
  const draw = () => {
    analyser.getByteTimeDomainData(samples); // 0–255，128 是無聲
    drawWave(samples);
    drawId = requestAnimationFrame(draw);
  };
  draw();
}

function stopWaveform() {
  cancelAnimationFrame(drawId);
  if (audioCtx) audioCtx.close();
  audioCtx = null;
  drawWave(null); // 畫回平線
}

function drawWave(samples) {
  // 依螢幕像素密度設定 canvas 解析度，線條才不會糊
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  canvas.width = width * dpr;
  canvas.height = height * dpr;

  const ctx = canvas.getContext("2d");
  ctx.scale(dpr, dpr);
  ctx.strokeStyle = getComputedStyle(canvas).color;
  ctx.lineWidth = 2;
  ctx.beginPath();

  if (!samples) {
    ctx.moveTo(0, height / 2);
    ctx.lineTo(width, height / 2);
  } else {
    for (let i = 0; i < samples.length; i++) {
      const x = (i / (samples.length - 1)) * width;
      const y = (samples[i] / 255) * height;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
  }
  ctx.stroke();
}

// ── 錄音 ──
async function startRecording() {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    showStatus("無法使用麥克風：" + e.message, true);
    return;
  }

  chunks = [];
  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
  recorder.onstop = () => {
    stream.getTracks().forEach((t) => t.stop()); // 關閉麥克風
    uploadRecording(new Blob(chunks, { type: recorder.mimeType }));
  };
  recorder.start(1000); // 每秒產生一塊資料，避免長錄音只有一大塊
  startWaveform(stream);

  startBtn.disabled = true;
  stopBtn.disabled = true;
  setTimeout(() => { if (recorder.state === "recording") stopBtn.disabled = false; }, MIN_RECORD_MS);
  timerEl.textContent = "00:00";
  startTimer();
  showStatus("錄音中…");
}

function stopRecording() {
  recorder.stop();
  stopTimer();
  stopWaveform();
  stopBtn.disabled = true;
}

// ── 上傳 ──
function extensionOf(mimeType) {
  if (mimeType.includes("ogg")) return "ogg";
  if (mimeType.includes("mp4") || mimeType.includes("aac")) return "m4a";
  return "webm";
}

async function uploadRecording(blob) {
  if (blob.size === 0) {
    startBtn.disabled = false;
    showStatus("錄到的內容是空的，請確認麥克風有聲音後再錄一次。", true);
    return;
  }

  showStatus(`上傳並轉檔中…（${(blob.size / 1024).toFixed(0)} KB，${blob.type || "未知格式"}）`);
  const form = new FormData();
  form.append("file", blob, "recording." + extensionOf(blob.type));

  const res = await fetch("/api/recordings", { method: "POST", body: form });
  startBtn.disabled = false;
  if (!res.ok) {
    showStatus("儲存失敗：" + (await res.text()), true);
    return;
  }

  const { name } = await res.json();
  statusEl.className = "status";
  statusEl.innerHTML = "";
  statusEl.append(`已儲存為 ${name}，`);
  const link = document.createElement("a");
  link.href = "transcribe.html?file=" + encodeURIComponent(name);
  link.textContent = "前往轉錄";
  statusEl.append(link);
}

// ── 初始化 ──
drawWave(null);
window.addEventListener("resize", () => { if (!audioCtx) drawWave(null); });
if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
  showStatus("瀏覽器不允許在這個網址使用麥克風，請用 https 開啟（見 README）。", true);
  startBtn.disabled = true;
}
startBtn.addEventListener("click", startRecording);
stopBtn.addEventListener("click", stopRecording);
