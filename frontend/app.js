import { requestJson } from "./api.js";
import { state } from "./state.js";
import {
  applyDraft,
  loadSessions,
  loadUiState,
  saveSessions,
  saveUiState,
  writeDraft,
} from "./storage.js";
import {
  escapeHtml,
  collectDocumentPaths,
  renderActionButtons,
  renderCurrentDocument,
  renderHistory,
  renderPendingItems,
  renderPayload,
  renderSuggestionPanel,
  renderSessionList,
} from "./renderers.js";
import { getSessionActionEntry, isSessionAction } from "./actions.js";

const el = (id) => document.getElementById(id);

const refs = {
  apiBase: el("apiBase"),
  apiBaseLabel: el("apiBaseLabel"),
  sessionIdLabel: el("sessionIdLabel"),
  statusLabel: el("statusLabel"),
  maxRoundsLabel: el("maxRoundsLabel"),
  messageText: el("messageText"),
  sessionList: el("sessionList"),
  archivedSessionList: el("archivedSessionList"),
  closedSessionList: el("closedSessionList"),
  archivedPanel: el("archivedPanel"),
  closedPanel: el("closedPanel"),
  showArchivedBtn: el("showArchivedBtn"),
  showClosedBtn: el("showClosedBtn"),
  toggleArchivedPanelBtn: el("toggleArchivedPanelBtn"),
  toggleClosedPanelBtn: el("toggleClosedPanelBtn"),
  history: el("history"),
  result: el("result"),
  loadingMask: el("loadingMask"),
  sendBtn: el("sendBtn"),
  refreshBtn: el("refreshBtn"),
  closeBtn: el("closeBtn"),
  newSessionBtn: el("newSessionBtn"),
};

const historyItems = [];
let lastPendingPaths = [];
let lastDocumentPaths = [];

function setLoading(isLoading, text = "加载中...") {
  state.loading = isLoading;
  const buttons = [refs.sendBtn, refs.refreshBtn, refs.closeBtn, refs.newSessionBtn].filter(Boolean);
  if (refs.loadingMask) {
    refs.loadingMask.classList.toggle("show", isLoading);
    const label = refs.loadingMask.querySelector(".loading-text");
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
  refs.apiBaseLabel.textContent = state.apiBase;
  refs.sessionIdLabel.textContent = state.sessionId || "-";
  refs.statusLabel.textContent = data.status || state.lastPayload?.status || "idle";
  refs.maxRoundsLabel.textContent = String(data.max_rounds ?? state.maxRounds ?? 20);
}

function appendBubble(role, title, content) {
  historyItems.push({ role, title, content });
  refs.history.innerHTML = renderHistory(historyItems);
  scrollHistoryToBottom();
}

function replaceHistory(items) {
  historyItems.length = 0;
  if (Array.isArray(items)) {
    for (const item of items) {
      if (!item) continue;
      historyItems.push({
        role: item.role || "assistant",
        title: item.title || item.role || "assistant",
        content: item.content || "",
      });
    }
  }
  refs.history.innerHTML = renderHistory(historyItems);
  scrollHistoryToBottom();
}

function scrollHistoryToBottom() {
  if (!refs.history) return;
  requestAnimationFrame(() => {
    refs.history.scrollTop = refs.history.scrollHeight;
  });
}

function appendSystem(message) {
  appendBubble("assistant", "system", message);
}

function deriveSessionTitle(text, skillName) {
  const clean = (text || "").replace(/\s+/g, " ").trim();
  const headline = clean ? clean.slice(0, 32) : "";
  if (skillName && headline) return `${skillName} / ${headline}`;
  if (skillName) return skillName;
  return headline || "未命名会话";
}

function renderSessionCards() {
  const { active, archived, closed } = renderSessionList(state.sessions, state.sessionId, {
    showArchived: state.showArchived,
    archivedPanelCollapsed: state.archivedPanelCollapsed,
    showClosed: state.showClosed,
    closedPanelCollapsed: state.closedPanelCollapsed,
  });
  refs.sessionList.innerHTML = active;
  refs.archivedSessionList.innerHTML = archived;
  if (refs.closedSessionList) refs.closedSessionList.innerHTML = closed;
  refs.showArchivedBtn.textContent = state.showArchived ? "隐藏归档" : "显示归档";
  refs.showClosedBtn.textContent = state.showClosed ? "隐藏已关闭" : "显示已关闭";
  refs.archivedPanel.classList.toggle("collapsed", state.archivedPanelCollapsed || !state.showArchived);
  refs.toggleArchivedPanelBtn.textContent = state.archivedPanelCollapsed ? "展开归档" : "折叠归档";
  if (refs.closedPanel) {
    refs.closedPanel.classList.toggle("collapsed", state.closedPanelCollapsed || !state.showClosed);
    refs.toggleClosedPanelBtn.textContent = state.closedPanelCollapsed ? "展开已关闭" : "折叠已关闭";
  }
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
  state.sessions = [next, ...state.sessions.filter((item) => item.sessionId !== next.sessionId)].slice(0, 12);
  saveSessions();
  renderSessionCards();
}

function resetSessionView() {
  state.sessionId = null;
  state.lastPayload = null;
  state.lastActionError = null;
  state.loading = false;
  refs.messageText.value = "";
  historyItems.length = 0;
  refs.history.innerHTML = "";
  renderStructuredView({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
  updateHeader({ status: "idle" });
  renderSessionCards();
}

async function invokeSessionAction(path, loadingText, successMessage) {
  await withLoading(loadingText, async () => {
    if (!state.sessionId) {
      appendSystem("请先选择一个会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/${path}`, {
      method: "POST",
    });
    state.lastPayload = payload;
    state.lastActionError = null;
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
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

function normalizeStatus(stage) {
  return String(stage || "").replaceAll("_", " ");
}

function renderStructuredView(payload) {
  if (!payload) {
    refs.result.innerHTML = renderPayload({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
    return;
  }

  const document = payload.document || payload.extraction?.document || payload.current_document || null;
  const suggestedDocument = payload.suggested_document || null;
  const pendingItems = filterPendingItems(Array.isArray(payload.pending_items) ? payload.pending_items : []);
  const extraction = payload.extraction || {};
  const stage = String(payload.status || "");
  window.__REQ_STAGE__ = stage;
  window.__REQ_PENDING_PATHS__ = pendingItems.map((item) => item?.path).filter(Boolean);
  lastPendingPaths = pendingItems.map((item) => item?.path).filter(Boolean);
  state.currentDocument = document;
  lastDocumentPaths = collectDocumentPaths(document);
  const title = payload.message || normalizeStatus(stage) || "session";
  const actions = renderActionButtons(stage);
  const documentHtml = renderCurrentDocument(document, state.selectedPath);
  const pendingHtml = renderPendingItems(pendingItems, state.lastActionError);
  const suggestionHtml = renderSuggestionPanel(suggestedDocument ? payload : null, state.suggestionOnly);
  const json = {
    ...payload,
    document,
  };
  const extractionHtml = renderPayload(extraction);
  const detailHtml = renderSelectedFieldDetail(document, pendingItems, state.selectedPath, stage);
  const legendHtml = renderLegend();
  const expanded = Boolean(state.resultExpanded);

  refs.result.innerHTML = `
    <section class="summary-section">
      <div class="summary-head">
        <span class="summary-badge ${stage === "invalid" ? "invalid" : stage === "complete" ? "complete" : "pending"}">${escapeHtml(title)}</span>
        <span class="summary-muted">当前状态：${escapeHtml(stage || "unknown")}</span>
      </div>
      ${actions}
    </section>
    ${legendHtml}
    <details class="result-details" ${expanded ? "open" : ""}>
      <summary class="result-details-summary">
        <span>展开完整结果</span>
        <span class="result-details-hint">${expanded ? "收起" : "查看 current_document / pending / raw JSON"}</span>
      </summary>
      <div class="result-grid">
        <section class="summary-section result-panel">
          <div class="summary-subhead">current_document</div>
          ${documentHtml}
        </section>
        ${suggestionHtml}
        <section class="summary-section result-panel">
          <div class="summary-subhead">field_detail</div>
          ${detailHtml}
        </section>
        <section class="summary-section result-panel">
          <div class="summary-subhead">pending_items</div>
          ${pendingHtml}
        </section>
        <section class="summary-section result-panel">
          <div class="summary-subhead">extraction</div>
          ${extractionHtml}
        </section>
        <section class="summary-section result-panel">
          <div class="summary-subhead">原始响应</div>
          ${renderPayload(json)}
        </section>
      </div>
    </details>
  `;
}

function filterPendingItems(items) {
  return (Array.isArray(items) ? items : []).filter((item) => normalizePendingQuality(item?.quality) !== "clear");
}

function renderLegend() {
  return `
    <section class="summary-section result-panel legend-panel">
      <div class="summary-subhead">legend</div>
      <div class="legend-list">
        <span class="legend-item locked">locked</span>
        <span class="legend-item editable">editable</span>
        <span class="legend-item matched">matched pending</span>
        <span class="legend-item conflicting">conflicting</span>
        <span class="legend-item ambiguous">ambiguous</span>
        <span class="legend-item underspecified">underspecified</span>
      </div>
    </section>
  `;
}

function renderSelectedFieldDetail(document, pendingItems, selectedPath, stage) {
  if (!selectedPath) {
    return `<div class="summary-note">点击字段树中的某一项，可在这里查看字段详情。</div>`;
  }
  const value = getValueByPath(document, selectedPath);
  const pending = Array.isArray(pendingItems)
    ? pendingItems.filter((item) => normalizePendingQuality(item?.quality) !== "clear" && pathMatches(item?.path, selectedPath))
    : [];
  const locked = isDocumentLocked(selectedPath, stage);
  const editable = isDocumentEditable(selectedPath, stage);
  const status = locked ? "locked" : editable ? "editable" : "neutral";
  return `
    <div class="field-detail ${status}">
      <div class="field-detail-head">
        <div class="field-detail-path">${escapeHtml(selectedPath)}</div>
        <div class="field-detail-badges">
          <span class="summary-pill">${escapeHtml(status)}</span>
          ${pending.length ? `<span class="summary-pill">${pending.length} pending</span>` : ""}
        </div>
      </div>
      <div class="field-detail-value">${escapeHtml(formatDetailValue(value))}</div>
      <div class="field-detail-meta">
        <div>locked: ${locked ? "yes" : "no"}</div>
        <div>editable: ${editable ? "yes" : "no"}</div>
        <div>stage: ${escapeHtml(stage || "unknown")}</div>
      </div>
      <div class="field-detail-actions">
        <button type="button" class="ghost" data-detail-action="next-pending">下一个相关缺口</button>
      </div>
      ${
        pending.length
          ? `
            <div class="field-detail-pending">
              <div class="summary-subhead">related pending items</div>
              <div class="field-detail-pending-list">
                ${pending
                  .map(
                    (item) => `
                      <button type="button" class="field-detail-pending-item ${escapeHtml(normalizePendingQuality(item.quality))}" data-pending-target="${escapeHtml(item.path || "unknown")}">
                        <div class="field-detail-pending-path">${escapeHtml(item.path || "unknown")}</div>
                        <div class="field-detail-pending-reason">${escapeHtml(item.reason || item.message || "Pending item")}</div>
                        <div class="field-detail-pending-badges">
                          <span class="summary-pill summary-pill-${escapeHtml(normalizePendingQuality(item.quality))}">${escapeHtml(pendingQualityLabel(normalizePendingQuality(item.quality)))}</span>
                        </div>
                      </button>
                    `
                  )
                  .join("")}
              </div>
            </div>
          `
          : `<div class="summary-note">没有找到和这个字段直接关联的 pending item。</div>`
      }
    </div>
  `;
}

function handleResultActionClick(event) {
  const detailAction = event.target.closest("[data-detail-action]");
  if (detailAction) {
    const detailActionName = detailAction.dataset.detailAction;
    if (detailActionName === "next-pending") {
      const nextPath = findNextPendingPath(state.selectedPath, lastDocumentPaths, lastPendingPaths);
      if (nextPath) {
        state.selectedPath = nextPath;
        renderStructuredView(state.lastPayload);
      } else {
        appendSystem("当前没有可跳转的相关缺口。");
      }
    }
    return;
  }
  const pendingTarget = event.target.closest("[data-pending-target]");
  if (pendingTarget) {
    state.selectedPath = pendingTarget.dataset.pendingTarget || null;
    renderStructuredView(state.lastPayload);
    return;
  }
  const suggestionAction = event.target.closest("[data-suggestion-action]");
  if (suggestionAction) {
    if (suggestionAction.dataset.suggestionAction === "toggle-suggestion-only") {
      state.suggestionOnly = !state.suggestionOnly;
      saveUiState({ suggestionOnly: state.suggestionOnly });
      renderStructuredView(state.lastPayload);
    }
    return;
  }
  const docTarget = event.target.closest("[data-doc-path]");
  if (docTarget) {
    state.selectedPath = docTarget.dataset.docPath || null;
    renderStructuredView(state.lastPayload);
    return;
  }
  const sessionActionTarget = event.target.closest("[data-session-action]");
  if (!sessionActionTarget) return;
  const sessionActionName = sessionActionTarget.dataset.sessionAction;
  if (sessionActionName === "suggest-final") {
    invokeSuggestion().catch((err) => {
      state.lastActionError = err?.payload || null;
      renderStructuredView(state.lastPayload);
      appendSystem(formatActionError(err));
    });
    return;
  }
  if (sessionActionName === "apply-suggestion") {
    applySuggestion().catch((err) => {
      state.lastActionError = err?.payload || null;
      renderStructuredView(state.lastPayload);
      appendSystem(formatActionError(err));
    });
    return;
  }
  if (!isSessionAction(sessionActionName)) return;
  const entry = getSessionActionEntry(sessionActionName);
  if (!entry) return;
  invokeSessionAction(sessionActionName, entry.loadingText, entry.successMessage).catch((err) => {
    state.lastActionError = err?.payload || null;
    renderStructuredView(state.lastPayload);
    appendSystem(formatActionError(err));
  });
}

async function invokeSuggestion() {
  await withLoading("生成补全候选中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先选择一个会话。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/suggest-final`, {
      method: "POST",
      body: JSON.stringify({ scope: "all", strictness: "balanced", include_test_cases: true, include_logic: true }),
    });
    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    appendSystem("已生成补全候选");
    upsertSessionSummary({
      sessionId: state.sessionId,
      title: state.sessions.find((item) => item.sessionId === state.sessionId)?.title || state.sessionId,
      status: payload.status,
      skillName: payload.skill_name,
      updatedAt: new Date().toISOString(),
    });
  });
}

async function applySuggestion() {
  await withLoading("应用补全候选中...", async () => {
    if (!state.sessionId) {
      appendSystem("请先选择一个会话。");
      return;
    }
    const suggestion = state.lastPayload?.suggested_document;
    if (!suggestion) {
      appendSystem("当前没有可应用的补全候选。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/apply-suggestion`, {
      method: "POST",
      body: JSON.stringify({ suggested_document: suggestion }),
    });
    state.lastPayload = payload;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    appendSystem("已应用补全候选");
    upsertSessionSummary({
      sessionId: state.sessionId,
      title: state.sessions.find((item) => item.sessionId === state.sessionId)?.title || state.sessionId,
      status: payload.status,
      skillName: payload.skill_name,
      updatedAt: new Date().toISOString(),
    });
  });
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

function findNextPendingPath(currentPath, documentPaths, pendingPaths) {
  const pendingSet = new Set((Array.isArray(pendingPaths) ? pendingPaths : []).filter(Boolean));
  const ordered = Array.isArray(documentPaths) ? documentPaths.filter(Boolean) : [];
  const list = ordered.filter((path) => pendingSet.has(path));
  if (!list.length) {
    const fallback = Array.isArray(pendingPaths) ? pendingPaths.filter(Boolean) : [];
    return fallback[0] || null;
  }
  if (!currentPath) return list[0];
  const currentIndex = list.findIndex((path) => pathMatches(path, currentPath));
  if (currentIndex < 0) return list[0];
  return list[(currentIndex + 1) % list.length] || null;
}

function normalizePendingQuality(quality) {
  const value = String(quality || "clear").toLowerCase();
  if (value === "conflicting") return "conflicting";
  if (value === "ambiguous") return "ambiguous";
  if (value === "underspecified") return "underspecified";
  if (value === "clear" || value === "") return "clear";
  return "other";
}

function pendingQualityLabel(quality) {
  if (quality === "conflicting") return "冲突";
  if (quality === "ambiguous") return "歧义";
  if (quality === "underspecified") return "未明确";
  if (quality === "clear") return "缺口";
  return "其他";
}

function getValueByPath(document, path) {
  if (!document || !path) return null;
  const segments = String(path).split(".");
  let current = document;
  for (const segment of segments) {
    if (current == null) return null;
    if (Array.isArray(current)) {
      const indexMatch = segment.match(/^(\d+)$/);
      if (!indexMatch) return null;
      current = current[Number(indexMatch[1])];
    } else {
      current = current[segment];
    }
  }
  return current ?? null;
}

function pathMatches(a, b) {
  if (!a || !b) return false;
  return a === b || a.startsWith(`${b}.`) || b.startsWith(`${a}.`);
}

function isDocumentLocked(path, stage) {
  const currentStage = String(stage || window.__REQ_STAGE__ || "");
  if (!currentStage) return false;
  if (currentStage === "confirm_test" || currentStage === "archived") return true;
  if (currentStage === "confirm_requirement") {
    return path.startsWith("test_cases") || path.startsWith("atomic_action_plans") || path.startsWith("coverage") || path.startsWith("audit");
  }
  return false;
}

function isDocumentEditable(path, stage) {
  const currentStage = String(stage || window.__REQ_STAGE__ || "");
  if (!currentStage || currentStage === "need_more_info" || currentStage === "draft_requirement") return true;
  if (currentStage === "draft_test") {
    return !path.startsWith("coverage") && !path.startsWith("audit");
  }
  return false;
}

function formatDetailValue(value) {
  if (value === null || value === undefined || value === "") return "未填写";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value, null, 2);
}

async function sendMessage() {
  await withLoading("补充中...", async () => {
    const text = refs.messageText.value.trim();
    if (!text) {
      appendSystem("请输入消息。");
      return;
    }

    if (!state.sessionId) {
      const apiBase = refs.apiBase.value.trim().replace(/\/$/, "");
      state.apiBase = apiBase || state.apiBase;
      const payload = await requestJson(`${state.apiBase}/sessions`, {
        method: "POST",
        body: JSON.stringify({ text, skill_name: null }),
      });

      state.sessionId = payload.session_id;
      state.lastPayload = payload;
      state.lastActionError = null;
      state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
      updateHeader(payload);
      renderStructuredView(payload);
      replaceHistory(payload.history || []);
      if (!payload.history?.length) {
        appendBubble("user", "需求", text);
        appendBubble("assistant", payload.status || "need_more_info", payload.message || "已创建会话");
      }
      refs.messageText.value = "";
      writeDraft(payload.session_id, { messageText: text });
      upsertSessionSummary({
        sessionId: payload.session_id,
        title: deriveSessionTitle(text, payload.skill_name),
        status: payload.status,
        skillName: payload.skill_name,
        updatedAt: new Date().toISOString(),
      });
      return;
    }

    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/messages`, {
      method: "POST",
      body: JSON.stringify({ text }),
    });

    state.lastPayload = payload;
    state.lastActionError = null;
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    replaceHistory(payload.history || []);
    if (!payload.history?.length) {
      appendBubble("user", "补充", text);
      appendBubble("assistant", payload.status || "need_more_info", payload.message || "已收到补充");
    }
    refs.messageText.value = "";
    writeDraft(state.sessionId, { messageText: text });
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
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    replaceHistory(payload.history || []);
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
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    appendSystem(`会话 ${state.sessionId} 已关闭`);
    state.sessions = state.sessions.map((item) =>
      item.sessionId === state.sessionId
        ? { ...item, status: "closed", archived: false, updatedAt: new Date().toISOString() }
        : item
    );
    saveSessions();
    renderSessionCards();
    resetSessionView();
  });
}

async function switchSession(sessionId) {
  await withLoading("切换会话中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${sessionId}`);
    state.sessionId = sessionId;
    state.lastPayload = payload;
    state.lastActionError = null;
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    replaceHistory(payload.history || []);
    appendSystem(`已切换到会话 ${sessionId}`);
    applyDraft(sessionId, refs);
    renderSessionCards();
  });
}

function bindEvents() {
  refs.sendBtn.addEventListener("click", () => sendMessage().catch((err) => appendSystem(err.message)));
  refs.refreshBtn.addEventListener("click", () => refreshSession().catch((err) => appendSystem(err.message)));
  refs.closeBtn.addEventListener("click", () => closeSession().catch((err) => appendSystem(err.message)));
  refs.newSessionBtn.addEventListener("click", () => resetSessionView());
  refs.showArchivedBtn.addEventListener("click", () => {
    state.showArchived = !state.showArchived;
    saveUiState({ showArchived: state.showArchived });
    renderSessionCards();
  });
  refs.showClosedBtn.addEventListener("click", () => {
    state.showClosed = !state.showClosed;
    saveUiState({ showClosed: state.showClosed });
    renderSessionCards();
  });
  refs.result.addEventListener("click", handleResultActionClick);
  refs.toggleArchivedPanelBtn.addEventListener("click", () => {
    state.archivedPanelCollapsed = !state.archivedPanelCollapsed;
    saveUiState({ archivedPanelCollapsed: state.archivedPanelCollapsed });
    renderSessionCards();
  });
  refs.toggleClosedPanelBtn.addEventListener("click", () => {
    state.closedPanelCollapsed = !state.closedPanelCollapsed;
    saveUiState({ closedPanelCollapsed: state.closedPanelCollapsed });
    renderSessionCards();
  });
  refs.sessionList.addEventListener("click", handleSessionListClick);
  refs.archivedSessionList.addEventListener("click", handleSessionListClick);
  refs.messageText.addEventListener("input", () => writeDraft(state.sessionId || "__new__", { messageText: refs.messageText.value }));
  refs.history.addEventListener("scroll", () => {});
}

function handleSessionListClick(event) {
  const button = event.target.closest("[data-session-id]");
  if (!button) return;
  const sessionId = button.dataset.sessionId;
  const deleteTarget = event.target.closest(".delete");
  const session = state.sessions.find((item) => item.sessionId === sessionId);
  if (!session) return;
  if (deleteTarget) {
    event.stopPropagation();
    if (sessionId === state.sessionId) {
      closeSession().catch((err) => appendSystem(err.message));
    } else {
      appendSystem("请先切换到当前会话，再执行关闭。");
    }
    return;
  }
  switchSession(sessionId).catch((err) => appendSystem(err.message));
}

function init() {
  loadSessions();
  const persistedUi = loadUiState();
  state.showArchived = Boolean(persistedUi.showArchived);
  state.archivedPanelCollapsed = Boolean(persistedUi.archivedPanelCollapsed);
  state.showClosed = Boolean(persistedUi.showClosed);
  state.closedPanelCollapsed = Boolean(persistedUi.closedPanelCollapsed);
  state.suggestionOnly = Boolean(persistedUi.suggestionOnly);
  state.resultExpanded = Boolean(persistedUi.resultExpanded);
  state.maxRounds = state.lastPayload?.max_rounds ?? state.maxRounds ?? 20;
  if (refs.apiBase?.value) {
    state.apiBase = refs.apiBase.value.trim().replace(/\/$/, "") || state.apiBase;
  }
  bindEvents();
  updateHeader();
  renderSessionCards();
  applyDraft(state.sessionId, refs);
  if (state.sessionId && state.lastPayload?.history) {
    replaceHistory(state.lastPayload.history);
  }
  renderStructuredView({ hint: "请先输入需求文档并创建会话。页面会直接展示服务端返回的 JSON。" });
}

init();
