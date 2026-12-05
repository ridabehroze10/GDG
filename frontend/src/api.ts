// Typed API client. The demo gateway key is held in memory only (never localStorage) and never contains
// Google credentials; Gemini is called server-side with the Cloud Run service account.
let apiKey = "";
export function setApiKey(k: string) { apiKey = k.trim(); }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public body?: unknown) { super(message); }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (apiKey) headers["X-API-Key"] = apiKey; // Authorization is left to Cloud Run IAM / proxy
  const r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
  if (!r.ok) {
    const err = data?.error ?? {};
    const detail = Array.isArray(data?.detail) ? data.detail.map((d: any) => d.msg).join("; ") : undefined;
    throw new ApiError(r.status, err.code ?? `http_${r.status}`, err.message ?? detail ?? r.statusText, data);
  }
  return data as T;
}

export const uuid = () => crypto.randomUUID();

export const api = {
  health: () => req<import("./types").Health>("GET", "/health"),
  config: () => req<any>("GET", "/api/config"),
  budget: () => req<any>("GET", "/api/budget"),
  kill: () => req<any>("POST", "/api/admin/kill"),
  sessions: () => req<{ sessions: import("./types").SessionDoc[] }>("GET", "/api/sessions"),
  createSession: (title?: string) => req<import("./types").SessionDoc>("POST", "/api/sessions", { title }),
  deleteSession: (sid: string) => req<any>("DELETE", `/api/sessions/${sid}`),
  append: (sid: string, turns: { role: string; content: string }[]) =>
    req<any>("POST", `/api/sessions/${sid}/append`, { session_id: sid, turns, request_id: uuid() }),
  chat: (b: { session_id: string; message: string; mode: string; request_id: string; inject_fault?: string | null }) =>
    req<import("./types").ChatResponse>("POST", "/api/chat", b),
  compare: (b: { session_id: string; message: string; mode: string; request_id: string; inject_fault?: string | null }) =>
    req<import("./types").CompareResponse>("POST", "/api/compare", b),
  memory: (sid: string) => req<{ total: number; turns: import("./types").Turn[] }>("GET", `/api/memory/${sid}?limit=200`),
  search: (sid: string, query: string) => req<any>("POST", "/api/memory/search", { session_id: sid, query, limit: 8 }),
  facts: (sid: string) => req<{ active: import("./types").Fact[]; superseded: import("./types").Fact[] }>("GET", `/api/facts/${sid}`),
  stats: (sid: string) => req<any>("GET", `/api/stats/${sid}`),
  fixtures: () => req<import("./types").Fixtures>("GET", "/api/fixtures"),
  benchmark: (case_ids: string[]) => req<any>("POST", "/api/benchmark", { case_ids, request_id: uuid() }),
};
