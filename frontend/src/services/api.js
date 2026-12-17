const API_BASE_URL = (
  import.meta.env.VITE_API_URL ||
  (import.meta.env.PROD ? "/api" : "http://localhost:8000/api")
).replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }
}

function extractErrorMessage(payload, status) {
  if (!payload) {
    return `Request failed with status ${status}`;
  }
  const { detail } = payload;
  if (typeof detail === "string") {
    return detail;
  }
  if (Array.isArray(detail)) {
    return detail
      .map((item) => item?.msg || JSON.stringify(item))
      .join("; ");
  }
  if (detail && typeof detail === "object") {
    if (detail.message) {
      return detail.line
        ? `${detail.message} (line ${detail.line})`
        : detail.message;
    }
    return JSON.stringify(detail);
  }
  if (typeof payload.message === "string") {
    return payload.message;
  }
  return `Request failed with status ${status}`;
}

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
    ...options,
  });

  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = { detail: text };
    }
  }

  if (!response.ok) {
    throw new ApiError(
      extractErrorMessage(payload, response.status),
      response.status,
      payload?.detail ?? payload
    );
  }

  return payload;
}

export function checkHealth() {
  return request("/health", { method: "GET" });
}

export function createSubmission({ student_ref, language = "python", source_code, stdin_input = "" }) {
  return request("/submissions", {
    method: "POST",
    body: JSON.stringify({ student_ref, language, source_code, stdin_input }),
  });
}

export function getSubmission(submissionId) {
  return request(`/submissions/${submissionId}`, { method: "GET" });
}

export function analyzeSubmission(submissionId) {
  return request(`/submissions/${submissionId}/analyze`, {
    method: "POST",
  });
}

export function startAssessment(assessmentId) {
  return request(`/assessments/${assessmentId}/start`, {
    method: "POST",
  });
}

export function submitAnswer(assessmentId, { event_id, answer }) {
  return request(`/assessments/${assessmentId}/answer`, {
    method: "POST",
    body: JSON.stringify({ event_id, answer }),
  });
}

export function getReport(assessmentId) {
  return request(`/reports/${assessmentId}`, { method: "GET" });
}

export function reviewEvent(eventId, educatorReviewStatus) {
  return request(`/events/${eventId}/review`, {
    method: "PATCH",
    body: JSON.stringify({ educator_review_status: educatorReviewStatus }),
  });
}

export function getBenchmark() {
  return request("/benchmark", { method: "GET" });
}

export function getAuthConfig() {
  return request("/auth/config", { method: "GET" });
}

export function signUp({ full_name, email, password, role = "student" }) {
  return request("/auth/signup", {
    method: "POST",
    body: JSON.stringify({ full_name, email, password, role }),
  });
}

export function signIn({ email, password }) {
  return request("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function googleSignIn({ credential, role = "student" }) {
  return request("/auth/google", {
    method: "POST",
    body: JSON.stringify({ credential, role }),
  });
}

export function getCurrentUser(token) {
  return request("/auth/me", {
    method: "GET",
    headers: {
      Authorization: `Bearer ${token}`,
    },
  });
}

export function simulateCode(sourceCode, language = "python", stdinInput = "") {
  return request("/simulate", {
    method: "POST",
    body: JSON.stringify({ source_code: sourceCode, language, stdin_input: stdinInput }),
  });
}

export function diagnoseCode(sourceCode, language = "python") {
  return request("/diagnostics", {
    method: "POST",
    body: JSON.stringify({ source_code: sourceCode, language }),
  });
}

export function optimizeCode(sourceCode, language = "python", stdinInput = "") {
  return request("/optimize", {
    method: "POST",
    body: JSON.stringify({ source_code: sourceCode, language, stdin_input: stdinInput }),
  });
}
