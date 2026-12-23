// Thin JSON client for the pixel-patrol API. All network access in the UI goes through here.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

/** FastAPI returns either {detail: "msg"} or {detail: [{loc, msg}, ...]} for validation errors. */
export function errorMessage(body, fallback = "Request failed") {
  const d = body && body.detail;
  if (!d) return fallback;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) {
    return d.map((e) => {
      const loc = (e.loc || []).filter((p) => p !== "body" && p !== "params" && typeof p === "string");
      const msg = String(e.msg || "").replace(/^Value error, /, "");
      return loc.length ? `${loc.slice(-2).join(".")}: ${msg}` : msg;
    }).join("\n");
  }
  return fallback;
}

async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try { data = await res.json(); } catch { /* empty body */ }
  if (!res.ok) throw new ApiError(res.status, errorMessage(data, `${res.status} ${res.statusText}`));
  return data;
}

export const api = {
  meta: () => request("GET", "/api/meta"),
  plan: (req) => request("POST", "/api/plan", req),
  submit: (req) => request("POST", "/api/jobs", req),
  jobs: () => request("GET", "/api/jobs"),
  job: (id) => request("GET", `/api/jobs/${encodeURIComponent(id)}`),
  cancel: (id) => request("DELETE", `/api/jobs/${encodeURIComponent(id)}`),
  reports: () => request("GET", "/api/reports"),
  deleteReport: (aoi, run) => request("DELETE", `/api/reports/${encodeURIComponent(aoi)}/${encodeURIComponent(run)}`),
};
