const SESSION_ACTIONS = {
  "suggest-final": {
    loadingText: "generating suggestion...",
    successMessage: "suggestion generated",
  },
  "apply-suggestion": {
    loadingText: "applying suggestion...",
    successMessage: "suggestion applied",
  },
  "confirm-requirement": {
    loadingText: "confirming requirement...",
    successMessage: "requirement confirmed",
  },
  "reopen-requirement": {
    loadingText: "reopening requirement...",
    successMessage: "requirement reopened",
  },
  "confirm-test": {
    loadingText: "confirming test...",
    successMessage: "test confirmed",
  },
  "reopen-test": {
    loadingText: "reopening test...",
    successMessage: "test reopened",
  },
  archive: {
    loadingText: "archiving...",
    successMessage: "session archived",
  },
};

const DETAIL_ACTIONS = {
  "next-pending": {
    label: "next pending",
  },
};

export function getSessionActionEntry(actionName) {
  return SESSION_ACTIONS[actionName] || null;
}

export function getDetailActionEntry(actionName) {
  return DETAIL_ACTIONS[actionName] || null;
}

export function isSessionAction(actionName) {
  return Boolean(SESSION_ACTIONS[actionName]);
}
