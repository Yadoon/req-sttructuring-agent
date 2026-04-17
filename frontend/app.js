const state = {
  sessionId: null,
  apiBase: "http://127.0.0.1:8000",
  lastPayload: null,
  lastActionError: null,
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
  const buttons = ["createSessionBtn", "sendBtn", "refreshBtn", "closeBtn", "newSessionBtn"]
    .map((id) => el(id))
    .filter(Boolean);

  if (mask) {
    mask.classList.toggle("show", isLoading);
    const label = mask.querySelector(".loading-text");
    if (label) label.textContent = text;
  }
  buttons.forEach((button) => {
    button.disabled = isLoading;
  });
}

async function withLoading(text, task) {
  setLoading(true, text);
  try {
    return await task();
  } finally {
    setLoading(false);
  }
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
  item.innerHTML = `<div class="meta">${escapeHtml(title)}</div><div class="bubble-body"></div>`;
  item.querySelector(".bubble-body").textContent = content;
  el("history").prepend(item);
}

function appendSystem(message) {
  appendBubble("assistant", "system", message);
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function deriveSessionTitle(text, skillName) {
  const clean = (text || "").replace(/\s+/g, " ").trim();
  const headline = clean ? clean.slice(0, 32) : "";
  if (skillName && headline) return `${skillName} / ${headline}`;
  if (skillName) return skillName;
  return headline || "未命名会话";
}

function formatUpdatedAt(value) {
  if (!value) return "未知时间";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "未知时间";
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

function clearCurrentEditors() {
  el("initialText").value = "";
  el("followupText").value = "";
}

function resetSessionView() {
  state.sessionId = null;
  state.lastPayload = null;
  state.lastActionError = null;
  state.loading = false;
  clearCurrentEditors();
  el("history").innerHTML = "";
  renderJson({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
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
  const confirmed = window.confirm("确定归档这个会话吗？归档后默认会隐藏，但可以恢复。");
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
      <span class="title">${escapeHtml(session.title)}</span>
      <span class="delete" title="${session.archived ? "恢复" : "归档"}">${session.archived ? "↺" : "×"}</span>
    </span>
    <span class="meta">${escapeHtml(session.sessionId)}</span>
    <span class="meta">${escapeHtml(session.status)}${session.skillName ? ` / ${escapeHtml(session.skillName)}` : ""}</span>
    <span class="meta">更新于 ${escapeHtml(formatUpdatedAt(session.updatedAt))}</span>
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
    activeHost.innerHTML = '<div class="subtle">暂无会话，先创建一个新的需求分析会话。</div>';
  } else {
    for (const session of activeSessions) {
      activeHost.appendChild(createSessionCard(session));
    }
  }

  if (state.showArchived && !state.archivedPanelCollapsed) {
    if (!archivedSessions.length) {
      archivedHost.innerHTML = '<div class="subtle">暂无归档会话。</div>';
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
    const error = new Error(payload.message || payload.detail || `HTTP ${response.status}`);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  return payload;
}

function formatActionError(error) {
  const payload = error?.payload || {};
  const message = payload.message || error?.message || "操作失败";
  const details = Array.isArray(payload.details) ? payload.details : [];
  if (!details.length) return message;
  const lines = details.map((item) => {
    const path = item?.path || "unknown";
    const reason = item?.message || "unknown error";
    return `- ${path}: ${reason}`;
  });
  return `${message}\n${lines.join("\n")}`;
}

async function invokeSessionAction(path, loadingText, successMessage) {
  await withLoading(loadingText, async () => {
    if (!state.sessionId) {
      appendSystem("??????????");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/${path}`, {
      method: "POST",
    });
    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    appendSystem(successMessage);
    upsertSessionSummary({
      sessionId: state.sessionId,
      title: state.sessions.find((item) => item.sessionId === state.sessionId)?.title || state.sessionId,
      status: payload.status,
      skillName: payload.skill_name,
      updatedAt: new Date().toISOString(),
    });
  });
}

function handleResultActionClick(event) {
  const target = event.target.closest("[data-session-action]");
  if (!target) return;
  const action = target.dataset.sessionAction;
  const mapping = {
    "confirm-requirement": ["?????...", "?????"],
    "reopen-requirement": ["?????...", "???????????"],
    "confirm-test": ["?????...", "?????"],
    "reopen-test": ["?????...", "???????????"],
    "archive": ["???...", "?????"],
  };
  const entry = mapping[action];
  if (!entry) return;
  invokeSessionAction(action, entry[0], entry[1]).catch((err) => {
    state.lastActionError = err?.payload || null;
    renderStructuredView(state.lastPayload);
    appendSystem(formatActionError(err));
  });
}

function renderCompletionSummary(payload) {
  const extraction = payload?.extraction || {};
  const document = payload?.document || extraction.document || {};
  const facts = Array.isArray(document.source_facts) ? document.source_facts.length : 0;
  const logic = Array.isArray(document.derived_logic) ? document.derived_logic.length : 0;
  const cases = Array.isArray(document.test_cases) ? document.test_cases.length : 0;
  const missing = Array.isArray(extraction.missing_fields) ? extraction.missing_fields.length : 0;
  const pendingItems = Array.isArray(payload?.pending_items) ? payload.pending_items : [];

  return `
    <div class="result-summary">
      <div class="summary-head">
        <span class="summary-badge complete">结构化抽取完成</span>
        <span class="summary-muted">已补齐缺失信息，当前可直接进入测试用例生成。</span>
      </div>
      <div class="summary-grid">
        <div class="summary-item"><span>Facts</span><strong>${facts}</strong></div>
        <div class="summary-item"><span>Logic</span><strong>${logic}</strong></div>
        <div class="summary-item"><span>Cases</span><strong>${cases}</strong></div>
        <div class="summary-item"><span>Missing</span><strong>${missing}</strong></div>
      </div>
      <div class="summary-note">
        ${facts > 0 || logic > 0 || cases > 0 ? "本轮已经收敛到结构化结果。下方 JSON 可展开查看完整文档。" : "当前文档结构完整，但内容仍然很少，建议继续补充业务规则。"}
      </div>
      ${renderPendingItemsSection(pendingItems)}
    </div>
  `;
}

function renderInvalidSummary(payload) {
  const extraction = payload?.extraction || {};
  const raw = extraction.raw_response || payload?.llm_raw_response || "";
  const error = extraction.parse_error || payload?.llm_parse_error || "Unknown parse error";
  return `
    <div class="result-summary invalid">
      <div class="summary-head">
        <span class="summary-badge invalid">模型输出未解析成功</span>
        <span class="summary-muted">已保留原始响应，便于排查模型输出格式问题。</span>
      </div>
      <div class="summary-note">解析错误：${escapeHtml(error)}</div>
      <details class="raw-details">
        <summary>查看原始响应</summary>
        <pre>${escapeHtml(raw || "")}</pre>
      </details>
    </div>
  `;
}

function renderPendingItemsSection(items) {
  const pendingItems = Array.isArray(items) ? items : [];
  const blockingItems = normalizeBlockingItems(state.lastActionError);
  const mergedItems = dedupePendingItems([...blockingItems, ...pendingItems]);
  const stage = String(state.lastPayload?.status || "");
  const actionButtons = [];

  if (stage === "need_more_info" || stage === "draft_requirement") {
    actionButtons.push(`<button type="button" data-session-action="confirm-requirement">????</button>`);
  } else if (stage === "confirm_requirement") {
    actionButtons.push(`<button class="ghost" type="button" data-session-action="reopen-requirement">????</button>`);
    actionButtons.push(`<button type="button" data-session-action="confirm-test">????</button>`);
  } else if (stage === "draft_test") {
    actionButtons.push(`<button class="ghost" type="button" data-session-action="reopen-requirement">????</button>`);
    actionButtons.push(`<button type="button" data-session-action="confirm-test">????</button>`);
  } else if (stage === "confirm_test") {
    actionButtons.push(`<button class="ghost" type="button" data-session-action="reopen-test">????</button>`);
    actionButtons.push(`<button type="button" data-session-action="archive">??</button>`);
  }

  const actionBar = actionButtons.length ? `
    <div class="summary-actions">
      ${actionButtons.join("")}
    </div>
  ` : "";

  if (!mergedItems.length) {
    return `
      <div class="summary-section">
        <div class="summary-subhead">Pending Items</div>
        ${actionBar}
        <div class="summary-note">?????????</div>
      </div>
    `;
  }

  const cards = mergedItems.map((item) => {
    const path = item.path || "unknown";
    const status = item.status || "missing";
    const reason = item.reason || "";
    const priority = item.priority || "";
    const source = item.source || "";
    const blockingBy = Array.isArray(item.blocking_by) ? item.blocking_by : [];
    return `
      <li class="summary-card">
        <div class="summary-card-head">
          <span class="summary-card-title">${escapeHtml(path)}</span>
          <span class="summary-pill">${escapeHtml(status)}</span>
        </div>
        <div class="summary-card-body">${escapeHtml(reason || "Pending item")}</div>
        <div class="summary-card-foot">
          ${priority ? `<span class="pending-meta">priority: ${escapeHtml(priority)}</span>` : ""}
          ${source ? `<span class="pending-meta">source: ${escapeHtml(source)}</span>` : ""}
          ${blockingBy.length ? `<span class="pending-meta">blocking_by: ${escapeHtml(blockingBy.join(", "))}</span>` : ""}
        </div>
      </li>
    `;
  });

  return `
    <div class="summary-section">
      <div class="summary-subhead">Pending Items</div>
      ${actionBar}
      <ul class="summary-list summary-cards">${cards.join("")}</ul>
    </div>
  `;
}

function normalizeBlockingItems(payload) {
  const details = Array.isArray(payload?.details) ? payload.details : [];
  return details.map((item) => ({
    path: item?.path || "unknown",
    status: "blocked",
    reason: item?.message || payload?.message || "document is not confirmable yet",
    priority: "high",
    source: payload?.code || "confirmation",
    blocking_by: [],
  }));
}

function dedupePendingItems(items) {
  const deduped = [];
  const seen = new Set();
  for (const item of items) {
    const path = item?.path || "unknown";
    if (seen.has(path)) continue;
    seen.add(path);
    deduped.push(item);
  }
  return deduped;
}

function renderNeedMoreSummary(payload) {
  const extraction = payload?.extraction || {};
  const questions = Array.isArray(payload?.question_plan?.questions) ? payload.question_plan.questions : [];
  const pendingItems = Array.isArray(payload?.pending_items) ? payload.pending_items : [];
  const questionItems = questions.map((item) => {
    const field = item.field || "";
    const question = item.question || "";
    const reason = item.reason || "";
    const priority = item.priority || "";
    return `
      <li class="summary-card">
        <div class="summary-card-head">
          <span class="summary-card-title">${escapeHtml(field || "未命名字段")}</span>
          ${priority ? `<span class="summary-pill">${escapeHtml(priority)}</span>` : ""}
        </div>
        <div class="summary-card-body">${escapeHtml(question || "暂无追问")}</div>
        ${reason ? `<div class="summary-card-foot">${escapeHtml(reason)}</div>` : ""}
      </li>
    `;
  });
  return `
    <div class="result-summary">
      <div class="summary-head">
        <span class="summary-badge pending">需要更多信息</span>
        <span class="summary-muted">系统已经抽取到一部分内容，仍缺少关键字段。</span>
      </div>
      <div class="summary-section">
        <div class="summary-subhead">追问</div>
        <ul class="summary-list summary-cards">${questionItems.join("") || "<li>暂无追问</li>"}</ul>
      </div>
      ${renderPendingItemsSection(pendingItems)}
      <div class="summary-section">
        <div class="summary-subhead">结构化摘要</div>
        <div class="summary-note">
          当前会话已补充部分信息，正在等待下一轮确认或继续补充。
        </div>
      </div>
    </div>
  `;
}

function renderStructuredView(payload) {
  if (!payload) {
    renderJson({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
    return;
  }

  let summary = "";
  if (payload.status === "complete") {
    summary = renderCompletionSummary(payload);
  } else if (payload.status === "invalid") {
    summary = renderInvalidSummary(payload);
  } else if (payload.status === "need_more_info") {
    summary = renderNeedMoreSummary(payload);
  }

  const document = payload.document || payload.extraction?.document;
  const display = {
    ...payload,
    document,
  };

  const html = `${summary}<pre class="json-block">${escapeHtml(JSON.stringify(display, null, 2))}</pre>`;
  el("result").innerHTML = html;
}

async function createSession() {
  await withLoading("创建会话中...", async () => {
    state.showArchived = false;
    state.archivedPanelCollapsed = false;
    const apiBase = el("apiBase").value.trim().replace(/\/$/, "");
    state.apiBase = apiBase || state.apiBase;
    const text = el("initialText").value.trim();
    if (!text) {
      appendSystem("请先输入需求文档。");
      return;
    }

    const payload = await requestJson(`${state.apiBase}/sessions`, {
      method: "POST",
      body: JSON.stringify({ text, skill_name: null }),
    });

    state.sessionId = payload.session_id;
    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    appendBubble("user", "需求", text);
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
  await withLoading("补充中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先创建会话。");
      return;
    }

    const text = el("followupText").value.trim();
    if (!text) {
      appendSystem("请输入补充内容。");
      return;
    }

    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });

    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    appendBubble("user", "补充", text);
    appendBubble("assistant", payload.status || "need_more_info", payload.message || "已收到补充");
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
  await withLoading("刷新中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先创建或选择会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}`);
    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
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
  await withLoading("关闭中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先选择一个会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/close`, {
      method: "POST",
    });
    state.lastPayload = payload;
    state.lastActionError = null;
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
    state.lastActionError = null;
    el("history").innerHTML = "";
    updateHeader(payload);
    renderStructuredView(payload);
    appendSystem(`已切换到会话 ${sessionId}`);
    applyDraft(sessionId);
    renderSessionList();
  });
}

function bindEvents() {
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
  const resultHost = el("result");
  if (resultHost) {
    resultHost.addEventListener("click", handleResultActionClick);
  }
  el("initialText").addEventListener("input", () =>
    writeDraft(state.sessionId || "__new__", { initialText: el("initialText").value })
  );
  el("followupText").addEventListener("input", () =>
    writeDraft(state.sessionId || "__new__", { followupText: el("followupText").value })
  );
}

loadSessions();
bindEvents();
updateHeader();
renderSessionList();
applyDraft(state.sessionId);
renderStructuredView({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
