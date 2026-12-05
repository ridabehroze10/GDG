import { useState } from "react";
import { api, ApiError, uuid } from "../api";
import type { Arm, ChatResponse, CompareResponse, Fixtures, Mode, Receipt, Turn } from "../types";
import ContextInspector from "./ContextInspector";
import { ReceiptTable } from "./UsageReceipts";

const fmtPct = (v: number | null | undefined) => (v === null || v === undefined ? "unavailable" : `${v.toFixed(1)}%`);
const fmtUsd = (v: number | null | undefined) => (v === null || v === undefined ? "unknown" : `$${v.toFixed(6)}`);

function Checks({ q }: { q: { checks: { name: string; passed: boolean | null; detail: string | null }[]; status: string; fallback_used: boolean; reason: string | null } }) {
  return (
    <div className="small">
      <div className="row">
        <span className={`badge ${q.status === "failed" ? "err" : q.status === "uncertain" ? "warn" : ""}`}>quality: {q.status}</span>
        {q.fallback_used && <span className="badge warn">context expanded / fallback used</span>}
      </div>
      {q.reason && <div className="warn">{q.reason}</div>}
      <ul style={{ margin: "4px 0", paddingLeft: 18 }}>
        {q.checks.map((c) => (
          <li key={c.name}>
            <span className={c.passed === null ? "muted" : c.passed ? "ok" : "err"}>{c.passed === null ? "–" : c.passed ? "✓" : "✗"}</span>{" "}
            {c.name} <span className="muted">{c.detail}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ArmCard({ title, arm, turnsById }: { title: string; arm: Arm; turnsById: Record<string, Turn> }) {
  return (
    <div className="panel">
      <h3>{title} <span className="muted small">({arm.mode_used})</span></h3>
      {arm.error ? <div className="alert error">{arm.error.code}: {arm.error.message}</div>
        : <div className="answer" dir="auto">{arm.answer}</div>}
      <div className="kpis" style={{ marginTop: 8 }}>
        <div className="kpi"><div className="v">{arm.usage.input_tokens ?? "n/a"}</div><div className="l">input tokens (measured)</div></div>
        <div className="kpi"><div className="v">{arm.usage.generation_tokens}</div><div className="l">generation total tokens</div></div>
        <div className="kpi"><div className="v">{arm.latency_ms ?? "n/a"} ms</div><div className="l">wall-clock latency</div></div>
      </div>
      {arm.warnings.map((w, i) => <div key={i} className="warn small">{w}</div>)}
      <Checks q={arm.quality} />
      <details><summary>Context</summary><ContextInspector ctx={arm.context} turnsById={turnsById} /></details>
      <details><summary>Receipts ({arm.receipts.length})</summary><ReceiptTable receipts={arm.receipts} /></details>
    </div>
  );
}

export default function ChatPlayground({ sid, mode, turnsById, fixtures, onChanged }:
  { sid: string; mode: Mode; turnsById: Record<string, Turn>; fixtures: Fixtures | null; onChanged: () => void }) {
  const [msg, setMsg] = useState("");
  const [fault, setFault] = useState(false);
  const [busy, setBusy] = useState<null | "chat" | "compare">(null);
  const [err, setErr] = useState<string | null>(null);
  const [errReceipts, setErrReceipts] = useState<Receipt[]>([]);
  const [chat, setChat] = useState<ChatResponse | null>(null);
  const [cmp, setCmp] = useState<CompareResponse | null>(null);

  async function run(kind: "chat" | "compare") {
    if (!sid || !msg.trim() || busy) return;
    setBusy(kind); setErr(null); setErrReceipts([]);
    const body = { session_id: sid, message: msg, mode, request_id: uuid(), inject_fault: fault ? "retrieval_miss" : null };
    try {
      if (kind === "chat") { setChat(await api.chat(body)); setCmp(null); onChanged(); }
      else { setCmp(await api.compare(body)); setChat(null); }
    } catch (e) {
      if (e instanceof ApiError) { setErr(`${e.code}: ${e.message}`); setErrReceipts(((e.body as any)?.receipts ?? []) as Receipt[]); }
      else setErr(String(e));
      onChanged();
    } finally { setBusy(null); }
  }

  const s = cmp?.savings;
  return (
    <>
      <section className="panel">
        <h3>Playground</h3>
        {!sid && <div className="alert">Create or select a session first (top bar). “New session + demo history” loads the frozen synthetic chat without any model calls.</div>}
        <textarea rows={3} dir="auto" placeholder="Type a message (any language/script; stored verbatim)…" value={msg} onChange={(e) => setMsg(e.target.value)} />
        <div className="row" style={{ marginTop: 8 }}>
          <button className="primary" disabled={!sid || !msg.trim() || !!busy} onClick={() => run("chat")}>
            {busy === "chat" ? "Running optimized chat…" : "Run optimized chat"}</button>
          <button disabled={!sid || !msg.trim() || !!busy} onClick={() => run("compare")}>
            {busy === "compare" ? "Running 3 arms (full, last-N, TokenEquity)…" : "Compare three arms"}</button>
          <label className="row small"><input type="checkbox" checked={fault} onChange={(e) => setFault(e.target.checked)} />
            Deliberate fault injection: retrieval miss</label>
          {fixtures && (<>
            <button className="small" onClick={() => setMsg(fixtures.demo.suggested_message)}>Use demo request</button>
            <button className="small" onClick={() => { setMsg(fixtures.demo.suggested_fault_message); setFault(true); }}>Use fault demo</button>
          </>)}
        </div>
        <div className="muted small" style={{ marginTop: 6 }}>Each compare run makes at least 3 billable generation calls (plus embeddings/extraction on first run). The budget guard refuses calls beyond the configured cap.</div>
        {err && <div className="alert error" style={{ marginTop: 8 }}>{err}</div>}
        {errReceipts.length > 0 && <ReceiptTable receipts={errReceipts} />}
      </section>

      {chat && (
        <section className="grid2">
          <div className="panel">
            <h3>Answer <span className="muted small">mode used: {chat.mode_used}</span></h3>
            <div className="answer" dir="auto">{chat.answer}</div>
            {chat.warnings.map((w, i) => <div key={i} className="warn small">{w}</div>)}
            <div className="kpis" style={{ marginTop: 8 }}>
              <div className="kpi"><div className="v">{chat.usage.generation_tokens ?? "n/a"}</div><div className="l">generation tokens (measured)</div></div>
              <div className="kpi"><div className="v">{chat.usage.overhead_tokens ?? "n/a"}</div><div className="l">extraction overhead tokens</div></div>
              <div className="kpi"><div className="v">{chat.usage.embedding_tokens ?? "n/a"}</div><div className="l">embedding tokens (separate unit)</div></div>
              <div className="kpi"><div className="v">{fmtUsd(chat.usage.estimated_cost_usd)}</div><div className="l">estimated cost</div></div>
            </div>
            <div className="muted small">No baseline was executed for this chat; compare against the full-history <i>estimate</i> only. Use “Compare three arms” for measured savings.</div>
            <Checks q={chat.quality} />
          </div>
          <div className="panel">
            <h3>Context inspector</h3>
            <ContextInspector ctx={chat.context} turnsById={turnsById} />
            <details style={{ marginTop: 8 }}><summary>Attempts ({chat.quality.attempts.length})</summary>
              <pre className="small mono" style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(chat.quality.attempts, null, 1)}</pre></details>
            <details><summary>Receipts ({chat.usage.receipts.length})</summary><ReceiptTable receipts={chat.usage.receipts} /></details>
          </div>
        </section>
      )}

      {cmp && (
        <>
          <section className="panel">
            <h3>Measured comparison on a frozen snapshot of {cmp.history_turns} turns</h3>
            {s && s.available ? (
              <div className="kpis">
                <div className="kpi"><div className="v">{fmtPct(s.gross_input_reduction?.net_savings_pct)}</div><div className="l">gross input reduction (measured prompt tokens)</div></div>
                <div className="kpi"><div className="v">{fmtPct(s.net_excluding_prep?.net_savings_pct)}</div><div className="l">net savings, this request's overhead only</div></div>
                <div className="kpi"><div className="v">{fmtPct(s.net_with_amortized_prep?.net_savings_pct)}</div><div className="l">net incl. prep amortised over {s.measured_optimized_requests_in_session} measured request(s)</div></div>
                <div className="kpi"><div className="v">{fmtPct(s.net_with_all_session_prep?.net_savings_pct)}</div><div className="l">net incl. ALL session prep</div></div>
                <div className="kpi"><div className="v">{(cmp.arms.optimized?.quality.checks ?? []).filter((c) => c.passed).length}/{(cmp.arms.optimized?.quality.checks ?? []).filter((c) => c.passed !== null).length}</div><div className="l">optimized-arm checks passed</div></div>
                <div className="kpi"><div className="v">{fmtUsd((s.cost_usd?.full ?? 0) + (s.cost_usd?.optimized_request ?? 0) + (s.cost_usd?.prep_this_request ?? 0) + (cmp.arms.truncated?.usage.estimated_cost_usd ?? 0))}</div><div className="l">experiment spend this run{s.cost_usd?.unknown_cost_calls ? ` (${s.cost_usd.unknown_cost_calls} calls unknown)` : ""}</div></div>
              </div>
            ) : <div className="alert">Savings unavailable: {s?.reason}</div>}
            <div className="muted small" style={{ marginTop: 6 }}>
              B = full-arm generation tokens ({s?.baseline_generation_tokens ?? "n/a"}); O = optimized generation + extraction/fallback overhead.
              Embedding tokens are reported separately ({JSON.stringify(s?.embedding_tokens ?? {})}). Negative savings are shown as negative. {cmp.note}
            </div>
          </section>
          <section className="grid3">
            {cmp.arms.full && <ArmCard title="Full context" arm={cmp.arms.full} turnsById={turnsById} />}
            {cmp.arms.truncated && <ArmCard title="Naive last-N" arm={cmp.arms.truncated} turnsById={turnsById} />}
            {cmp.arms.optimized && <ArmCard title="TokenEquity" arm={cmp.arms.optimized} turnsById={turnsById} />}
          </section>
        </>
      )}
    </>
  );
}
