import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError, setApiKey } from "./api";
import type { Fixtures, Health, Mode, SessionDoc, Turn } from "./types";
import ChatPlayground from "./components/ChatPlayground";
import MemoryVault from "./components/MemoryVault";
import QualityLab from "./components/QualityLab";
import Integration from "./components/Integration";
import UsageReceipts from "./components/UsageReceipts";

type Tab = "playground" | "memory" | "quality" | "usage" | "integration";

export default function App() {
  const [tab, setTab] = useState<Tab>("playground");
  const [health, setHealth] = useState<Health | null>(null);
  const [healthErr, setHealthErr] = useState<string | null>(null);
  const [keyInput, setKeyInput] = useState("");
  const [sessions, setSessions] = useState<SessionDoc[]>([]);
  const [sid, setSid] = useState<string>("");
  const [mode, setMode] = useState<Mode>("balanced");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [fixtures, setFixtures] = useState<Fixtures | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refreshHealth = useCallback(() => {
    api.health().then((h) => { setHealth(h); setHealthErr(null); }).catch((e) => setHealthErr(String(e.message ?? e)));
  }, []);

  const refreshSessions = useCallback(async () => {
    try {
      const s = await api.sessions();
      setSessions(s.sessions);
      setErr(null);
      if (s.sessions.length) setSid((cur) => cur || s.sessions[0].session_id);
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    }
  }, []);

  const refreshTurns = useCallback(async () => {
    if (!sid) { setTurns([]); return; }
    try { setTurns((await api.memory(sid)).turns); } catch (e) { setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)); }
  }, [sid]);

  useEffect(() => { refreshHealth(); }, [refreshHealth]);
  // oxlint-disable-next-line react/set-state-in-effect -- async data load on mount/selection change (standard fetch pattern)
  useEffect(() => { refreshSessions(); }, [refreshSessions]);
  // oxlint-disable-next-line react/set-state-in-effect -- async data load on mount/selection change (standard fetch pattern)
  useEffect(() => { refreshTurns(); }, [refreshTurns]);
  const sessionCount = sessions.length;
  useEffect(() => { if (sessionCount >= 0) api.fixtures().then(setFixtures).catch(() => undefined); }, [sessionCount]);

  const turnsById = useMemo(() => Object.fromEntries(turns.map((t) => [t.id, t])), [turns]);

  async function newSession(withDemo: boolean) {
    setBusy(true); setErr(null);
    try {
      const s = await api.createSession(withDemo ? "demo: frozen 24-turn project chat" : undefined);
      if (withDemo) {
        const fx = fixtures ?? (await api.fixtures());
        await api.append(s.session_id, fx.demo.history);
      }
      setSid(s.session_id);
      await refreshSessions();
    } catch (e) {
      setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e));
    } finally { setBusy(false); }
  }

  const live = health?.provider.live_enabled;
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">TokenEquity<small>compress tokens, not intelligence</small></span>
        <select aria-label="Session" value={sid} onChange={(e) => setSid(e.target.value)}>
          <option value="">— select session —</option>
          {sessions.map((s) => (
            <option key={s.session_id} value={s.session_id}>
              {(s.title ?? "session")} · {s.session_id.slice(0, 8)} · {s.next_seq} turns
            </option>
          ))}
        </select>
        <button disabled={busy} onClick={() => newSession(false)}>New session</button>
        <button disabled={busy} onClick={() => newSession(true)} title="Creates a session pre-loaded with the frozen synthetic demo history (no model calls)">
          New session + demo history
        </button>
        <label className="row small">Mode
          <select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
            <option value="efficient">efficient</option><option value="balanced">balanced</option>
            <option value="strict">strict</option><option value="full">full</option>
          </select>
        </label>
        <span className="small mono" title="Generation / embedding model">
          {health?.provider.model ?? "model: not configured"} · {health?.provider.embed_model ?? "embed: none"}
        </span>
        <span className={`badge ${live ? "ok" : "warn"}`} title={health?.provider.live_reason ?? ""}>
          {healthErr ? "backend unreachable" : live ? "live" : "live disabled"}
        </span>
        <span className={`badge ${health?.storage.ok ? "ok" : "err"}`} title={health?.storage.error ?? ""}>
          {health ? `${health.storage.backend}${health.storage.ok ? "" : " error"}` : "storage ?"}
        </span>
        {health?.auth === "bearer" && (
          <span className="row">
            <input type="password" placeholder="demo gateway key" value={keyInput} onChange={(e) => setKeyInput(e.target.value)} />
            <button onClick={() => { setApiKey(keyInput); refreshSessions(); }}>Use key</button>
          </span>
        )}
      </header>
      <nav className="tabs">
        {(["playground", "memory", "quality", "usage", "integration"] as Tab[]).map((t) => (
          <button key={t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>
            {{ playground: "Playground", memory: "Memory Vault", quality: "Quality Lab", usage: "Usage & Budget", integration: "Integration" }[t]}
          </button>
        ))}
      </nav>
      <main>
        {healthErr && <div className="alert error">Backend unreachable: {healthErr}</div>}
        {health && !live && <div className="alert">Live inference is disabled: {health.provider.live_reason}. No answers will be generated (no fake output is shown).</div>}
        {err && <div className="alert error">{err}</div>}
        {tab === "playground" && <ChatPlayground sid={sid} mode={mode} turnsById={turnsById} fixtures={fixtures} onChanged={refreshTurns} />}
        {tab === "memory" && <MemoryVault sid={sid} turns={turns} onDeleted={() => { setSid(""); refreshSessions(); }} />}
        {tab === "quality" && <QualityLab fixtures={fixtures} />}
        {tab === "usage" && <UsageReceipts sid={sid} />}
        {tab === "integration" && <Integration health={health} />}
      </main>
    </div>
  );
}
