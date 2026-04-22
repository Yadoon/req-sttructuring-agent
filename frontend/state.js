export const STORAGE_KEY = "req_structuring_agent_sessions";
export const DRAFT_KEY = "req_structuring_agent_drafts";
export const UI_KEY = "req_structuring_agent_ui";

export const state = {
  sessionId: null,
  apiBase: "http://172.20.64.1:8000",
  maxRounds: 20,
  lastPayload: null,
  lastSuggestionId: null,
  lastActionError: null,
  currentDocument: null,
  selectedPath: null,
  loading: false,
  sessions: [],
  showArchived: false,
  showClosed: false,
  archivedPanelCollapsed: false,
  closedPanelCollapsed: false,
  suggestionOnly: false,
  resultExpanded: false,
  resultModalOpen: false,
  testArtifactsModalOpen: false,
  testArtifacts: null,
  selectedTestCaseIds: [],
  testArtifactsLoading: false,
};
