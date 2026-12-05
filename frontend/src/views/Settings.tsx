import { useCallback, useEffect, useState } from "react";
import { api, errText } from "../api";
import { connLabel, useApp } from "../app/AppContext";
import { DEFAULT_GATEWAY, isExtension, saveGateway } from "../lib/platform";
import { ICloud, ICoin, IKey, ISettings, IShield, IStop, ITrash, IVault } from "../ui/icons";
import { Panel, fmtInt, fmtUsd } from "../ui/viz";

function KeyPanel() {
  const { conn, remember, applyKey, clearKey } = useApp();
  const [key, setKey] = useState("");
  const [rem, setRem] = useState(remember);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true); setMsg(null);
    const ok = await applyKey(key, rem);
    setMsg(ok ? { ok: true, text: rem ? "Connected. Key remembered on this device." : "Connected. Key kept for this session only." } : { ok: false, text: "The gateway rejected this key." });
    if (ok) setKey("");
    setBusy(false);
  }
  const hasKey = conn === "connected" || conn === "invalid_key";
  return (
    <Panel title="API key" icon={<IKey />} right={<span className={`pill ${conn === "connected" ? "good" : "warn"}`}>{conn === "connected" ? "key active" : "no valid key"}</span>}>
      <div className="stack">
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <input className="field mono" type="password" autoComplete="off" spellCheck={false} aria-label="App API key"
            placeholder={hasKey ? "•••••••••••• (enter a new key to replace)" : "Paste your TokenEquity app key"} value={key}
            onChange={(e) => setKey(e.target.value)} onKeyDown={(e) => e.key === "Enter" && key && save()} />
          <button className="btn btn-primary" disabled={!key.trim() || busy} onClick={save}>{busy ? <span className="spin" /> : "Connect"}</button>
        </div>
        <label className="check"><input type="checkbox" checked={rem} onChange={(e) => setRem(e.target.checked)} />
          Remember on this device {isExtension ? "(chrome.storage.local, visible only to this extension)" : "(this browser's local storage)"}</label>
        {msg && <div className={`notice ${msg.ok ? "info" : "error"}`}>{msg.text}</div>}
        <div className="between">
          <span className="tiny">This is the TokenEquity app key, not a Google credential. Gemini is called only from the server. The key is never shown again after saving.</span>
          <button className="btn btn-sm btn-danger" onClick={() => { clearKey(); setMsg(null); }}>Forget key</button>
        </div>
      </div>
    </Panel>
  );
}

function GatewayPanel() {
  const { conn, health, gateway, reconnect } = useApp();
  const [url, setUrl] = useState(gateway || DEFAULT_GATEWAY);
  const [msg, setMsg] = useState<string | null>(null);
  const label = connLabel(conn, health?.provider.live_enabled);
  async function save() {
    setMsg(null);
    try { if (await saveGateway(url)) { setMsg("Saved. Reloading…"); location.reload(); } else setMsg("Permission for that host was not granted."); }
    catch (e) { setMsg(errText(e)); }
  }
  return (
    <Panel title="Gateway" icon={<ICloud />} right={<span className="pill"><span className={`dot ${label.dot}`} />{label.text}</span>}>
      {isExtension ? (
        <div className="stack">
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input className="field mono" value={url} onChange={(e) => setUrl(e.target.value)} aria-label="Gateway URL" />
            <button className="btn" onClick={save}>Save</button>
          </div>
          <div className="tiny">Other hosts ask for permission when saved. HTTPS required except localhost.</div>
          {msg && <div className="notice info">{msg}</div>}
        </div>
      ) : <div className="tiny">Web app uses this page's own origin: <span className="mono">{location.origin}</span></div>}
      <hr className="divider" />
      {health ? (
        <dl className="kv">
          <dt>Storage</dt><dd className={health.storage.ok ? "good" : "bad"}>{health.storage.backend}{health.storage.ok ? "" : " · error"}</dd>
          <dt>Generation model</dt><dd>{health.provider.model ?? "—"}</dd>
          <dt>Embedding model</dt><dd>{health.provider.embed_model ?? "—"}</dd>
          <dt>Live inference</dt><dd className={health.provider.live_enabled ? "good" : "warn"}>{health.provider.live_enabled ? "enabled" : health.provider.live_reason ?? "off"}</dd>
          <dt>Price table</dt><dd>{health.pricing.loaded ? `verified ${health.pricing.retrieved_at?.slice(0, 10) ?? ""}` : "not loaded: cost unknown"}</dd>
          <dt>Auth</dt><dd>{health.auth}</dd>
        </dl>
      ) : <div className="tiny">Health unavailable.</div>}
      <button className="btn btn-sm" style={{ marginTop: 10 }} onClick={reconnect}>Test connection</button>
    </Panel>
  );
}

function BudgetPanel() {
  const { conn } = useApp();
  const [b, setB] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirmKill, setConfirmKill] = useState(false);
  const load = useCallback(async () => {
    if (conn !== "connected") return;
    try { setB(await api.budget()); setErr(null); } catch (e) { setErr(errText(e)); }
  }, [conn]);
  // oxlint-disable-next-line react/set-state-in-effect -- async data load on connection change (standard fetch pattern)
  useEffect(() => { load(); }, [load]);
  async function kill() { try { await api.kill(); setConfirmKill(false); await load(); } catch (e) { setErr(errText(e)); } }
  const pct = (n: number, d: number) => (d ? Math.min(100, (n / d) * 100) : 0);
  return (
    <Panel title="Budget guard" icon={<ICoin />} right={b && <span className={`pill ${!b.enabled ? "bad" : "good"}`}>{!b.enabled ? "kill switch ON" : "accepting calls"}</span>}>
      {err ? <div className="notice">{err}</div> : !b ? <div className="tiny">{conn === "connected" ? "Loading…" : "Connect to view budget."}</div> : (
        <div className="stack">
          {[["Committed spend (settled + reserved + unreconciled)", (b.settled_usd ?? 0) + (b.reserved_usd ?? 0) + (b.unreconciled_usd ?? 0), b.cap_usd, (v: number) => fmtUsd(v, 4)],
            ["Generation calls", b.generation_calls ?? 0, b.max_generation_calls, fmtInt],
            ["Embedding calls", b.embedding_calls ?? 0, b.max_embed_calls, fmtInt]].map(([l, v, cap, f]: any) => (
            <div key={l}>
              <div className="between label"><span>{l}</span><span className="num">{f(v)} / {f(cap)}</span></div>
              <div className="bar" style={{ marginTop: 6 }}><span className="opt" style={{ width: `${pct(v, cap)}%`, background: pct(v, cap) > 85 ? "var(--warning)" : undefined }} /></div>
            </div>))}
          <div className="tiny">{b.note}</div>
          {b.enabled && (confirmKill
            ? <div className="row"><span className="tiny warn">Stop all paid calls until an operator resumes?</span><button className="btn btn-sm btn-danger" onClick={kill}><IStop size={14} />Confirm stop</button><button className="btn btn-sm" onClick={() => setConfirmKill(false)}>Cancel</button></div>
            : <button className="btn btn-sm btn-danger" style={{ justifySelf: "start" }} onClick={() => setConfirmKill(true)}><IStop size={14} />Emergency stop</button>)}
        </div>)}
    </Panel>
  );
}

function AppearancePanel() {
  const { prefs, setPrefs } = useApp();
  return (
    <Panel title="Appearance & optimization" icon={<ISettings />}>
      <div className="stack">
        <div className="between"><span className="label">Default mode</span>
          <div className="seg" role="group" aria-label="Default optimization mode">
            {(["efficient", "balanced", "strict", "full"] as const).map((m) => <button key={m} aria-pressed={prefs.mode === m} onClick={() => setPrefs({ ...prefs, mode: m })}>{m[0].toUpperCase() + m.slice(1)}</button>)}
          </div></div>
        <label className="check"><input type="checkbox" checked={prefs.reduceTransparency} onChange={(e) => setPrefs({ ...prefs, reduceTransparency: e.target.checked })} />Reduce transparency (opaque panels)</label>
        <label className="check"><input type="checkbox" checked={prefs.reduceMotion} onChange={(e) => setPrefs({ ...prefs, reduceMotion: e.target.checked })} />Reduce motion (also follows the system setting)</label>
      </div>
    </Panel>
  );
}

function QualityPanel() {
  return (
    <Panel title="Quality protection" icon={<IShield />}>
      <ul className="stack" style={{ gap: 6, margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--text-2)" }}>
        <li>Pinned facts (budgets, deadlines, constraints, negations) are always sent with optimized requests.</li>
        <li>Before generation, a check confirms critical facts are in context; if not, context expands to strict without an extra call.</li>
        <li>After generation, deterministic checks can trigger one fallback with a larger context. Fallback tokens count against savings.</li>
        <li>Original turns are never summarized or rewritten; they stay in the vault verbatim.</li>
      </ul>
    </Panel>
  );
}

function PrivacyPanel() {
  const { sessions, sid, setSid, refreshSessions, conn } = useApp();
  const [confirm, setConfirm] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const cur = sessions.find((s) => s.session_id === sid);
  async function del() {
    try { await api.deleteSession(sid); setSid(""); setConfirm(false); setMsg("Session, turns, facts, embeddings and request records deleted."); await refreshSessions(); }
    catch (e) { setMsg(errText(e)); }
  }
  return (
    <Panel title="Privacy & memory" icon={<IVault />}>
      <div className="stack">
        <div className="row" style={{ flexWrap: "nowrap" }}>
          <select className="select" value={sid} onChange={(e) => { setSid(e.target.value); setConfirm(false); }} aria-label="Session" disabled={conn !== "connected"}>
            {!sessions.length && <option value="">No sessions</option>}
            {sessions.map((s) => <option key={s.session_id} value={s.session_id}>{s.title || "Untitled"} · {s.created_at.slice(0, 16).replace("T", " ")}</option>)}
          </select>
        </div>
        {cur && (confirm
          ? <div className="row"><span className="tiny warn">Permanently delete “{cur.title || "Untitled"}”?</span><button className="btn btn-sm btn-danger" onClick={del}><ITrash size={14} />Delete</button><button className="btn btn-sm" onClick={() => setConfirm(false)}>Cancel</button></div>
          : <button className="btn btn-sm btn-danger" style={{ justifySelf: "start" }} onClick={() => setConfirm(true)}><ITrash size={14} />Delete this session</button>)}
        {msg && <div className="notice info">{msg}</div>}
        <ul className="stack" style={{ gap: 4, margin: 0, paddingLeft: 18, fontSize: 12, color: "var(--text-2)" }}>
          <li>Sessions are isolated per API key; one key cannot read another's memory.</li>
          <li>The extension reads no web pages and requests no tab, history or clipboard access.</li>
          <li>Opening the popup or side panel never runs paid inference.</li>
        </ul>
      </div>
    </Panel>
  );
}

function IntegrationPanel() {
  const origin = isExtension ? DEFAULT_GATEWAY : location.origin;
  return (
    <Panel title="Use from your own code">
      <pre className="mono glass-2 panel-sm" style={{ margin: 0, fontSize: 11.5, overflowX: "auto", whiteSpace: "pre" }}>{`curl -X POST ${origin}/api/sessions \\
  -H "X-API-Key: $TE_KEY" -H "Content-Type: application/json" -d '{}'

curl -X POST ${origin}/api/chat \\
  -H "X-API-Key: $TE_KEY" -H "Content-Type: application/json" \\
  -d '{"session_id":"<id>","message":"…","mode":"balanced","request_id":"<uuid>"}'`}</pre>
    </Panel>
  );
}

export default function Settings() {
  return (
    <div className="grid-2">
      <KeyPanel />
      <GatewayPanel />
      <BudgetPanel />
      <AppearancePanel />
      <QualityPanel />
      <PrivacyPanel />
      <IntegrationPanel />
    </div>
  );
}
