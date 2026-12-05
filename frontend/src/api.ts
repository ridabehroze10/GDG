// Typed API client for the existing TokenEquity gateway contracts (unchanged backend).
// The app key is supplied at runtime by the user (see lib/platform.ts); Gemini is called server-side only.
import type { ChatResponse, CompareResponse, Evidence, Fact, Fixtures, Health, SessionDoc, Turn } from "./types";
import { evidenceUrl } from "./lib/platform";

let apiKey = "";
let base = "";
export function setApiKey(k: string) { apiKey = k.trim(); }
export function hasApiKey() { return apiKey.length > 0; }
export function setGateway(url: string) { base = url; }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public body?: unknown) { super(message); }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (apiKey) headers["X-API-Key"] = apiKey;
  let r: Response;
  try {
    r = await fetch(base + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "disconnected", "Gateway unreachable. Check your connection or the gateway URL in Settings.");
  }
  const text = await r.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = { raw: text }; }
  if (!r.ok) {
    const err = data?.error ?? {};
    throw new ApiError(r.status, err.code ?? `http_${r.status}`, err.message ?? r.statusText, data);
  }
  return data as T;
}

export const errText = (e: unknown) =>
  e instanceof ApiError
    ? e.status === 401 ? "API key missing or invalid. Add your key in Settings."
      : e.status === 403 ? "This action is operator-only for your key."
      : `${e.message}`
    : String(e);

export const uuid = () => crypto.randomUUID();

export const api = {
  health: () => req<Health>("GET", "/health"),
  budget: () => req<any>("GET", "/api/budget"),
  kill: () => req<any>("POST", "/api/admin/kill"),
  sessions: () => req<{ sessions: SessionDoc[] }>("GET", "/api/sessions"),
  createSession: (title?: string) => req<SessionDoc>("POST", "/api/sessions", { title }),
  deleteSession: (sid: string) => req<any>("DELETE", `/api/sessions/${sid}`),
  append: (sid: string, turns: { role: string; content: string }[]) =>
    req<any>("POST", `/api/sessions/${sid}/append`, { session_id: sid, turns, request_id: uuid() }),
  chat: (b: { session_id: string; message: string; mode: string; request_id: string; inject_fault?: string | null }) =>
    req<ChatResponse>("POST", "/api/chat", b),
  compare: (b: { session_id: string; message: string; mode: string; request_id: string; inject_fault?: string | null }) =>
    req<CompareResponse>("POST", "/api/compare", b),
  memory: (sid: string) => req<{ total: number; turns: Turn[] }>("GET", `/api/memory/${sid}?limit=200`),
  search: (sid: string, query: string) => req<any>("POST", "/api/memory/search", { session_id: sid, query, limit: 8 }),
  facts: (sid: string) => req<{ active: Fact[]; superseded: Fact[] }>("GET", `/api/facts/${sid}`),
  stats: (sid: string) => req<any>("GET", `/api/stats/${sid}`),
  fixtures: () => req<Fixtures>("GET", "/api/fixtures"),
  benchmark: (case_ids: string[]) => req<any>("POST", "/api/benchmark", { case_ids, request_id: uuid() }),
  evidence: async (): Promise<Evidence | null> => {
    try { const r = await fetch(evidenceUrl()); return r.ok ? ((await r.json()) as Evidence) : null; } catch { return null; }
  },
};
