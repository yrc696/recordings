// 轉錄頁：選音檔 → 選語言與摘要模型 → 送去處理 → 輪詢進度 → 顯示結論與逐字稿。

const $ = (id) => document.getElementById(id);
const listEl = $("file-list");
const listTitleEl = $("list-title");
const toggleAllBtn = $("toggle-all");
const emptyEl = $("empty");
const placeholderEl = $("placeholder");
const detailEl = $("detail");
const titleEl = $("title");
const languageEl = $("language");
const modelEl = $("model");
const systemPromptEl = $("system-prompt");
let defaultPrompts = null;
const runBtn = $("run");
const resummarizeBtn = $("resummarize");
const playerEl = $("player");
const jobStatusEl = $("job-status");
const progressEl = $("progress");
const progressFillEl = $("progress-fill");
const progressLabelEl = $("progress-label");
const stepLabelEl = $("step-label");
const stepTrackEl = $("step-track");
const stepFillEl = $("step-fill");
const summaryTitleEl = $("summary-title");
const summaryErrorEl = $("summary-error");
const summaryEl = $("summary");
const resultTitleEl = $("result-title");
const resultEl = $("result");

const POLL_MS = 2000;
const MODEL_KEY = "summaryModel"; // 記住上次選的模型（存在這台瀏覽器）
const LANGUAGE_KEY = "language"; // 記住上次選的語言
const SPEAKER_COLORS = ["#2563eb", "#dc2626", "#16a34a", "#d97706", "#9333ea", "#0891b2", "#db2777", "#65a30d"];

let selected = null; // 目前選取的檔名
let pollTimer = null;
let showAll = false; // false：只列出近幾天的錄音；true：全部

// ── API ──
async function fetchJson(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) {
    // FastAPI 的錯誤格式是 {"detail": "..."}，只取出文字
    const text = await res.text();
    let message = text;
    try { message = JSON.parse(text).detail || text; } catch {}
    throw new Error(message);
  }
  return res.json();
}

function postJson(url, body) {
  return fetchJson(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

const enc = encodeURIComponent;
const api = {
  listRecordings: (all) => fetchJson(`/api/recordings?all=${all}`),
  deleteRecording: (name) => fetchJson(`/api/recordings/${enc(name)}`, { method: "DELETE" }),
  renameRecording: (name, newName) => postJson(`/api/recordings/${enc(name)}/rename`, { new_name: newName }),
  listModels: () => fetchJson("/api/models"),
  listLanguages: () => fetchJson("/api/languages"),
  listPrompts: () => fetchJson("/api/prompts"),
  getTranscript: (name) => fetchJson(`/api/transcripts/${enc(name)}`),
  startTranscript: (name, options) => postJson(`/api/transcripts/${enc(name)}`, options),
  startSummary: (name, options) => postJson(`/api/transcripts/${enc(name)}/summary`, options),
};

// ── 小工具：讀寫這台瀏覽器記住的選項（無痕模式等情況可能讀不到，所以包 try）──
function loadSaved(key) {
  try { return localStorage.getItem(key); } catch { return null; }
}

function save(key, value) {
  try { localStorage.setItem(key, value); } catch {}
}

// ── 語言下拉選單 ──
async function loadLanguages() {
  const { languages, default: fallback } = await api.listLanguages();
  const codes = languages.map((l) => l.code);
  const preferred = [loadSaved(LANGUAGE_KEY), fallback].find((c) => c && codes.includes(c));

  languageEl.innerHTML = "";
  for (const { code, label } of languages) {
    const option = document.createElement("option");
    option.value = code;
    option.textContent = label;
    option.selected = code === preferred;
    languageEl.append(option);
  }
}

languageEl.addEventListener("change", () => save(LANGUAGE_KEY, languageEl.value));

// ── 模型下拉選單 ──
async function loadModels() {
  let models = [];
  let fallback = "";
  try {
    const data = await api.listModels();
    models = data.models;
    fallback = data.default;
  } catch (e) {
    jobStatusEl.className = "error";
    jobStatusEl.textContent = "無法取得模型清單，請確認 gateway（port 8000）有在跑。";
  }

  const preferred = [loadSaved(MODEL_KEY), fallback].find((m) => m && models.includes(m)) || models[0];

  modelEl.innerHTML = "";
  for (const name of models) {
    const option = document.createElement("option");
    option.value = option.textContent = name;
    option.selected = name === preferred;
    modelEl.append(option);
  }
}

async function loadPrompts() {
  defaultPrompts = await api.listPrompts();
  resetPrompts();
}

function resetPrompts() {
  if (!defaultPrompts) return;
  systemPromptEl.value = defaultPrompts.system_prompt;
}

$("reset-prompts").addEventListener("click", resetPrompts);

modelEl.addEventListener("change", () => save(MODEL_KEY, modelEl.value));

// ── 音檔清單：預設只列近幾天，按「顯示全部」切換 ──
async function loadList() {
  const { recordings, total, recent_days: days } = await api.listRecordings(showAll);

  listTitleEl.textContent = showAll ? `全部錄音（${total}）` : `近 ${days} 天的錄音`;
  toggleAllBtn.textContent = showAll ? `只顯示近 ${days} 天` : `顯示全部（${total}）`;
  emptyEl.hidden = recordings.length > 0;
  emptyEl.textContent = showAll ? "還沒有錄音檔" : `近 ${days} 天沒有錄音`;

  listEl.innerHTML = "";
  for (const file of recordings) listEl.append(renderListItem(file));
}

function renderListItem(file) {
  const li = document.createElement("li");
  li.dataset.name = file.name;
  li.classList.toggle("selected", file.name === selected);
  li.addEventListener("click", () => selectFile(file.name));

  // 左：檔名與日期
  const info = document.createElement("span");
  info.className = "file-info";
  const nameEl = document.createElement("span");
  nameEl.textContent = file.name;
  const dateEl = document.createElement("small");
  dateEl.textContent = file.modified;
  info.append(nameEl, dateEl);

  // 右：已轉錄標記；下：下載、改名、刪除按鈕
  const actions = document.createElement("span");
  actions.className = "file-actions";
  if (file.has_result) {
    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = "已轉錄";
    actions.append(badge);
  }
  const buttons = document.createElement("span");
  buttons.className = "file-buttons";
  buttons.append(
    smallButton("下載", () => downloadFile(file.name)),
    smallButton("改名", () => renameFile(file.name)),
    smallButton("刪除", () => deleteFile(file.name)),
  );
  li.append(info, actions, buttons); // 按鈕自己一行，放在檔名下面
  return li;
}

function smallButton(label, onClick) {
  const btn = document.createElement("button");
  btn.className = "small";
  btn.textContent = label;
  btn.addEventListener("click", (e) => {
    e.stopPropagation(); // 不要觸發選取這個檔案
    onClick();
  });
  return btn;
}

// 下載 zip：音檔、逐字稿、摘要打包在一起
function downloadFile(name) {
  const a = document.createElement("a");
  a.href = `/api/recordings/${enc(name)}/download`;
  a.download = "";
  a.click();
}

async function renameFile(name) {
  const dot = name.lastIndexOf(".");
  const stem = dot > 0 ? name.slice(0, dot) : name;
  const ext = dot > 0 ? name.slice(dot) : "";
  const newStem = prompt(`新的名稱（副檔名 ${ext} 會保留，逐字稿和摘要會一起改名）：`, stem);
  if (newStem === null || newStem.trim() === stem) return;

  let newName;
  try {
    ({ name: newName } = await api.renameRecording(name, newStem));
  } catch (e) {
    alert("改名失敗：" + e.message);
    return;
  }
  await loadList();
  if (selected === name) selectFile(newName);
}

async function deleteFile(name) {
  const ok = confirm(`確定要刪除「${name}」嗎？\n\n錄音檔、逐字稿、摘要（JSON 和 CSV）會一起刪除，無法復原。`);
  if (!ok) return;

  try {
    await api.deleteRecording(name);
  } catch (e) {
    alert("刪除失敗：" + e.message);
    return;
  }
  if (selected === name) {
    selected = null;
    clearTimeout(pollTimer);
    detailEl.hidden = true;
    placeholderEl.hidden = false;
    playerEl.removeAttribute("src");
  }
  await loadList();
}

toggleAllBtn.addEventListener("click", () => {
  showAll = !showAll;
  loadList();
});

// ── 選取音檔 ──
async function selectFile(name) {
  selected = name;
  clearTimeout(pollTimer);
  for (const li of listEl.children) li.classList.toggle("selected", li.dataset.name === name);

  placeholderEl.hidden = true;
  detailEl.hidden = false;
  titleEl.textContent = name;
  playerEl.src = `/api/recordings/${enc(name)}`;
  clearOutput();
  await refresh();
}

function clearOutput() {
  jobStatusEl.textContent = "";
  progressEl.hidden = true;
  progressFillEl.style.width = stepFillEl.style.width = "0";
  summaryTitleEl.hidden = summaryErrorEl.hidden = summaryEl.hidden = resultTitleEl.hidden = true;
  resultEl.innerHTML = "";
}

// ── 進度與結果 ──
async function refresh() {
  const name = selected;
  const { status, result, summary } = await api.getTranscript(name);
  if (name !== selected) return; // 使用者已經切到別的檔案

  const busy = status.state === "queued" || status.state === "running";
  runBtn.disabled = busy || !modelEl.value;
  runBtn.textContent = result ? "重新處理" : "開始分人轉文字";
  resummarizeBtn.hidden = !result;
  resummarizeBtn.disabled = busy || !modelEl.value;

  jobStatusEl.className = status.state === "error" ? "error" : "muted";
  jobStatusEl.textContent = {
    none: "",
    queued: "排隊中…",
    running: "",
    done: "",
    error: "處理失敗：" + status.error,
  }[status.state];
  renderProgress(status);

  if (busy) {
    pollTimer = setTimeout(async () => {
      await refresh();
      if (name === selected) loadList(); // 更新「已轉錄」標記
    }, POLL_MS);
    return;
  }

  renderSummary(summary, status.summary_error);
  if (result) renderTranscript(result);
}

// 兩條進度條：
//   上：整體進度，所有步驟算一起
//   下：目前這一步的進度。語音轉文字會回報百分比；其他步驟（分人、摘要）算不出來，只顯示經過時間
function renderProgress(status) {
  progressEl.hidden = status.state !== "running" || status.step_index === null;
  if (progressEl.hidden) return;

  const hasStepProgress = status.progress !== null;
  const overall = (status.step_index + (status.progress ?? 0)) / status.step_total;
  progressFillEl.style.width = `${(overall * 100).toFixed(1)}%`;
  progressLabelEl.textContent = `整體進度 ${Math.round(overall * 100)}%（第 ${status.step_index + 1}/${status.step_total} 步）`;

  stepTrackEl.hidden = !hasStepProgress;
  if (hasStepProgress) {
    stepFillEl.style.width = `${(status.progress * 100).toFixed(1)}%`;
    stepLabelEl.textContent = `${status.step} ${Math.round(status.progress * 100)}%`;
  } else {
    stepLabelEl.textContent = `${status.step}中…已經過 ${formatTime(status.step_elapsed ?? 0)}`;
  }
}

function renderSummary(summary, error) {
  summaryErrorEl.hidden = !error;
  summaryErrorEl.textContent = error ? "摘要失敗：" + error : "";
  summaryTitleEl.hidden = !summary && !error;
  summaryEl.hidden = !summary;
  if (!summary) return;

  summaryTitleEl.textContent = `結論（${summary.model}）`;
  const tbody = summaryEl.querySelector("tbody");
  tbody.innerHTML = "";
  if (summary.items.length === 0) {
    const row = tbody.insertRow();
    const cell = row.insertCell();
    cell.colSpan = 3;
    cell.textContent = "沒有整理出結論。";
    return;
  }
  for (const item of summary.items) {
    const row = tbody.insertRow();
    row.insertCell().textContent = item["編號"];
    row.insertCell().textContent = item["結論"];
    row.insertCell().textContent = item["相關說話者"].join("、");
  }
}

function renderTranscript(result) {
  resultTitleEl.hidden = false;
  resultEl.innerHTML = "";
  if (result.utterances.length === 0) {
    resultEl.textContent = "沒有辨識到任何語音。";
    return;
  }

  const colorOf = {};
  result.speakers.forEach((s, i) => { colorOf[s] = SPEAKER_COLORS[i % SPEAKER_COLORS.length]; });

  for (const u of result.utterances) {
    const row = document.createElement("div");
    row.className = "utterance";
    row.title = "點擊從這裡播放";
    row.addEventListener("click", () => { playerEl.currentTime = u.start; playerEl.play(); });

    const speaker = document.createElement("span");
    speaker.className = "speaker";
    speaker.style.color = colorOf[u.speaker] || "inherit";
    speaker.textContent = u.speaker;

    const time = document.createElement("span");
    time.className = "time";
    time.textContent = formatTime(u.start);

    const text = document.createElement("span");
    text.className = "text";
    text.textContent = u.text;

    row.append(speaker, text, time);
    resultEl.append(row);
  }
}

function formatTime(sec) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

// ── 按鈕 ──
async function start(apiCall) {
  runBtn.disabled = resummarizeBtn.disabled = true;
  clearOutput();
  try {
    await apiCall(selected, {
      model: modelEl.value,
      language: languageEl.value,
      system_prompt: systemPromptEl.value,
    });
  } catch (e) {
    jobStatusEl.className = "error";
    jobStatusEl.textContent = "無法開始：" + e.message;
  }
  await refresh();
}

runBtn.addEventListener("click", () => start(api.startTranscript));
resummarizeBtn.addEventListener("click", () => start(api.startSummary));

// ── 初始化 ──
(async () => {
  await Promise.all([loadList(), loadModels(), loadLanguages(), loadPrompts()]);
  const fromUrl = new URLSearchParams(location.search).get("file"); // 從錄音頁跳過來時帶的檔名
  if (fromUrl) selectFile(fromUrl);
})();
