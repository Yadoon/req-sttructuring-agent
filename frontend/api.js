export async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (response.status === 404) {
    const error = new Error(payload.detail || payload.message || `HTTP ${response.status}`);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  if (!response.ok) {
    const error = new Error(payload.message || payload.detail || `HTTP ${response.status}`);
    error.status = response.status;
    error.payload = payload;
    throw error;
  }
  if (payload && typeof payload === "object" && "code" in payload && "message" in payload && "data" in payload) {
    if (payload.code !== 0) {
      const error = new Error(payload.message || `API code ${payload.code}`);
      error.status = response.status;
      error.payload = payload;
      throw error;
    }
    return payload.data;
  }
  return payload;
}
