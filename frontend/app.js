const state = {
  sessionId: null,
  apiBase: "http://127.0.0.1:8000",
  lastPayload: null,
};

const el = (id) => document.getElementById(id);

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
  item.innerHTML = `<div class="meta">${title}</div><div>${content}</div>`;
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

async function createSession() {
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
  appendBubble("assistant", payload.status, payload.message || "已创建会话");
}

async function sendMessage() {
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
  appendBubble("assistant", payload.status, payload.message || "已更新会话");
}

async function refreshSession() {
  if (!state.sessionId) {
    appendSystem("没有可刷新的会话。");
    return;
  }
  const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}`);
  state.lastPayload = payload;
  updateHeader(payload);
  renderJson(payload);
  appendSystem(`已刷新会话 ${state.sessionId}`);
}

async function closeSession() {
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
}

el("createSessionBtn").addEventListener("click", () => createSession().catch((err) => appendSystem(err.message)));
el("sendBtn").addEventListener("click", () => sendMessage().catch((err) => appendSystem(err.message)));
el("refreshBtn").addEventListener("click", () => refreshSession().catch((err) => appendSystem(err.message)));
el("closeBtn").addEventListener("click", () => closeSession().catch((err) => appendSystem(err.message)));

updateHeader();
renderJson({
  hint: "先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。",
});
