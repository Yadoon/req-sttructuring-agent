import { escapeHtml } from "../renderers.js";

export function renderSuggestionComparePanel(suggestion, onlyChanges = false) {
  if (!suggestion) return "";
  const currentDocument = suggestion.current_document || null;
  const suggestedDocument = suggestion.suggested_document || null;
  const diffSummary = Array.isArray(suggestion.diff_summary) ? suggestion.diff_summary : [];
  const remainingGaps = Array.isArray(suggestion.remaining_gaps) ? suggestion.remaining_gaps : [];
  return `
    <section class="summary-section result-panel suggestion-panel">
      <div class="summary-subhead">suggested_final</div>
      <div class="summary-note">这是一个可选的整份建议，不会自动覆盖当前文档。</div>
      <div class="suggestion-grid">
        <div class="suggestion-block">
          <div class="suggestion-title">current_document</div>
          ${renderSuggestionDocument(currentDocument, diffSummary, "current", onlyChanges)}
        </div>
        <div class="suggestion-block">
          <div class="suggestion-title">suggested_document</div>
          ${renderSuggestionDocument(suggestedDocument, diffSummary, "suggested", onlyChanges)}
        </div>
        <div class="suggestion-block suggestion-wide">
          <div class="suggestion-title">diff_summary</div>
          ${renderDiffSummary(diffSummary)}
        </div>
        <div class="suggestion-block suggestion-wide">
          <div class="suggestion-title">remaining_gaps</div>
          ${renderRemainingGaps(remainingGaps)}
        </div>
      </div>
      <div class="summary-actions">
        <button class="ghost" type="button" data-suggestion-action="toggle-suggestion-only">${onlyChanges ? "显示全部字段" : "只看补全项"}</button>
        <button class="ghost" type="button" data-suggestion-action="reject-suggestion">拒绝补全</button>
        <button type="button" data-session-action="apply-suggestion">接受补全</button>
      </div>
    </section>
  `;
}

function renderSuggestionDocument(document, diffSummary, mode, onlyChanges) {
  if (!document) {
    return `<div class="summary-note">暂无内容。</div>`;
  }
  const highlightedPaths = new Set(
    diffSummary
      .filter((item) => {
        if (mode === "current") return item.change_type === "removed" || item.change_type === "updated";
        return item.change_type === "added" || item.change_type === "updated";
      })
      .map((item) => item.path)
      .filter(Boolean)
  );
  const rows = flattenDocument(document)
    .filter((node) => {
      if (!onlyChanges) return true;
      return highlightedPaths.has(node.path);
    })
    .map((node) => {
      const value =
        node.value === null || node.value === undefined || node.value === ""
          ? '<span class="doc-empty">未填写</span>'
          : escapeHtml(formatNodeValue(node.value));
      const highlightClass = highlightedPaths.has(node.path) ? "highlight" : "";
      return `
        <div class="suggestion-row ${highlightClass}">
          <div class="suggestion-path">${escapeHtml(node.path)}</div>
          <div class="suggestion-value">${value}</div>
        </div>
      `;
    })
    .join("");
  return `<div class="suggestion-tree">${rows}</div>`;
}

function renderDiffSummary(diffSummary) {
  if (!diffSummary.length) {
    return `<div class="summary-note">暂无差异。</div>`;
  }
  return `
    <div class="suggestion-diff-list">
      ${diffSummary
        .map(
          (item) => `
            <div class="suggestion-diff-item ${escapeHtml(item.change_type || "updated")}">
              <div class="suggestion-diff-head">
                <span class="suggestion-diff-path">${escapeHtml(item.path || "unknown")}</span>
                <span class="summary-pill">${escapeHtml(diffLabel(item.change_type || "updated"))}</span>
              </div>
              <div class="suggestion-diff-body">
                <div><span class="summary-muted">当前</span> ${escapeHtml(formatDiffValue(item.current))}</div>
                <div><span class="summary-muted">建议</span> ${escapeHtml(formatDiffValue(item.suggested))}</div>
              </div>
            </div>
          `
        )
        .join("")}
    </div>
  `;
}

function renderRemainingGaps(remainingGaps) {
  if (!remainingGaps.length) {
    return `<div class="summary-note">暂无剩余缺口。</div>`;
  }
  return `
    <div class="suggestion-gap-list">
      ${remainingGaps
        .map(
          (item) => `
            <div class="suggestion-gap-item">
              <div class="suggestion-diff-head">
                <span class="suggestion-diff-path">${escapeHtml(item.path || "unknown")}</span>
                <span class="summary-pill">${escapeHtml((item.severity || "medium").toUpperCase())}</span>
              </div>
              <div class="suggestion-gap-body">${escapeHtml(item.reason || "missing")}</div>
            </div>
          `
        )
        .join("")}
    </div>
  `;
}

function flattenDocument(document, prefix = "") {
  const rows = [];
  if (document === null || document === undefined) return rows;
  if (Array.isArray(document)) {
    document.forEach((item, index) => {
      const path = prefix ? `${prefix}[${index}]` : `[${index}]`;
      rows.push(...flattenDocument(item, path));
    });
    return rows;
  }
  if (typeof document !== "object") {
    rows.push({ path: prefix || "value", value: document });
    return rows;
  }
  Object.entries(document).forEach(([key, value]) => {
    const path = prefix ? `${prefix}.${key}` : key;
    if (value && typeof value === "object") {
      rows.push(...flattenDocument(value, path));
    } else {
      rows.push({ path, value });
    }
  });
  return rows;
}

function formatNodeValue(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function diffLabel(changeType) {
  if (changeType === "added") return "新增";
  if (changeType === "removed") return "移除";
  return "更新";
}

function formatDiffValue(value) {
  if (value === null || value === undefined) return "null";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}
