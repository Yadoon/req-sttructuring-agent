export function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function renderPendingItems(items, lastActionError) {
  const pendingItems = Array.isArray(items) ? items : [];
  const blockingItems = normalizeBlockingItems(lastActionError);
  const mergedItems = dedupePendingItems([...blockingItems, ...pendingItems]);
  if (!mergedItems.length) {
    return `<div class="summary-note">当前没有未完成项，或者后端还没有返回 pending_items。div>`;
  }

  const groups = groupPendingItems(mergedItems);
  const cards = mergedItems.map((item) => renderPendingCard(item)).join("");

  return `
    <div class="pending-groups">
      ${renderPendingGroup("conflicting", "冲突", groups.conflicting)}
      ${renderPendingGroup("ambiguous", "歧义", groups.ambiguous)}
      ${renderPendingGroup("underspecified", "未明确", groups.underspecified)}
      ${renderPendingGroup("clear", "缺口", groups.clear)}
      ${renderPendingGroup("other", "其他", groups.other)}
    </div>
    <ul class="summary-list summary-cards">${cards}</ul>
  `;
}

export function renderCurrentDocument(document, selectedPath = null) {
  if (!document) return `<div class="summary-note">鏆傛棤 current_document銆?/div>`;
  const tree = renderDocumentTree(document, selectedPath);
  const json = `<details class="raw-details"><summary>鏌ョ湅鍘熷 JSON</summary><pre class="json-block">${escapeHtml(JSON.stringify(document, null, 2))}</pre></details>`;
  return `
    <div class="document-tree">${tree}</div>
    ${json}
  `;
}

export function collectDocumentPaths(document) {
  return flattenDocument(document).map((node) => node.path);
}

export function renderPayload(payload) {
  return `<pre class="json-block">${escapeHtml(JSON.stringify(payload, null, 2))}</pre>`;
}

export function renderHistory(history) {
  if (!history.length) {
    return `<div class="subtle">暂无对话历史，先创建会话并发送补充信息。div>`;
  }
  return history
    .map(
      (item, index) => `
        <div class="bubble ${item.role}" data-history-index="${index}">
          <div class="meta">${escapeHtml(item.title)}</div>
          <div class="bubble-body">${escapeHtml(item.content)}</div>
        </div>
      `
    )
    .join("");
}

export function renderSessionList(sessions, currentSessionId, { showArchived, archivedPanelCollapsed, showClosed, closedPanelCollapsed }) {
  const activeSessions = sessions
    .filter((session) => session.status !== "archived" && session.status !== "closed" && !session.archived)
    .slice()
    .sort((a, b) => {
      if (a.sessionId === currentSessionId) return -1;
      if (b.sessionId === currentSessionId) return 1;
      return new Date(b.updatedAt || 0) - new Date(a.updatedAt || 0);
    });
  const archivedSessions = sessions
    .filter((session) => session.status === "archived" || session.archived)
    .slice()
    .sort((a, b) => new Date(b.updatedAt || 0) - new Date(a.updatedAt || 0));
  const closedSessions = sessions
    .filter((session) => session.status === "closed")
    .slice()
    .sort((a, b) => new Date(b.updatedAt || 0) - new Date(a.updatedAt || 0));

  const active = activeSessions.length
    ? activeSessions.map((session) => sessionCard(session, currentSessionId)).join("")
    : '<div class="subtle">暂无会话，先创建一个新的需求分析会话。div>';
  const archived = showArchived && !archivedPanelCollapsed
    ? archivedSessions.length
      ? archivedSessions.map((session) => sessionCard(session, currentSessionId)).join("")
      : '<div class="subtle">鏆傛棤归档浼氳瘽銆?/div>'
    : "";
  const closed = showClosed && !closedPanelCollapsed
    ? closedSessions.length
      ? closedSessions.map((session) => sessionCard(session, currentSessionId)).join("")
      : '<div class="subtle">暂无已关闭会话。div>'
    : "";

  return { active, archived, closed };
}

export function renderActionButtons(stage) {
  const buttons = [];
  if (stage === "need_more_info" || stage === "draft_requirement") {
    buttons.push(`<button type="button" data-session-action="confirm-requirement">确认需求button>`);
    buttons.push(`<button class="ghost" type="button" data-session-action="suggest-final">智能补全</button>`);
  } else if (stage === "confirm_requirement") {
    buttons.push(`<button class="ghost" type="button" data-session-action="reopen-requirement">解锁需求button>`);
    buttons.push(`<button type="button" data-session-action="confirm-test">确认测试</button>`);
  } else if (stage === "draft_test") {
    buttons.push(`<button class="ghost" type="button" data-session-action="reopen-requirement">返回需求button>`);
    buttons.push(`<button class="ghost" type="button" data-session-action="suggest-final">智能补全</button>`);
    buttons.push(`<button type="button" data-session-action="confirm-test">确认测试</button>`);
  } else if (stage === "confirm_test") {
    buttons.push(`<button class="ghost" type="button" data-session-action="reopen-test">解锁测试</button>`);
    buttons.push(`<button type="button" data-session-action="archive">归档</button>`);
  }
  return buttons.length ? `<div class="summary-actions">${buttons.join("")}</div>` : "";
}

function renderPendingCard(item) {
  const path = item.path || "unknown";
  const status = item.status || "missing";
  const reason = item.reason || "";
  const priority = item.priority || "";
  const source = item.source || "";
  const blockingBy = Array.isArray(item.blocking_by) ? item.blocking_by : [];
  const quality = normalizePendingQuality(item.quality);
  return `
    <li class="summary-card ${escapeHtml(quality)}" data-pending-path="${escapeHtml(path)}">
      <div class="summary-card-head">
        <button type="button" class="summary-card-title pending-link" data-pending-target="${escapeHtml(path)}">${escapeHtml(path)}</button>
        <span class="summary-pill summary-pill-${escapeHtml(quality)}">${escapeHtml(pendingQualityLabel(quality))}</span>
      </div>
      <div class="summary-card-body">${escapeHtml(reason || "Pending item")}</div>
      <div class="summary-card-foot">
        ${priority ? `<span class="pending-meta">priority: ${escapeHtml(priority)}</span>` : ""}
        ${source ? `<span class="pending-meta">source: ${escapeHtml(source)}</span>` : ""}
        ${quality ? `<span class="pending-meta">quality: ${escapeHtml(quality)}</span>` : ""}
        ${blockingBy.length ? `<span class="pending-meta">blocking_by: ${escapeHtml(blockingBy.join(", "))}</span>` : ""}
      </div>
    </li>
  `;
}

function sessionCard(session, currentSessionId) {
  return `
    <button
      type="button"
      class="session-item ${session.sessionId === currentSessionId ? "active" : ""} ${session.archived ? "archived" : ""}"
      data-session-id="${escapeHtml(session.sessionId)}"
    >
      <span class="session-top">
        <span class="title">${escapeHtml(session.title)}</span>
        <span class="delete" title="${session.archived ? "恢复" : "归档"}">${session.archived ? "↺" : "×"}</span>
      </span>
      <span class="meta">${escapeHtml(session.sessionId)}</span>
      <span class="meta">${escapeHtml(session.status)}${session.skillName ? ` / ${escapeHtml(session.skillName)}` : ""}</span>
      <span class="meta">更新于 ${escapeHtml(formatUpdatedAt(session.updatedAt))}</span>
    </button>
  `;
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

function normalizeBlockingItems(payload) {
  const details = Array.isArray(payload?.details) ? payload.details : [];
  return details.map((item) => ({
    path: item?.path || "unknown",
    status: "blocked",
    reason: item?.message || payload?.message || "document is not confirmable yet",
    priority: "high",
    source: payload?.code || "confirmation",
    blocking_by: [],
    quality: "conflicting",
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

function groupPendingItems(items) {
  return items.reduce(
    (groups, item) => {
      const key = normalizePendingQuality(item?.quality);
      if (groups[key]) {
        groups[key].push(item);
      } else {
        groups.other.push(item);
      }
      return groups;
    },
    { conflicting: [], ambiguous: [], underspecified: [], clear: [], other: [] }
  );
}

function normalizePendingQuality(quality) {
  const value = String(quality || "clear").toLowerCase();
  if (value === "conflicting") return "conflicting";
  if (value === "ambiguous") return "ambiguous";
  if (value === "underspecified") return "underspecified";
  if (value === "clear" || value === "") return "clear";
  return "other";
}

function renderPendingGroup(key, title, items) {
  if (!items.length) return "";
  const icon = pendingGroupIcon(key);
  return `
    <section class="pending-group ${escapeHtml(key)}">
      <div class="pending-group-head">
        <span class="pending-group-title">${escapeHtml(icon)} ${escapeHtml(title)}</span>
        <span class="pending-group-count">${items.length}</span>
      </div>
      <div class="pending-group-list">
        ${items
          .map(
            (item) => `
              <div class="pending-group-item">
                <span class="pending-group-path">${escapeHtml(item.path || "unknown")}</span>
                <span class="pending-group-reason">${escapeHtml(item.reason || item.message || "Pending item")}</span>
              </div>
            `
          )
          .join("")}
      </div>
    </section>
  `;
}

function pendingQualityLabel(quality) {
  if (quality === "conflicting") return "冲突";
  if (quality === "ambiguous") return "歧义";
  if (quality === "underspecified") return "未明确";
  if (quality === "clear") return "缺口";
  return "其他";
}

function pendingGroupIcon(key) {
  if (key === "conflicting") return "!";
  if (key === "ambiguous") return "?";
  if (key === "underspecified") return "~";
  if (key === "clear") return "-";
  return "*";
}

function renderDocumentTree(document, selectedPath = null) {
  const flat = flattenDocument(document);
  const groups = groupDocumentNodes(flat);
  return Object.entries(groups)
    .filter(([, nodes]) => nodes.length)
    .map(([section, nodes]) => {
      const rows = nodes
        .map((node) => {
          const statusClass = node.locked ? "locked" : node.editable ? "editable" : "neutral";
          const matched = node.matched ? "matched" : "";
          const selected = selectedPath && node.path === selectedPath ? "selected" : "";
          const value = node.value === null || node.value === undefined || node.value === ""
            ? '<span class="doc-empty">未填写</span>'
            : escapeHtml(formatNodeValue(node.value));
          return `
            <div class="doc-row ${statusClass} ${matched} ${selected}" data-doc-path="${escapeHtml(node.path)}">
              <div class="doc-path">${escapeHtml(node.path)}</div>
              <div class="doc-value">${value}</div>
            </div>
          `;
        })
        .join("");
      return `
        <section class="doc-section">
          <div class="doc-section-title">${escapeHtml(section)}</div>
          <div class="doc-section-body">${rows}</div>
        </section>
      `;
    })
    .join("");
}

function flattenDocument(document, prefix = "") {
  const nodes = [];
  if (!document || typeof document !== "object") return nodes;
  const entries = Array.isArray(document) ? document.entries() : Object.entries(document);
  for (const [key, value] of entries) {
    const path = prefix ? `${prefix}.${key}` : String(key);
    if (value && typeof value === "object" && !Array.isArray(value)) {
      nodes.push(...flattenDocument(value, path));
    } else if (Array.isArray(value)) {
      nodes.push({
        path,
        value: value.length ? value.map((item) => formatCompactValue(item)).join(", ") : [],
        locked: isDocumentLocked(path),
        editable: isDocumentEditable(path),
        matched: isPendingPathMatched(path),
      });
    } else {
      nodes.push({
        path,
        value,
        locked: isDocumentLocked(path),
        editable: isDocumentEditable(path),
        matched: isPendingPathMatched(path),
      });
    }
  }
  return nodes;
}

function groupDocumentNodes(nodes) {
  const grouped = {
    "基础信息": [],
    "业务事实": [],
    "规则与例外": [],
    "证据与测试": [],
    "质量结果": [],
    "其他": [],
  };
  for (const node of nodes) {
    const bucket = resolveDocumentBucket(node.path);
    grouped[bucket].push(node);
  }
  return grouped;
}

function resolveDocumentBucket(path) {
  if (!path) return "其他";
  if (path.startsWith("metadata")) return "基础信息";
  if (
    path.startsWith("activity") ||
    path.startsWith("checkin") ||
    path.startsWith("time") ||
    path.startsWith("eligibility") ||
    path.startsWith("participation")
  ) {
    return "业务事实";
  }
  if (path.startsWith("exception_rules") || path.startsWith("data_requirements")) return "规则与例外";
  if (path.startsWith("source_facts") || path.startsWith("derived_logic") || path.startsWith("test_cases") || path.startsWith("atomic_action_plans")) {
    return "证据与测试";
  }
  if (path.startsWith("coverage") || path.startsWith("audit")) return "质量结果";
  return "其他";
}

function isDocumentLocked(path = "") {
  const stage = String(window.__REQ_STAGE__ || "");
  if (!stage) return false;
  if (stage === "confirm_test" || stage === "archived") return true;
  if (stage === "confirm_requirement") {
    return path.startsWith("test_cases") || path.startsWith("atomic_action_plans") || path.startsWith("coverage") || path.startsWith("audit");
  }
  return false;
}

function isDocumentEditable(path = "") {
  const stage = String(window.__REQ_STAGE__ || "");
  if (!stage || stage === "need_more_info" || stage === "draft_requirement") return true;
  if (stage === "draft_test") {
    return !path.startsWith("coverage") && !path.startsWith("audit");
  }
  return false;
}

function isPendingPathMatched(path) {
  const pendingPaths = Array.isArray(window.__REQ_PENDING_PATHS__) ? window.__REQ_PENDING_PATHS__ : [];
  return pendingPaths.some((item) => path === item || path.startsWith(`${item}.`) || item.startsWith(`${path}.`));
}

function formatNodeValue(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return formatCompactValue(value);
}

function formatCompactValue(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}


