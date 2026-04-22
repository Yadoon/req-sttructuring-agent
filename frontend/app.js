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
  renderSessionList,
} from "./renderers.js";
import { renderSuggestionComparePanel } from "./components/suggestionComparePanel.js";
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
  testArtifactsBtn: el("testArtifactsBtn"),
  closeBtn: el("closeBtn"),
  newSessionBtn: el("newSessionBtn"),
  resultModal: el("resultModal"),
  resultModalBody: el("resultModalBody"),
  resultModalTitle: el("resultModalTitle"),
  closeResultModalBtn: el("closeResultModalBtn"),
  testArtifactsModal: el("testArtifactsModal"),
  testArtifactsModalBody: el("testArtifactsModalBody"),
  closeTestArtifactsModalBtn: el("closeTestArtifactsModalBtn"),
  refreshTestArtifactsBtn: el("refreshTestArtifactsBtn"),
  backfillTestCasesBtn: el("backfillTestCasesBtn"),
  generateTestPlansBtn: el("generateTestPlansBtn"),
  exportTestArtifactsBtn: el("exportTestArtifactsBtn"),
};

const historyItems = [];
let lastPendingPaths = [];
let lastDocumentPaths = [];

function setLoading(isLoading, text = "加载中...") {
  state.loading = isLoading;
  const buttons = [refs.sendBtn, refs.refreshBtn, refs.testArtifactsBtn, refs.backfillTestCasesBtn, refs.closeBtn, refs.newSessionBtn].filter(Boolean);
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
  state.testArtifacts = null;
  state.selectedTestCaseIds = [];
  closeTestArtifactsModal();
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
    state.lastSuggestionId = payload.latest_suggestion_id || null;
    state.lastActionError = null;
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    openResultModal();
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
    refs.result.innerHTML = renderResultSummary(null);
    closeResultModal();
    return;
  }

  const document = payload.document || payload.extraction?.document || payload.current_document || null;
  const suggestedDocument = payload.suggested_document || null;
  const pendingItems = filterPendingItems(Array.isArray(payload.pending_items) ? payload.pending_items : []);
  const extraction = payload.extraction || {};
  const stage = String(payload.status || "");
  const resultMeta = buildResultMeta(payload, pendingItems, suggestedDocument);
  window.__REQ_STAGE__ = stage;
  window.__REQ_PENDING_PATHS__ = pendingItems.map((item) => item?.path).filter(Boolean);
  lastPendingPaths = pendingItems.map((item) => item?.path).filter(Boolean);
  state.currentDocument = document;
  lastDocumentPaths = collectDocumentPaths(document);
  const title = payload.message || normalizeStatus(stage) || "session";
  const actions = renderActionButtons(stage);
  refs.result.innerHTML = renderResultSummary(resultMeta, title, stage, actions);
  renderResultModal(payload, resultMeta);
}

function buildResultMeta(payload, pendingItems, suggestedDocument) {
  const conflicts = pendingItems.filter((item) => normalizePendingQuality(item?.quality) === "conflicting").length;
  const requireHuman = pendingItems.filter((item) => normalizePendingQuality(item?.quality) !== "clear").length;
  const totalPending = Array.isArray(payload.pending_items) ? payload.pending_items.length : 0;
  const completion = payload.completion ?? payload.progress ?? (payload.status === "complete" ? 100 : suggestedDocument ? 85 : pendingItems.length ? 55 : 75);
  return {
    completion,
    canConfirm: Boolean(payload.can_confirm ?? payload.needs_confirmation === false ?? payload.status === "complete"),
    humanCount: requireHuman,
    pendingCount: totalPending,
    conflictCount: conflicts,
    confidence: payload.confidence ?? payload.suggestion_confidence ?? null,
    candidate: Boolean(suggestedDocument),
    stage: String(payload.status || "unknown"),
  };
}

function renderResultSummary(meta, title = "session", stage = "unknown", actions = "") {
  const cards = meta
    ? `
      <div class="result-summary-grid">
        <div class="result-metric"><span>完成度</span><strong>${escapeHtml(String(meta.completion ?? "-"))}%</strong></div>
        <div class="result-metric"><span>可确认</span><strong>${meta.canConfirm ? "是" : "否"}</strong></div>
        <div class="result-metric"><span>待人工</span><strong>${escapeHtml(String(meta.humanCount ?? 0))}</strong></div>
        <div class="result-metric"><span>pending</span><strong>${escapeHtml(String(meta.pendingCount ?? 0))}</strong></div>
        <div class="result-metric"><span>冲突</span><strong>${escapeHtml(String(meta.conflictCount ?? 0))}</strong></div>
        <div class="result-metric"><span>置信度</span><strong>${meta.confidence === null || meta.confidence === undefined ? "-" : escapeHtml(String(meta.confidence))}</strong></div>
      </div>
    `
    : `<div class="summary-note">暂无结果。请先输入需求文档并创建会话。</div>`;
  return `
    <section class="summary-section result-summary-card">
      <div class="summary-head">
        <span class="summary-badge ${stage === "invalid" ? "invalid" : stage === "complete" ? "complete" : meta?.candidate ? "candidate" : "pending"}">${escapeHtml(title)}</span>
        <span class="summary-muted">当前状态：${escapeHtml(stage || "unknown")}</span>
      </div>
      ${cards}
      <div class="summary-actions summary-actions-inline">
        ${actions}
        <button class="ghost" type="button" data-result-action="open-result-details">查看详情</button>
      </div>
    </section>
  `;
}

function renderResultModal(payload, meta) {
  if (!refs.resultModal || !refs.resultModalBody) return;
  const currentDocument = payload.current_document || payload.document || payload.extraction?.document || null;
  const suggestedDocument = payload.suggested_document || null;
  const pendingItems = filterPendingItems(Array.isArray(payload.pending_items) ? payload.pending_items : []);
  const currentDocumentHtml = renderCurrentDocument(currentDocument, state.selectedPath);
  const candidateDocumentHtml = suggestedDocument ? renderSuggestionComparePanel(payload, state.suggestionOnly) : `<div class="summary-note">暂无 final 建议</div>`;
  refs.resultModalTitle.textContent = meta?.candidate ? "Suggested Final" : "Details";
  refs.resultModalBody.innerHTML = `
    <div class="modal-summary">
      <div class="result-summary-grid">
        <div class="result-metric"><span>完成度</span><strong>${escapeHtml(String(meta?.completion ?? "-"))}%</strong></div>
        <div class="result-metric"><span>可确认</span><strong>${meta?.canConfirm ? "是" : "否"}</strong></div>
        <div class="result-metric"><span>待人工</span><strong>${escapeHtml(String(meta?.humanCount ?? 0))}</strong></div>
        <div class="result-metric"><span>pending</span><strong>${escapeHtml(String(meta?.pendingCount ?? 0))}</strong></div>
        <div class="result-metric"><span>冲突</span><strong>${escapeHtml(String(meta?.conflictCount ?? 0))}</strong></div>
        <div class="result-metric"><span>置信度</span><strong>${meta?.confidence === null || meta?.confidence === undefined ? "-" : escapeHtml(String(meta.confidence))}</strong></div>
      </div>
    </div>
    <div class="modal-panel modal-panel-warning">
      <div class="modal-panel-head"><h3>待处理项</h3><span>${escapeHtml(String(pendingItems.length))}</span></div>
      <div class="summary-note">这里展示当前文档中仍需要人工确认或补全的字段。</div>
      ${renderPendingItems(pendingItems, state.lastActionError)}
    </div>
    <div class="modal-nav">
      <button type="button" class="ghost" data-modal-jump="current">当前稿</button>
      <button type="button" class="ghost" data-modal-jump="candidate">建议稿</button>
      <button type="button" class="ghost" data-modal-jump="diff">差异</button>
      <button type="button" class="ghost" data-modal-jump="gaps">缺口</button>
    </div>
    <section id="modal-current" class="modal-panel modal-panel-current">
      <div class="modal-panel-head"><h3>当前稿</h3><span>current_document</span></div>
      ${currentDocumentHtml}
    </section>
    <section id="modal-candidate" class="modal-panel modal-panel-candidate">
      <div class="modal-panel-head"><h3>建议稿</h3><span>${suggestedDocument ? "suggested_document" : "暂无建议"}</span><span class="summary-pill">final</span></div>
      ${candidateDocumentHtml}
    </section>
    <section id="modal-diff" class="modal-panel">
      <div class="modal-panel-head"><h3>差异</h3><span>${escapeHtml(String(Array.isArray(payload.diff_summary) ? payload.diff_summary.length : 0))}</span></div>
      <div class="summary-note">Diff details are shown in the compare panel.</div>
    </section>
    
  `;
  refs.resultModal.classList.toggle("show", state.resultModalOpen);
  refs.resultModal.setAttribute("aria-hidden", state.resultModalOpen ? "false" : "true");
}

function renderTestArtifactsModal() {
  if (!refs.testArtifactsModal || !refs.testArtifactsModalBody) return;
  const payload = state.testArtifacts;
  if (!payload) {
    refs.testArtifactsModalBody.innerHTML = `
      <div class="summary-note">还没有加载测试工件。点击“刷新”后会拉取当前会话的测试用例与测试计划。</div>
    `;
    refs.testArtifactsModal.classList.toggle("show", state.testArtifactsModalOpen);
    refs.testArtifactsModal.setAttribute("aria-hidden", state.testArtifactsModalOpen ? "false" : "true");
    return;
  }
  const cases = Array.isArray(payload.test_cases) ? payload.test_cases : [];
  const plans = Array.isArray(payload.atomic_action_plans) ? payload.atomic_action_plans : [];
  const planByCaseId = new Map(plans.filter(Boolean).map((item) => [String(item.case_id || ""), item]));
  const selectedCount = state.selectedTestCaseIds.length;
  const rows = cases.length
    ? cases
        .map((item) => {
          const caseId = String(item.case_id || "");
          const plan = planByCaseId.get(caseId);
          const checked = state.selectedTestCaseIds.includes(caseId) ? "checked" : "";
          return `
            <tr class="${plan ? "has-plan" : "no-plan"}">
              <td><input type="checkbox" data-test-case-select="${escapeHtml(caseId)}" ${checked} /></td>
              <td>
                <div class="table-title">${escapeHtml(item.title || "-")}</div>
                <div class="table-subtle">${escapeHtml(caseId || "-")}</div>
              </td>
              <td>${escapeHtml(item.test_level || "-")}</td>
              <td>${escapeHtml(item.priority || "-")}</td>
              <td>${escapeHtml(item.type || "-")}</td>
              <td>${plan ? `<span class="summary-pill summary-pill-matched">已有计划</span>` : `<span class="summary-pill summary-pill-underspecified">未生成</span>`}</td>
              <td>${plan ? escapeHtml(plan.title || "-") : "-"}</td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="7"><div class="summary-note">当前会话还没有测试用例。</div></td></tr>`;
  refs.testArtifactsModalBody.innerHTML = `
    <div class="modal-summary">
      <div class="result-summary-grid">
        <div class="result-metric"><span>测试用例</span><strong>${escapeHtml(String(cases.length))}</strong></div>
        <div class="result-metric"><span>测试计划</span><strong>${escapeHtml(String(plans.length))}</strong></div>
        <div class="result-metric"><span>已勾选</span><strong>${escapeHtml(String(selectedCount))}</strong></div>
        <div class="result-metric"><span>会话状态</span><strong>${escapeHtml(String(payload.status || "-"))}</strong></div>
      </div>
    </div>
    <div class="table-toolbar">
      <div class="summary-note">可先点击“补充测试用例”扩展当前会话的用例，再勾选用例补充测试计划或导出 JSON。表格会优先展示已有计划的用例状态。</div>
    </div>
    <div class="table-shell">
      <table class="artifact-table">
        <thead>
          <tr>
            <th></th>
            <th>测试用例</th>
            <th>级别</th>
            <th>优先级</th>
            <th>类型</th>
            <th>计划状态</th>
            <th>计划标题</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
  `;
  refs.testArtifactsModal.classList.toggle("show", state.testArtifactsModalOpen);
  refs.testArtifactsModal.setAttribute("aria-hidden", state.testArtifactsModalOpen ? "false" : "true");
}

async function loadTestArtifacts() {
  if (!state.sessionId) {
    appendSystem("请先选择一个会话。");
    return;
  }
  await withLoading("加载测试工件中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-artifacts`);
    state.testArtifacts = payload;
    const cases = Array.isArray(payload.test_cases) ? payload.test_cases : [];
    const selected = new Set(state.selectedTestCaseIds);
    state.selectedTestCaseIds = cases.filter((item) => selected.has(String(item.case_id || ""))).map((item) => String(item.case_id || ""));
    state.testArtifactsLoading = false;
    state.testArtifactsModalOpen = true;
    renderTestArtifactsModal();
  });
}

async function generateSelectedTestPlans() {
  if (!state.sessionId) {
    appendSystem("请先选择一个会话。");
    return;
  }
  const caseIds = [...state.selectedTestCaseIds];
  if (!caseIds.length) {
    appendSystem("请先勾选要补充测试计划的测试用例。");
    return;
  }
  await withLoading("补充测试计划中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-plans`, {
      method: "POST",
      body: JSON.stringify({ case_ids: caseIds }),
    });
    state.lastPayload = state.lastPayload || {};
    state.testArtifacts = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-artifacts`);
    state.selectedTestCaseIds = caseIds;
    state.testArtifactsModalOpen = true;
    renderTestArtifactsModal();
    renderStructuredView(state.lastPayload);
    appendSystem(`已补充 ${Array.isArray(payload.generated_case_ids) ? payload.generated_case_ids.length : 0} 个测试计划。`);
  });
}

async function backfillTestCases() {
  if (!state.sessionId) {
    appendSystem("请先选择一个会话。");
    return;
  }
  await withLoading("补充测试用例中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-cases/backfill`, {
      method: "POST",
      body: JSON.stringify({}),
    });
    state.lastPayload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}`);
    state.testArtifacts = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-artifacts`);
    state.testArtifactsModalOpen = true;
    renderStructuredView(state.lastPayload);
    renderTestArtifactsModal();
    appendSystem(`已补充 ${Number(payload.generated_test_cases || 0)} 个测试用例。`);
  });
}

async function exportSelectedTestArtifacts() {
  if (!state.sessionId) {
    appendSystem("请先选择一个会话。");
    return;
  }
  const caseIds = [...state.selectedTestCaseIds];
  if (!caseIds.length) {
    appendSystem("请先勾选要导出的测试用例。");
    return;
  }
  await withLoading("导出测试工件中...", async () => {
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/test-artifacts/export`, {
      method: "POST",
      body: JSON.stringify({ case_ids: caseIds }),
    });
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${state.sessionId}-test-artifacts.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    appendSystem(`已导出 ${caseIds.length} 个测试用例的测试工件。`);
  });
}

function openTestArtifactsModal() {
  state.testArtifactsModalOpen = true;
  renderTestArtifactsModal();
}

function closeTestArtifactsModal() {
  state.testArtifactsModalOpen = false;
  if (refs.testArtifactsModal) refs.testArtifactsModal.classList.remove("show");
  if (refs.testArtifactsModal) refs.testArtifactsModal.setAttribute("aria-hidden", "true");
}

function handleResultModalClick(event) {
  const jumpTarget = event.target.closest("[data-modal-jump]");
  if (jumpTarget) {
    const sectionId = `modal-${jumpTarget.dataset.modalJump || ""}`;
    const section = refs.resultModalBody?.querySelector(`#${CSS.escape(sectionId)}`);
    if (section) section.scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  if (event.target === refs.resultModal) {
    closeResultModal();
  }
}

function handleTestArtifactsModalClick(event) {
  const selectTarget = event.target.closest("[data-test-case-select]");
  if (selectTarget) {
    const caseId = String(selectTarget.dataset.testCaseSelect || "");
    if (!caseId) return;
    const next = new Set(state.selectedTestCaseIds);
    if (selectTarget.checked) next.add(caseId);
    else next.delete(caseId);
    state.selectedTestCaseIds = [...next];
    renderTestArtifactsModal();
    return;
  }
  if (event.target === refs.testArtifactsModal) {
    closeTestArtifactsModal();
  }
}

function renderModalFactsAndLogic(document) {
  const facts = Array.isArray(document?.source_facts) ? document.source_facts : [];
  const logic = Array.isArray(document?.derived_logic) ? document.derived_logic : [];
  return `
    <div class="modal-subgrid">
      <div class="modal-card-block">
        <div class="summary-subhead">source_facts</div>
        ${facts.length ? facts.map((item) => renderModalListItem(item, ["fact_id", "fact_type", "text", "confidence"])).join("") : `<div class="summary-note">暂无 source_facts。</div>`}
      </div>
      <div class="modal-card-block">
        <div class="summary-subhead">derived_logic</div>
        ${logic.length ? logic.map((item) => renderModalListItem(item, ["logic_id", "logic_type", "name", "source_fact_ids", "confidence"])).join("") : `<div class="summary-note">暂无 derived_logic。</div>`}
      </div>
    </div>
  `;
}

function renderModalTestCases(document) {
  const cases = Array.isArray(document?.test_cases) ? document.test_cases : [];
  return cases.length
    ? cases.map((item) => renderModalListItem(item, ["case_id", "title", "priority", "type", "linked_logic_ids"])).join("")
    : `<div class="summary-note">暂无 test_cases。</div>`;
}

function renderModalAtomicPlans(document) {
  const plans = Array.isArray(document?.atomic_action_plans) ? document.atomic_action_plans : [];
  return plans.length
    ? plans.map((item) => renderModalListItem(item, ["plan_id", "title", "case_id", "start_state", "entry_point"])).join("")
    : `<div class="summary-note">暂无 atomic_action_plans。</div>`;
}

function renderModalListItem(item, fields) {
  if (!item || typeof item !== "object") return "";
  const lines = fields
    .map((field) => {
      const value = item[field];
      if (value === null || value === undefined || value === "") return "";
      const rendered = Array.isArray(value) || typeof value === "object" ? JSON.stringify(value) : String(value);
      return `<div class="modal-field"><span>${escapeHtml(field)}</span><strong>${escapeHtml(rendered)}</strong></div>`;
    })
    .filter(Boolean)
    .join("");
  return `
    <article class="modal-list-item">
      ${lines}
    </article>
  `;
}

function openResultModal() {
  if (!refs.resultModal) return;
  state.resultModalOpen = true;
  refs.resultModal.classList.add("show");
  refs.resultModal.setAttribute("aria-hidden", "false");
  if (refs.resultModalBody) refs.resultModalBody.scrollTop = 0;
  refs.closeResultModalBtn?.focus?.();
}

function closeResultModal() {
  if (!refs.resultModal) return;
  state.resultModalOpen = false;
  refs.resultModal.classList.remove("show");
  refs.resultModal.setAttribute("aria-hidden", "true");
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
  const resultAction = event.target.closest("[data-result-action]");
  if (resultAction) {
    if (resultAction.dataset.resultAction === "open-result-details") {
      openResultModal();
    }
    return;
  }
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
    } else if (suggestionAction.dataset.suggestionAction === "reject-suggestion") {
      state.lastSuggestionId = null;
      state.lastActionError = null;
      state.suggestionOnly = false;
      saveUiState({ suggestionOnly: state.suggestionOnly });
      closeResultModal();
      appendSystem("已拒绝补全。");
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
    state.lastSuggestionId = payload.latest_suggestion_id || payload.suggestion_id || null;
    state.lastActionError = null;
    updateHeader(payload);
    renderStructuredView(payload);
    openResultModal();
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
    const suggestionId = state.lastSuggestionId || state.lastPayload?.suggestion_id || null;
    if (!suggestionId) {
      appendSystem("当前没有可应用的补全候选。");
      return;
    }
    const payload = await requestJson(`${state.apiBase}/sessions/${state.sessionId}/apply-suggestion`, {
      method: "POST",
      body: JSON.stringify({ suggestion_id: suggestionId }),
    });
    state.lastPayload = payload;
    state.lastSuggestionId = null;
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
      state.lastSuggestionId = payload.latest_suggestion_id || null;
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
    state.lastSuggestionId = payload.latest_suggestion_id || null;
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
    state.lastSuggestionId = payload.latest_suggestion_id || null;
    state.lastActionError = null;
    state.maxRounds = payload.max_rounds ?? state.maxRounds ?? 20;
    updateHeader(payload);
    renderStructuredView(payload);
    replaceHistory(payload.history || []);
    appendSystem(`已切换到会话 ${sessionId}`);
    applyDraft(sessionId, refs);
    state.testArtifacts = null;
    state.selectedTestCaseIds = [];
    closeTestArtifactsModal();
    renderSessionCards();
  });
}

function bindEvents() {
  refs.sendBtn.addEventListener("click", () => sendMessage().catch((err) => appendSystem(err.message)));
  refs.refreshBtn.addEventListener("click", () => refreshSession().catch((err) => appendSystem(err.message)));
  refs.testArtifactsBtn?.addEventListener("click", () => loadTestArtifacts().catch((err) => appendSystem(err.message)));
  refs.closeBtn.addEventListener("click", () => closeSession().catch((err) => appendSystem(err.message)));
  refs.newSessionBtn.addEventListener("click", () => resetSessionView());
  refs.closeResultModalBtn?.addEventListener("click", () => closeResultModal());
  refs.resultModal?.addEventListener("click", handleResultModalClick);
  refs.closeTestArtifactsModalBtn?.addEventListener("click", () => closeTestArtifactsModal());
  refs.testArtifactsModal?.addEventListener("click", handleTestArtifactsModalClick);
  refs.refreshTestArtifactsBtn?.addEventListener("click", () => loadTestArtifacts().catch((err) => appendSystem(err.message)));
  refs.backfillTestCasesBtn?.addEventListener("click", () => backfillTestCases().catch((err) => appendSystem(err.message)));
  refs.generateTestPlansBtn?.addEventListener("click", () => generateSelectedTestPlans().catch((err) => appendSystem(err.message)));
  refs.exportTestArtifactsBtn?.addEventListener("click", () => exportSelectedTestArtifacts().catch((err) => appendSystem(err.message)));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && state.testArtifactsModalOpen) {
      closeTestArtifactsModal();
      return;
    }
    if (event.key === "Escape" && state.resultModalOpen) {
      closeResultModal();
    }
  });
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
  refs.resultModalBody?.addEventListener("click", handleResultActionClick);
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

