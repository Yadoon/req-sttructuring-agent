import { DRAFT_KEY, STORAGE_KEY, UI_KEY, state } from "./state.js";

export function loadSessions() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    const sessions = raw ? JSON.parse(raw) : [];
    state.sessions = Array.isArray(sessions) ? sessions : [];
  } catch {
    state.sessions = [];
  }
}

export function saveSessions() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state.sessions.slice(0, 12)));
}

export function loadDrafts() {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function saveDrafts(drafts) {
  localStorage.setItem(DRAFT_KEY, JSON.stringify(drafts));
}

export function writeDraft(sessionId, patch) {
  if (!sessionId) return;
  const drafts = loadDrafts();
  drafts[sessionId] = { ...(drafts[sessionId] || {}), ...patch };
  saveDrafts(drafts);
}

export function applyDraft(sessionId, refs) {
  const drafts = loadDrafts();
  const draft = drafts[sessionId];
  if (!draft) return;
  if (typeof draft.messageText === "string") refs.messageText.value = draft.messageText;
  if (typeof draft.initialText === "string" && !refs.messageText.value) refs.messageText.value = draft.initialText;
  if (typeof draft.followupText === "string" && !refs.messageText.value) refs.messageText.value = draft.followupText;
}

export function clearDraft(sessionId) {
  const drafts = loadDrafts();
  delete drafts[sessionId];
  saveDrafts(drafts);
}

export function loadUiState() {
  try {
    const raw = localStorage.getItem(UI_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

export function saveUiState(patch) {
  const next = { ...loadUiState(), ...patch };
  localStorage.setItem(UI_KEY, JSON.stringify(next));
}
