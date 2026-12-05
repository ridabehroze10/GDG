import { useEffect, useState, useCallback } from "react";
import { api, ApiError } from "../api";
import type { Receipt } from "../types";

const n = (v: number | null | undefined) => (v === null || v === undefined ? "—" : v);

export function ReceiptTable({ receipts }: { receipts: Receipt[] }) {
  if (!receipts.length) return <div className="muted small">No receipts.</div>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table>
        <thead><tr><th>arm</th><th>purpose</th><th>model</th><th className="num">in</th><th className="num">out</th>
          <th className="num">think</th><th className="num">cached</th><th className="num">total</th><th className="num">ms</th>
          <th className="num">cost USD</th><th>status</th></tr></thead>
        <tbody>{receipts.map((r) => (
          <tr key={r.id}>
            <td>{r.arm}</td><td>{r.purpose}</td><td className="mono small">{r.model}</td>
            <td className="num">{n(r.input_tokens)}</td><td className="num">{n(r.output_tokens)}</td>
            <td className="num">{n(r.thinking_tokens)}</td><td className="num">{n(r.cached_tokens)}</td>
            <td className="num">{n(r.total_tokens)}</td><td className="num">{n(r.latency_ms)}</td>
            <td className="num">{r.estimated_cost_usd === null ? "unknown" : r.estimated_cost_usd.toFixed(7)}</td>
            <td className={r.status === "ok" ? "ok" : "err"} title={r.error ?? ""}>{r.status}</td>
          </tr>))}
        </tbody>
      </table>
      <div className="muted small">“—” = provider did not report it (never assumed zero).</div>
    </div>
  );
}

export default function UsageReceipts({ sid }: { sid: string }) {
  const [budget, setBudget] = useState<any>(null);
  const [stats, setStats] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = useCallback(async () => {
    setErr(null);
    try {
      setBudget(await api.budget());
      setStats(sid ? await api.stats(sid) : null);
    } catch (e) { setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)); }
  }, [sid]);
  // oxlint-disable-next-line react/set-state-in-effect -- async data load on mount/selection change (standard fetch pattern)
  useEffect(() => { load(); }, [load]);
  return (
    <>
      <section className="panel">
        <h3>Budget circuit breaker <button className="small" onClick={load}>Refresh</button></h3>
        {err && <div className="alert error">{err}</div>}
        {budget && (
          <>
            <div className="kpis">
              <div className="kpi"><div className="v">${(budget.settled_usd + budget.reserved_usd).toFixed(4)} / ${budget.cap_usd.toFixed(2)}</div><div className="l">committed (settled + reserved) vs AI cap</div></div>
              <div className="kpi"><div className="v">{budget.generation_calls} / {budget.max_generation_calls}</div><div className="l">generation calls</div></div>
              <div className="kpi"><div className="v">{budget.embedding_calls} / {budget.max_embed_calls}</div><div className="l">embedding calls</div></div>
              <div className="kpi"><div className="v">${(budget.unreconciled_usd ?? 0).toFixed(4)}</div><div className="l">unreconciled (failed/unknown-usage calls kept at reservation)</div></div>
              <div className="kpi"><div className={`v ${budget.enabled ? "ok" : "err"}`}>{budget.enabled ? "armed" : "KILLED"}</div><div className="l">kill switch state</div></div>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <button className="danger" disabled={!budget.enabled} onClick={async () => { if (confirm("Disable all live inference now?")) { await api.kill(); load(); } }}>Kill switch: disable live inference</button>
              <span className="muted small">{budget.note}</span>
            </div>
          </>
        )}
      </section>
      <section className="panel">
        <h3>Session receipts</h3>
        {!sid ? <div className="muted">Select a session.</div> : stats ? (
          <>
            <div className="kpis">
              <div className="kpi"><div className="v">{stats.summary.generation_tokens}</div><div className="l">generation tokens</div></div>
              <div className="kpi"><div className="v">{stats.summary.overhead_tokens}</div><div className="l">overhead tokens (extraction)</div></div>
              <div className="kpi"><div className="v">{stats.summary.embedding_tokens}</div><div className="l">embedding tokens</div></div>
              <div className="kpi"><div className="v">${stats.summary.estimated_cost_usd.toFixed(6)}</div><div className="l">estimated cost ({stats.summary.cost_unknown_calls} calls unknown)</div></div>
            </div>
            <div className="scroll" style={{ marginTop: 8 }}><ReceiptTable receipts={stats.receipts} /></div>
          </>
        ) : null}
      </section>
    </>
  );
}
