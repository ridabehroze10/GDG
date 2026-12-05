import { useEffect, useRef, useState } from "react";
import { api, ApiError, errText, uuid } from "../api";
import { useApp } from "../app/AppContext";
import type { Arm, ChatResponse, CompareResponse, Fixtures, Receipt } from "../types";
import { IChat, IPlus, ISend } from "../ui/icons";
import { Allocation, Empty, Panel, fmtInt, fmtPct, fmtUsd, signClass } from "../ui/viz";

const MODES = [
  { id: "efficient", label: "Efficient", tip: "Smallest context: 4 recent turns, 3 retrieved." },
  { id: "balanced", label: "Balanced", tip: "Default: 6 recent turns, 5 retrieved." },
  { id: "strict", label: "Strict", tip: "Larger context: 10 recent turns, 8 retrieved." },
  { id: "full", label: "Full", tip: "Send the full history (no optimization)." },
] as const;

export function ReceiptTable({ receipts }: { receipts: Receipt[] }) {
  if (!receipts.length) return <div className="tiny">No metered calls.</div>;
  return (
    <div className="table-wrap"><table className="data">
      <thead><tr><th>purpose</th><th>model</th><th className="n">in</th><th className="n">out</th><th className="n">think</th><th className="n">total</th><th className="n">ms</th><th className="n">cost</th><th>status</th></tr></thead>
      <tbody>{receipts.map((r) => (
        <tr key={r.id}><td>{r.purpose.replace(/_/g, " ")}</td><td className="mono tiny">{r.model}</td>
          <td className="n">{fmtInt(r.input_tokens)}</td><td className="n">{fmtInt(r.output_tokens)}</td><td className="n">{fmtInt(r.thinking_tokens)}</td>
          <td className="n">{fmtInt(r.total_tokens)}</td><td className="n">{fmtInt(r.latency_ms)}</td>
          <td className="n">{r.estimated_cost_usd == null ? "unknown" : fmtUsd(r.estimated_cost_usd, 6)}</td>
          <td><span className={`pill ${r.status === "ok" ? "good" : "warn"}`} title={r.error ?? ""}>{r.status}</span></td></tr>))}
      </tbody></table>
      <div className="tiny" style={{ marginTop: 4 }}>“—” means the provider did not report the value; it is never assumed to be zero.</div>
    </div>
  );
}

function Timeline({ attempts }: { attempts: Record<string, any>[] }) {
  return (
    <ol className="timeline">
      {attempts.map((a, i) => (
        <li key={i} className={a.failed_checks?.length ? "fail" : ""}>
          <b style={{ color: "var(--text)" }}>{a.stage === "pre_check" ? "Context check" : a.purpose === "fallback_generation" ? "Fallback generation" : "Generation"}</b>
          {" "}· {a.mode}{a.fault_injected ? ` · fault injected: ${a.fault_injected}` : ""}
          {a.failed_checks?.length ? <span className="warn"> · failed: {a.failed_checks.join(", ")} → expanded</span> : <span> · passed</span>}
        </li>))}
    </ol>
  );
}

function ResponseMeta({ r }: { r: ChatResponse }) {
  const { setView, turnsById } = useApp();
  const c = r.context;
  const chips = (ids: string[], cls: string) => ids.map((id) => <span key={id} className={`chip ${cls}`} title={turnsById[id]?.content.slice(0, 160)}>#{turnsById[id]?.seq ?? id.slice(0, 6)}</span>);
  return (
    <div className="stack" style={{ gap: 8, marginTop: 10 }}>
      <div className="row">
        <span className="pill blue">mode {r.mode_used}</span>
        {c.bypassed ? <span className="pill">short history · sent in full</span> : <span className="pill">retrieval {c.retrieval_mode}</span>}
        {r.quality.fallback_used && <span className="pill warn">context expanded</span>}
        <span className={`pill ${r.quality.status === "failed" ? "bad" : r.quality.status === "uncertain" ? "warn" : ""}`}>checks {r.quality.status.replace("_", " ")}</span>
        <span className="pill">{fmtInt(r.usage.generation_tokens)} gen tok</span>
        {!!r.usage.overhead_tokens && <span className="pill">+{fmtInt(r.usage.overhead_tokens)} extraction</span>}
        <span className="pill">{r.usage.estimated_cost_usd == null ? "cost unknown" : fmtUsd(r.usage.estimated_cost_usd, 5)}</span>
        <span className="pill">{fmtInt(r.latency_ms)} ms</span>
      </div>
      {!c.bypassed && <Allocation recent={c.recent_ids.length} retrieved={c.retrieved_ids.length} paged={c.paged_out_ids.length} pinned={c.pinned_fact_ids.length} />}
      {c.retrieved_ids.length > 0 && <div className="row tiny">Retrieved older turns: {chips(c.retrieved_ids, "retrieved")}</div>}
      {r.warnings.map((w, i) => <div key={i} className="tiny warn">{w}</div>)}
      <details className="disclosure"><summary>Execution timeline ({r.quality.attempts.length} steps)</summary><Timeline attempts={r.quality.attempts} /></details>
      <details className="disclosure"><summary>Quality checks</summary>
        <ul className="stack" style={{ gap: 4, margin: "6px 0", paddingLeft: 16, fontSize: 12 }}>{r.quality.checks.map((ch) => (
          <li key={ch.name}><span className={ch.passed == null ? "muted" : ch.passed ? "good" : "bad"}>{ch.passed == null ? "–" : ch.passed ? "passed" : "failed"}</span> {ch.name.replace(/_/g, " ")} <span className="muted">{ch.detail}</span></li>))}
        </ul></details>
      <details className="disclosure"><summary>Usage receipts ({r.usage.receipts.length})</summary><ReceiptTable receipts={r.usage.receipts} /></details>
      <button className="btn btn-sm btn-ghost" style={{ justifySelf: "start" }} onClick={() => setView("vault")}>Inspect sources in Memory Vault</button>
    </div>
  );
}

function ArmCard({ title, arm, tone }: { title: string; arm: Arm; tone: "base" | "opt" }) {
  return (
    <div className="glass-2 panel-sm stack" style={{ gap: 8 }}>
      <div className="between"><b>{title}</b><span className="pill">{arm.mode_used}</span></div>
      {arm.error ? <div className="notice error">{arm.error.message}</div> : <div dir="auto" style={{ whiteSpace: "pre-wrap", maxHeight: 220, overflow: "auto", fontSize: 13 }}>{arm.answer}</div>}
      <dl className="kv">
        <dt>Input tokens</dt><dd>{fmtInt(arm.usage.input_tokens)}</dd>
        <dt>Generation tokens</dt><dd className={tone === "opt" ? "pos" : ""}>{fmtInt(arm.usage.generation_tokens)}</dd>
        <dt>Latency</dt><dd>{fmtInt(arm.latency_ms)} ms</dd>
        <dt>Cost</dt><dd>{fmtUsd(arm.usage.estimated_cost_usd, 6)}</dd>
      </dl>
      <details className="disclosure"><summary>Receipts ({arm.receipts.length})</summary><ReceiptTable receipts={arm.receipts} /></details>
    </div>
  );
}

function CompareResult({ cmp }: { cmp: CompareResponse }) {
  const s = cmp.savings;
  return (
    <Panel title={`Baseline comparison on ${cmp.history_turns} stored turns`} right={<span className="pill blue">measured</span>}>
      {s?.available ? (
        <div className="stat-row" style={{ marginBottom: 12 }}>
          <div className="glass-2 stat"><div className={`metric ${signClass(s.net_with_all_session_prep?.net_savings_pct)}`}>{fmtPct(s.net_with_all_session_prep?.net_savings_pct)}</div><div className="tiny">net incl. all session setup</div></div>
          <div className="glass-2 stat"><div className={`metric ${signClass(s.net_excluding_prep?.net_savings_pct)}`}>{fmtPct(s.net_excluding_prep?.net_savings_pct)}</div><div className="tiny">net, this request only</div></div>
          <div className="glass-2 stat"><div className={`metric ${signClass(s.gross_input_reduction?.net_savings_pct)}`}>{fmtPct(s.gross_input_reduction?.net_savings_pct)}</div><div className="tiny">gross prompt reduction</div></div>
        </div>
      ) : <div className="notice" style={{ marginBottom: 12 }}>Savings unavailable: {s?.reason}</div>}
      <div className="grid">
        {cmp.arms.full && <ArmCard title="Full context" arm={cmp.arms.full} tone="base" />}
        {cmp.arms.truncated && <ArmCard title="Naive last-N" arm={cmp.arms.truncated} tone="base" />}
        {cmp.arms.optimized && <ArmCard title="TokenEquity" arm={cmp.arms.optimized} tone="opt" />}
      </div>
      <div className="tiny" style={{ marginTop: 10 }}>{cmp.note}</div>
    </Panel>
  );
}

export default function Chat() {
  const { sid, setSid, turns, refreshTurns, refreshSessions, prefs, setPrefs, health, conn, lastChat, setLastChat, setView } = useApp();
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState<null | "chat" | "compare" | "session">(null);
  const [fault, setFault] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [cmp, setCmp] = useState<CompareResponse | null>(null);
  const [fixtures, setFixtures] = useState<Fixtures | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const live = !!health?.provider.live_enabled;

  useEffect(() => { if (conn === "connected") api.fixtures().then(setFixtures).catch(() => undefined); }, [conn]);
  // oxlint-disable-next-line react/exhaustive-effect-dependencies -- scroll to bottom whenever the thread or latest response changes
  useEffect(() => { endRef.current?.scrollIntoView({ block: "end" }); }, [turns.length, lastChat]);

  async function newSession(withDemo: boolean) {
    setBusy("session"); setErr(null);
    try {
      const s = await api.createSession(withDemo ? "Demo: 24-turn project chat" : "New chat");
      if (withDemo) { const fx = fixtures ?? (await api.fixtures()); await api.append(s.session_id, fx.demo.history); }
      setSid(s.session_id); setLastChat(null); setCmp(null); await refreshSessions();
    } catch (e) { setErr(errText(e)); } finally { setBusy(null); }
  }

  async function run(kind: "chat" | "compare") {
    if (!sid || !msg.trim() || busy) return;
    setBusy(kind); setErr(null);
    const body = { session_id: sid, message: msg.trim(), mode: prefs.mode, request_id: uuid(), inject_fault: fault ? "retrieval_miss" : null };
    try {
      if (kind === "chat") { const r = await api.chat(body); setLastChat(r); setCmp(null); setMsg(""); await refreshTurns(); }
      else { setCmp(await api.compare(body)); }
    } catch (e) { setErr(e instanceof ApiError && e.code === "budget_rejected" ? `Budget guard refused the call: ${e.message}` : errText(e)); await refreshTurns(); }
    finally { setBusy(null); }
  }

  const lastAssistant = [...turns].reverse().find((t) => t.role === "assistant");
  return (
    <div className="chat">
      <div className="stack" style={{ gap: 12 }}>
        <div className="between">
          <div className="row">
            <button className="btn btn-sm" disabled={!!busy || conn !== "connected"} onClick={() => newSession(false)}><IPlus size={14} />New chat</button>
            <button className="btn btn-sm" disabled={!!busy || conn !== "connected"} onClick={() => newSession(true)} data-tip="Loads the frozen 24-turn synthetic project chat. No model calls.">Load demo history</button>
          </div>
          {!live && health && <span className="pill warn">inference off: {health.provider.live_reason}</span>}
        </div>
        {conn !== "connected" ? (
          <Panel><Empty icon={<IChat size={22} />}>Connect to the gateway to chat.<br /><button className="btn btn-sm btn-primary" style={{ marginTop: 8 }} onClick={() => setView("settings")}>Add API key</button></Empty></Panel>
        ) : !sid ? (
          <Panel><Empty icon={<IChat size={22} />}>Start a new chat or load the demo history.</Empty></Panel>
        ) : (
          <div className="thread" aria-live="polite">
            {turns.length === 0 && <Empty>Empty conversation. Messages are stored verbatim in your memory vault.</Empty>}
            {turns.map((t) => (
              <div key={t.id} className={`msg ${t.role} fade-in`} dir="auto">
                {t.content}
                {t.id === lastAssistant?.id && lastChat && lastChat.session_id === sid && <ResponseMeta r={lastChat} />}
              </div>))}
            {busy === "chat" && <div className="msg assistant row"><span className="spin" /> <span className="muted">Assembling context and generating…</span></div>}
            <div ref={endRef} />
          </div>
        )}
        {cmp && <CompareResult cmp={cmp} />}
        {busy === "compare" && <Panel><div className="row"><span className="spin" /> Running full context, last-N and TokenEquity on the same history…</div></Panel>}
      </div>

      <div className="glass composer">
        {err && <div className="notice error">{err}</div>}
        <div className="between">
          <div className="seg" role="group" aria-label="Optimization mode">
            {MODES.map((m) => <button key={m.id} aria-pressed={prefs.mode === m.id} data-tip={m.tip} onClick={() => setPrefs({ ...prefs, mode: m.id })}>{m.label}</button>)}
          </div>
          {fixtures && sid && (
            <div className="row">
              <button className="btn btn-sm btn-ghost" onClick={() => { setMsg(fixtures.demo.suggested_message); setFault(false); }}>Demo question</button>
              <button className="btn btn-sm btn-ghost" data-tip="Deliberately drops retrieved context on the first attempt to show the guard expanding it." onClick={() => { setMsg(fixtures.demo.suggested_fault_message); setFault(true); }}>Fault demo</button>
            </div>)}
        </div>
        <div className="composer-row">
          <textarea className="field" dir="auto" rows={2} aria-label="Message" placeholder="Message in English, اردو or Roman Urdu…" value={msg}
            onChange={(e) => setMsg(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); run("chat"); } }}
            disabled={!sid || conn !== "connected"} />
          <button className="btn btn-primary" style={{ height: 44 }} disabled={!sid || !msg.trim() || !!busy || conn !== "connected"} onClick={() => run("chat")} aria-label="Send optimized message">
            {busy === "chat" ? <span className="spin" /> : <ISend />}<span>Send</span></button>
        </div>
        <div className="between tiny">
          <label className="check"><input type="checkbox" checked={fault} onChange={(e) => setFault(e.target.checked)} />Inject retrieval fault (demo)</label>
          <button className="btn btn-sm" disabled={!sid || !msg.trim() || !!busy || conn !== "connected"} onClick={() => run("compare")}
            data-tip="Runs full context, last-N and TokenEquity on the same history: about 4 metered calls. Operator key only.">Compare with baseline</button>
        </div>
      </div>
    </div>
  );
}
