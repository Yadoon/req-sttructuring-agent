const state = {
  sessionId: null,
  apiBase: "http://127.0.0.1:8000",
  lastPayload: null,
  loading: false,
};

const el = (id) => document.getElementById(id);

function setLoading(isLoading, text = "加载中...") {
  state.loading = isLoading;
  const mask = el("loadingMask");
  const btns = ["createSessionBtn", "sendBtn", "refreshBtn", "closeBtn", "newSessionBtn"]
    .map((id) => el(id))
    .filter(Boolean);

  if (mask) {
    mask.classList.toggle("show", isLoading);
    const label = mask.querySelector(".loading-text");
    if (label) label.textContent = text;
  }
  btns.forEach((btn) => {
    btn.disabled = isLoading;
  });
}

function resetSessionView() {
  state.sessionId = null;
  state.lastPayload = null;
  el("history").innerHTML = "";
  renderJson({ hint: "先输入需求文档并创建会话，系统会自动开始结构化抽取。" });
  updateHeader({ status: "idle" });
}

function updateHeader(data = {}) {
  el("apiBaseLabel").textContent = state.apiBase;
  el("sessionIdLabel").textContent = state.sessionId || "-";
  el("statusLabel").textContent = data.status || state.lastPayload?.status || "idle";
}

function renderJson(value) {
  el("result").textContent = JSON.stringify(value, null, 2);
}

function appendBubble(role, title, content) {
  const item = document.createElement("div");
  item.className = `bubble ${role}`;
  item.innerHTML = `<div class="meta">${title}</div><div></div>`;
  item.querySelector("div:last-child").textContent = content;
  el("history").prepend(item);
}

function appendSystem(message) {
  appendBubble("assistant", "system", message);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(payload.detail || `HTTP ${response.status}`);
  }
  return payload;
}

async function withLoading(text, fn) {
  setLoading(true, text);
  try {
    return await fn();
  } finally {
    setLoading(false);
  }
}

async function createSession() {
  await withLoading("创建会话中...", async () => {
    state.apiBase = el("apiBase").value.trim().replace(/\/$/, "");
    const text = el("initialText").value.trim();
    if (!text) {
      appendSystem("请先输入一段需求文档。");
      return;
    }

    const payload = await requestJson(`${state.apiBase}/sessions`, {
      method: "POST",
      body: JSON.stringify({ text, skill_name: null }),
    });

    state.sessionId = payload.session_id;
    state.lastPayload = payload;
    updateHeader(payload);
    renderJson(payload);
    appendBubble("user", "你", text);
    appendBubble("assistant", payload.status || "need_more_info", payload.message || "已创建会话");
  });
}

async function sendMessage() {
  await withLoading("发送消息中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先创建会话。");
      return;
    }

    const text = el("followupText").value.trim();
    if (!text) {
      appendSystem("请先输入补充内容。");
      return;
    }

    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });

    state.lastPayload = payload;
    updateHeader(payload);
    renderJson(payload);
    appendBubble("user", "你", text);
    appendBubble("assistant", payload.status || "need_more_info", payload.message || "已更新会话");
  });
}

async function refreshSession() {
  await withLoading("刷新状态中...", async () => {
    if (!state.sessionId) {
      appendSystem("没有可刷新的会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}`);
    state.lastPayload = payload;
    updateHeader(payload);
    renderJson(payload);
    appendSystem(`已刷新会话 ${state.sessionId}`);
  });
}

async function closeSession() {
  await withLoading("关闭会话中...", async () => {
    if (!state.sessionId) {
      appendSystem("没有可关闭的会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/close`, {
      method: "POST",
    });
    state.lastPayload = payload;
    updateHeader(payload);
    renderJson(payload);
    appendSystem(`会话 ${state.sessionId} 已关闭`);
    resetSessionView();
  });
}

el("createSessionBtn").addEventListener("click", () => createSession().catch((err) => appendSystem(err.message)));
el("sendBtn").addEventListener("click", () => sendMessage().catch((err) => appendSystem(err.message)));
el("refreshBtn").addEventListener("click", () => refreshSession().catch((err) => appendSystem(err.message)));
el("closeBtn").addEventListener("click", () => closeSession().catch((err) => appendSystem(err.message)));
el("newSessionBtn").addEventListener("click", () => resetSessionView());

updateHeader();
renderJson({
  hint: "请先输入需求文档并创建会话，系统会自动开始结构化抽取。",
});
