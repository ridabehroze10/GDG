import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, errText, hasApiKey, setApiKey, setGateway } from "../api";
import type { ChatResponse, Evidence, Health, SessionDoc, Turn } from "../types";
import { ephemeral, forgetKey, loadGateway, loadKey, loadPrefs, savePrefs, saveKey, type Prefs } from "../lib/platform";

export type View = "overview" | "chat" | "vault" | "proof" | "settings";
export type Conn = "connecting" | "connected" | "needs_key" | "invalid_key" | "disconnected";

interface Ctx {
  view: View; setView: (v: View) => void;
  conn: Conn; health: Health | null; gateway: string;
  evidence: Evidence | null;
  sessions: SessionDoc[]; sid: string; setSid: (s: string) => void; refreshSessions: () => Promise<void>;
  turns: Turn[]; turnsById: Record<string, Turn>; refreshTurns: () => Promise<void>;
  lastChat: ChatResponse | null; setLastChat: (c: ChatResponse | null) => void;
  prefs: Prefs; setPrefs: (p: Prefs) => void;
  remember: boolean; applyKey: (key: string, remember: boolean) => Promise<boolean>; clearKey: () => Promise<void>;
  reconnect: () => Promise<void>;
  error: string | null; setError: (e: string | null) => void;
}
const AppCtx = createContext<Ctx | null>(null);
export const useApp = () => { const c = useContext(AppCtx); if (!c) throw new Error("AppContext missing"); return c; };

const LAST_CTX = "te.lastContext";

export function AppProvider({ children, initialView = "overview" }: { children: ReactNode; initialView?: View }) {
  const [view, setView] = useState<View>(initialView);
  const [conn, setConn] = useState<Conn>("connecting");
  const [health, setHealth] = useState<Health | null>(null);
  const [gateway, setGw] = useState("");
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [sessions, setSessions] = useState<SessionDoc[]>([]);
  const [sid, setSid] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [lastChat, setLastChatState] = useState<ChatResponse | null>(null);
  const [prefs, setPrefsState] = useState<Prefs>({ mode: "balanced", reduceTransparency: false, reduceMotion: false });
  const [remember, setRemember] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refreshSessions = useCallback(async () => {
    if (!hasApiKey() && health?.auth === "bearer") { setConn("needs_key"); return; }
    try {
      const s = await api.sessions();
      setSessions(s.sessions);
      setConn("connected");
      if (s.sessions.length) setSid((cur) => (cur && s.sessions.some((x) => x.session_id === cur) ? cur : s.sessions[0].session_id));
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setConn(hasApiKey() ? "invalid_key" : "needs_key");
      else if (e instanceof ApiError && e.status === 0) setConn("disconnected");
      else setError(errText(e));
    }
  }, [health?.auth]);

  const reconnect = useCallback(async () => {
    setConn("connecting");
    try {
      const h = await api.health();
      setHealth(h);
      if (h.auth === "bearer" && !hasApiKey()) { setConn("needs_key"); return; }
      const s = await api.sessions();
      setSessions(s.sessions);
      setConn("connected");
      if (s.sessions.length) setSid((cur) => cur || s.sessions[0].session_id);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setConn(hasApiKey() ? "invalid_key" : "needs_key");
      else setConn("disconnected");
    }
  }, []);

  // boot: gateway, prefs, stored key (opt-in), evidence; never triggers paid inference
  useEffect(() => {
    let alive = true;
    (async () => {
      const gw = await loadGateway(); setGateway(gw); if (alive) setGw(gw);
      const p = await loadPrefs(); if (alive) setPrefsState(p);
      const k = await loadKey(); setApiKey(k.key); if (alive) setRemember(k.remember);
      try { const raw = await ephemeral.get(LAST_CTX); if (raw && alive) setLastChatState(JSON.parse(raw)); } catch { /* ignore */ }
      api.evidence().then((ev) => alive && setEvidence(ev));
      if (alive) await reconnect();
    })();
    return () => { alive = false; };
  }, [reconnect]);

  const refreshTurns = useCallback(async () => {
    if (!sid || conn !== "connected") { setTurns([]); return; }
    try { setTurns((await api.memory(sid)).turns); } catch (e) { setError(errText(e)); }
  }, [sid, conn]);
  // oxlint-disable-next-line react/set-state-in-effect -- async data load on selection change (standard fetch pattern)
  useEffect(() => { refreshTurns(); }, [refreshTurns]);

  const setLastChat = useCallback((c: ChatResponse | null) => {
    setLastChatState(c);
    // Share only context/usage metadata with the popup; never the message or answer text.
    const slim = c && { ...c, answer: null, quality: { ...c.quality, attempts: [] } };
    ephemeral.set(LAST_CTX, JSON.stringify(slim)).catch(() => undefined);
  }, []);

  const setPrefs = useCallback((p: Prefs) => { setPrefsState(p); savePrefs(p).catch(() => undefined); }, []);

  const applyKey = useCallback(async (key: string, rem: boolean) => {
    setApiKey(key);
    await saveKey(key, rem);
    setRemember(rem);
    await reconnect();
    try { await api.sessions(); return true; } catch { return false; }
  }, [reconnect]);

  const clearKey = useCallback(async () => {
    setApiKey(""); await forgetKey(); setRemember(false); setSessions([]); setSid(""); setTurns([]); setConn("needs_key");
  }, []);

  useEffect(() => {
    document.documentElement.classList.toggle("opaque", prefs.reduceTransparency);
    document.documentElement.classList.toggle("reduce-motion", prefs.reduceMotion);
  }, [prefs.reduceTransparency, prefs.reduceMotion]);

  const turnsById = useMemo(() => Object.fromEntries(turns.map((t) => [t.id, t])), [turns]);
  const value: Ctx = {
    view, setView, conn, health, gateway, evidence, sessions, sid, setSid, refreshSessions, turns, turnsById, refreshTurns,
    lastChat, setLastChat, prefs, setPrefs, remember, applyKey, clearKey, reconnect, error, setError,
  };
  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>;
}

export function connLabel(c: Conn, live?: boolean) {
  return {
    connecting: { text: "Connecting…", dot: "warn" },
    connected: { text: live ? "Connected · live" : "Connected · inference off", dot: live ? "on" : "warn" },
    needs_key: { text: "API key required", dot: "warn" },
    invalid_key: { text: "Invalid API key", dot: "off" },
    disconnected: { text: "Gateway unreachable", dot: "off" },
  }[c];
}
