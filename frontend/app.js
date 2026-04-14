const state = {
  sessionId: null,
  apiBase: "http://127.0.0.1:8000",
  lastPayload: null,
  loading: false,
  sessions: [],
  showArchived: false,
  archivedPanelCollapsed: false,
};

const el = (id) => document.getElementById(id);
const STORAGE_KEY = "req_structuring_agent_sessions";
const DRAFT_KEY = "req_structuring_agent_drafts";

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

function deriveSessionTitle(text, skillName) {
  const clean = (text || "").replace(/\s+/g, " ").trim();
  const headline = clean ? clean.slice(0, 32) : "";
  if (skillName && headline) return `${skillName} · ${headline}`;
  if (skillName) return skillName;
  return headline || "未命名会话";
}

function formatUpdatedAt(value) {
  if (!value) return "更新时间未知";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "更新时间未知";
  return new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const sessions = raw ? JSON.parse(raw) : [];
    state.sessions = Array.isArray(sessions) ? sessions : [];
  } catch {
    state.sessions = [];
  }
}

function saveSessions() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state.sessions.slice(0, 8)));
}

function loadDrafts() {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveDrafts(drafts) {
  localStorage.setItem(DRAFT_KEY, JSON.stringify(drafts));
}

function writeDraft(sessionId, patch) {
  if (!sessionId) return;
  const drafts = loadDrafts();
  drafts[sessionId] = { ...(drafts[sessionId] || {}), ...patch };
  saveDrafts(drafts);
}

function applyDraft(sessionId) {
  const drafts = loadDrafts();
  const draft = drafts[sessionId];
  if (!draft) return;
  if (typeof draft.initialText === "string") el("initialText").value = draft.initialText;
  if (typeof draft.followupText === "string") el("followupText").value = draft.followupText;
}

function resetSessionView() {
  state.sessionId = null;
  state.lastPayload = null;
  state.loading = false;
  el("initialText").value = "";
  el("followupText").value = "";
  el("history").innerHTML = "";
  renderJson({ hint: "先输入需求文档并创建会话，系统会自动开始结构化抽取。" });
  updateHeader({ status: "idle" });
  renderSessionList();
}

function upsertSessionSummary(summary) {
  const next = {
    sessionId: summary.sessionId,
    title: summary.title || summary.sessionId,
    status: summary.status || "idle",
    updatedAt: summary.updatedAt || new Date().toISOString(),
    skillName: summary.skillName || null,
    archived: summary.archived || false,
  };
  state.sessions = [next, ...state.sessions.filter((item) => item.sessionId !== next.sessionId)].slice(0, 8);
  saveSessions();
  renderSessionList();
}

function archiveLocalSession(sessionId) {
  const confirmed = window.confirm("确定要将这个会话归档吗？它只会从默认列表隐藏，可以恢复。");
  if (!confirmed) return;
  state.sessions = state.sessions.map((item) =>
    item.sessionId === sessionId ? { ...item, archived: true, updatedAt: new Date().toISOString() } : item
  );
  saveSessions();
  if (state.sessionId === sessionId) {
    resetSessionView();
  } else {
    renderSessionList();
  }
}

function restoreLocalSession(sessionId) {
  state.sessions = state.sessions.map((item) =>
    item.sessionId === sessionId ? { ...item, archived: false, updatedAt: new Date().toISOString() } : item
  );
  saveSessions();
  renderSessionList();
}

function createSessionCard(session) {
  const item = document.createElement("button");
  item.className = `session-item ${session.sessionId === state.sessionId ? "active" : ""} ${session.archived ? "archived" : ""}`;
  item.type = "button";
  item.innerHTML = `
    <span class="session-top">
      <span class="title">${session.title}</span>
      <span class="delete" title="${session.archived ? "恢复本地记录" : "归档本地记录"}">${session.archived ? "↺" : "×"}</span>
    </span>
    <span class="meta">${session.sessionId}</span>
    <span class="meta">${session.status}${session.skillName ? ` · ${session.skillName}` : ""}</span>
    <span class="meta">更新于 ${formatUpdatedAt(session.updatedAt)}</span>
  `;
  item.addEventListener("click", (event) => {
    if (event.target.closest(".delete")) {
      event.stopPropagation();
      if (session.archived) {
        restoreLocalSession(session.sessionId);
      } else {
        archiveLocalSession(session.sessionId);
      }
      return;
    }
    switchSession(session.sessionId);
  });
  return item;
}

function renderSessionList() {
  const activeHost = el("sessionList");
  const archivedHost = el("archivedSessionList");
  activeHost.innerHTML = "";
  archivedHost.innerHTML = "";

  const activeSessions = state.sessions
    .filter((session) => !session.archived)
    .slice()
    .sort((a, b) => {
      if (a.sessionId === state.sessionId) return -1;
      if (b.sessionId === state.sessionId) return 1;
      return new Date(b.updatedAt || 0) - new Date(a.updatedAt || 0);
    });

  const archivedSessions = state.sessions
    .filter((session) => session.archived)
    .slice()
    .sort((a, b) => new Date(b.updatedAt || 0) - new Date(a.updatedAt || 0));

  el("showArchivedBtn").textContent = state.showArchived ? "隐藏归档" : "显示归档";
  el("archivedPanel").classList.toggle("collapsed", state.archivedPanelCollapsed || !state.showArchived);
  el("toggleArchivedPanelBtn").textContent = state.archivedPanelCollapsed ? "展开归档" : "折叠归档";

  if (!activeSessions.length) {
    activeHost.innerHTML = '<div class="subtle">暂无会话，先创建一个。</div>';
  } else {
    for (const session of activeSessions) {
      activeHost.appendChild(createSessionCard(session));
    }
  }

  if (state.showArchived && !state.archivedPanelCollapsed) {
    if (!archivedSessions.length) {
      archivedHost.innerHTML = '<div class="subtle">暂无已归档会话。</div>';
    } else {
      for (const session of archivedSessions) {
        archivedHost.appendChild(createSessionCard(session));
      }
    }
  }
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
    state.showArchived = false;
    state.archivedPanelCollapsed = false;
    el("showArchivedBtn").textContent = "显示归档";
    el("toggleArchivedPanelBtn").textContent = "折叠归档";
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
    writeDraft(payload.session_id, { initialText: text, followupText: "" });
    upsertSessionSummary({
      sessionId: payload.session_id,
      title: deriveSessionTitle(text, payload.skill_name),
      status: payload.status,
      skillName: payload.skill_name,
      updatedAt: new Date().toISOString(),
    });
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
    writeDraft(state.sessionId, { followupText: text });
    upsertSessionSummary({
      sessionId: state.sessionId,
      title:
        state.sessions.find((item) => item.sessionId === state.sessionId)?.title ||
        deriveSessionTitle(text, payload.skill_name || state.lastPayload?.skill_name),
      status: payload.status,
      skillName: payload.skill_name || state.lastPayload?.skill_name,
      updatedAt: new Date().toISOString(),
    });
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
    upsertSessionSummary({
      sessionId: state.sessionId,
      title: state.sessions.find((item) => item.sessionId === state.sessionId)?.title || state.sessionId,
      status: payload.status,
      skillName: payload.skill_name,
      updatedAt: new Date().toISOString(),
    });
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
    const drafts = loadDrafts();
    delete drafts[state.sessionId];
    saveDrafts(drafts);
    state.sessions = state.sessions.filter((item) => item.sessionId !== state.sessionId);
    saveSessions();
    renderSessionList();
    resetSessionView();
  });
}

async function switchSession(sessionId) {
  await withLoading("切换会话中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${sessionId}`);
    state.sessionId = sessionId;
    state.lastPayload = payload;
    el("history").innerHTML = "";
    updateHeader(payload);
    renderJson(payload);
    appendSystem(`已切换到会话 ${sessionId}`);
    applyDraft(sessionId);
    renderSessionList();
  });
}

el("createSessionBtn").addEventListener("click", () => createSession().catch((err) => appendSystem(err.message)));
el("sendBtn").addEventListener("click", () => sendMessage().catch((err) => appendSystem(err.message)));
el("refreshBtn").addEventListener("click", () => refreshSession().catch((err) => appendSystem(err.message)));
el("closeBtn").addEventListener("click", () => closeSession().catch((err) => appendSystem(err.message)));
el("newSessionBtn").addEventListener("click", () => resetSessionView());
el("showArchivedBtn").addEventListener("click", () => {
  state.showArchived = !state.showArchived;
  renderSessionList();
});
el("toggleArchivedPanelBtn").addEventListener("click", () => {
  state.archivedPanelCollapsed = !state.archivedPanelCollapsed;
  renderSessionList();
});
el("initialText").addEventListener("input", () => writeDraft(state.sessionId || "__new__", { initialText: el("initialText").value }));
el("followupText").addEventListener("input", () => writeDraft(state.sessionId || "__new__", { followupText: el("followupText").value }));

loadSessions();
updateHeader();
renderSessionList();
applyDraft(state.sessionId);
renderJson({
  hint: "请先输入需求文档并创建会话，系统会自动开始结构化抽取。",
});
