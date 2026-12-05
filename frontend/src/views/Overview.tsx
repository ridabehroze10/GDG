import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../app/AppContext";
import { IChart, IClock, ICoin, ILayers, IPin, IProof, IVault } from "../ui/icons";
import { Allocation, CompareBars, Empty, MeasuredTag, Panel, Skeleton, Sparkline, fmtCostChange, fmtInt, fmtPct, fmtUsd, signClass } from "../ui/viz";

export function SavingsHero({ compact = false }: { compact?: boolean }) {
  const { evidence: ev } = useApp();
  if (!ev) return <Panel><div className="stack"><Skeleton h={12} w="40%" /><Skeleton h={40} w="55%" /><Skeleton h={60} /></div></Panel>;
  const incl = ev.savings.cold_start_including_all_prep;
  const excl = ev.savings.cold_start_excluding_prep;
  const warm = ev.savings.warm_session_excluding_prep;
  const cases = ev.cases.filter((c) => c.net_pct_incl_prep != null && c.kind === "cold_start" && c.category !== "fault_injection");
  const prep = (incl.sum_optimized ?? 0) - (excl.sum_optimized ?? 0);
  return (
    <Panel className="fade-in" title="Net token savings" icon={<IChart />} right={<MeasuredTag ev={ev} />}>
      <div className={compact ? "stack" : "hero"}>
        <div className="stack" style={{ gap: 14 }}>
          <div>
            <div className={`metric ${compact ? "metric-lg" : "metric-xl"} ${signClass(incl.weighted_pct)}`}>{fmtPct(incl.weighted_pct)}</div>
            <div className="label" style={{ marginTop: 6 }}>
              Weighted net generation tokens, <b>all optimization overhead included</b>
              <br />
              {fmtInt(incl.net_saved)} tokens saved across {incl.cases} single-question cases · {incl.negative_cases} of {incl.cases} cases were negative
            </div>
          </div>
          <div className="stat-row">
            <div className="glass-2 stat" data-tip="Same cases, excluding the one-time fact extraction that a session pays once.">
              <div className="metric pos">{fmtPct(excl.weighted_pct)}</div><div className="tiny">per answer, excl. one-time setup</div></div>
            <div className="glass-2 stat" data-tip="Follow-up questions in one session (warm workload, 3 questions after setup).">
              <div className="metric pos">{fmtPct(warm.weighted_pct)}</div><div className="tiny">per follow-up question</div></div>
          </div>
          <div>
            <div className="between tiny"><span>Each single-question case, incl. overhead</span><span className="num">{fmtPct(incl.min_pct, 0)} … {fmtPct(incl.max_pct, 0)}</span></div>
            <Sparkline title="Per-case net token savings including overhead" values={cases.map((c) => c.net_pct_incl_prep as number)} labels={cases.map((c) => c.id)} />
          </div>
        </div>
        <div className="stack" style={{ gap: 16, alignContent: "start" }}>
          <CompareBars baseline={incl.sum_baseline ?? 0} optimized={incl.sum_optimized ?? 0} overhead={prep} />
          {!compact && <dl className="kv">
            <dt>Gross prompt reduction (input only)</dt><dd className="pos">{fmtPct(ev.savings.cold_start_gross_input_reduction.weighted_pct)}</dd>
            <dt>Embedding tokens (separate model, reported apart)</dt><dd>{fmtInt(ev.savings.embedding_tokens_total)}</dd>
            <dt>Model</dt><dd>{ev.model}</dd>
          </dl>}
        </div>
      </div>
    </Panel>
  );
}

export function CostCard() {
  const { evidence: ev } = useApp();
  if (!ev) return <Panel title="Estimated cost" icon={<ICoin />}><Skeleton h={40} /></Panel>;
  const b = ev.cost_breakdown?.cold_start, w = ev.cost_breakdown?.warm_session ?? null;
  const c = ev.cost.cold_start;
  return (
    <Panel title="Estimated cost vs full context" icon={<ICoin />} right={<span className="pill">estimate</span>}>
      <div className="stat-row">
        <div>
          <div className={`metric metric-lg ${signClass(b?.answer_only_pct)}`}>{fmtCostChange(b?.answer_only_pct)}</div>
          <div className="tiny">per answer, after setup</div>
        </div>
        <div>
          <div className={`metric metric-lg ${signClass(c.net_pct)}`}>{fmtCostChange(c.net_pct)}</div>
          <div className="tiny">first question, incl. one-time setup</div>
        </div>
      </div>
      <hr className="divider" />
      <dl className="kv">
        <dt>Full context ({b?.cases ?? "—"} questions)</dt><dd>{fmtUsd(c.full_usd)}</dd>
        <dt>TokenEquity answers</dt><dd>{fmtUsd(b?.answer_only_usd)}</dd>
        <dt>One-time setup (fact extraction + embedding)</dt><dd className="warn">{fmtUsd(b?.setup_usd)}</dd>
        <dt>4-question session, setup included</dt><dd className={signClass(w?.total_pct)}>{fmtCostChange(w?.total_pct)}</dd>
      </dl>
      <div className="tiny" style={{ marginTop: 8 }}>Answers are cheaper because the prompt is ~half the size, but the one-time setup costs more than it saves on these short (~2k-token) test chats. Receipts × verified price table; not an invoice.</div>
    </Panel>
  );
}

export function QualityCard() {
  const { evidence: ev } = useApp();
  if (!ev) return <Panel title="Quality verification" icon={<IProof />}><Skeleton h={40} /></Panel>;
  const o = ev.per_arm.optimized, f = ev.per_arm.full, t = ev.per_arm.truncated;
  return (
    <Panel title="Quality verification" icon={<IProof />} right={<span className={`pill ${ev.quality.regressions_full_pass_optimized_fail.length ? "warn" : "good"}`}>{ev.quality.regressions_full_pass_optimized_fail.length ? `${ev.quality.regressions_full_pass_optimized_fail.length} regressions` : "no regressions"}</span>}>
      <div className="row" style={{ gap: 18, alignItems: "baseline" }}>
        <div><span className="metric metric-lg">{o.task_pass_final}/{o.cases}</span><div className="tiny">TokenEquity tasks passed</div></div>
        <div><span className="metric metric-md muted">{f.task_pass_final}/{f.cases}</span><div className="tiny">full context</div></div>
        {t && <div><span className="metric metric-md muted">{t.task_pass_final}/{t.cases}</span><div className="tiny">last-6 truncation</div></div>}
      </div>
      <hr className="divider" />
      <dl className="kv">
        <dt>Critical fields correct</dt><dd>{o.critical_correct}/{o.critical_total}</dd>
        <dt>Source-evidence recall</dt><dd>{ev.quality.mean_evidence_recall != null ? `${Math.round(ev.quality.mean_evidence_recall * 100)}%` : "—"}</dd>
        <dt>Fallbacks (context expansion)</dt><dd>{o.fallbacks}</dd>
      </dl>
      <div className="tiny" style={{ marginTop: 8 }}>Deterministic checks on {o.cases} curated cases; not a guarantee of equivalence.</div>
    </Panel>
  );
}

export function AllocationCard() {
  const { lastChat, setView } = useApp();
  const c = lastChat?.context;
  return (
    <Panel title="Context allocation" icon={<ILayers />} right={c && <span className="pill blue">{lastChat?.mode_used}</span>}>
      {c ? (
        <>
          <Allocation recent={c.recent_ids.length} retrieved={c.retrieved_ids.length} paged={c.paged_out_ids.length} pinned={c.pinned_fact_ids.length} />
          <div className="tiny" style={{ marginTop: 10 }}>
            {c.bypassed ? `Short history sent in full: ${c.bypass_reason}` :
              `Prompt ≈ ${fmtInt(c.assembled_input_estimate)} vs ${fmtInt(c.full_input_estimate)} tokens for full history (local estimate). Retrieval: ${c.retrieval_mode}.`}
          </div>
        </>
      ) : <Empty icon={<ILayers size={20} />}>No optimized request yet in this browser session.<br /><button className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setView("chat")}>Open Chat</button></Empty>}
    </Panel>
  );
}

export function VaultCard() {
  const { sid, turns, conn, setView } = useApp();
  const [facts, setFacts] = useState<{ active: number; superseded: number } | null>(null);
  useEffect(() => {
    if (!sid || conn !== "connected") return;
    let alive = true;
    api.facts(sid).then((f) => alive && setFacts({ active: f.active.length, superseded: f.superseded.length })).catch(() => undefined);
    return () => { alive = false; };
  // oxlint-disable-next-line react/exhaustive-effect-dependencies -- turns.length is a deliberate refetch trigger (new turns may add facts)
  }, [sid, conn, turns.length]);
  return (
    <Panel title="Memory vault" icon={<IVault />} right={<button className="btn btn-sm btn-ghost" onClick={() => setView("vault")}>Open</button>}>
      {!sid ? <Empty>No session selected.</Empty> : (
        <div className="stat-row">
          <div><div className="metric metric-lg">{turns.length}</div><div className="tiny">original turns, stored verbatim</div></div>
          <div><div className="metric metric-lg"><IPin size={14} /> {facts?.active ?? "—"}</div><div className="tiny">pinned facts · {facts?.superseded ?? "—"} superseded</div></div>
        </div>
      )}
    </Panel>
  );
}

function ActivityCard() {
  const { sid, conn, lastChat } = useApp();
  const [rows, setRows] = useState<any[] | null>(null);
  const load = useCallback(async () => {
    if (!sid || conn !== "connected") { setRows(null); return; }
    try { const s = await api.stats(sid); setRows([...s.receipts].reverse().slice(0, 8)); } catch { setRows([]); }
  }, [sid, conn]);
  // oxlint-disable-next-line react/set-state-in-effect, react/exhaustive-effect-dependencies -- async load; lastChat is a deliberate refetch trigger
  useEffect(() => { load(); }, [load, lastChat]);
  return (
    <Panel title="Recent optimization activity" icon={<IClock />} right={<span className="tiny">metered calls · this session</span>}>
      {rows == null ? <Empty>Select a session to see its receipts.</Empty> : rows.length === 0 ? <Empty>No metered calls in this session yet.</Empty> : (
        <div className="table-wrap"><table className="data">
          <thead><tr><th>purpose</th><th>arm</th><th className="n">tokens</th><th className="n">ms</th><th className="n">cost</th><th>status</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}><td>{r.purpose.replace(/_/g, " ")}</td><td className="muted">{r.arm}</td><td className="n">{fmtInt(r.total_tokens ?? r.input_tokens)}</td>
              <td className="n">{fmtInt(r.latency_ms)}</td><td className="n">{r.estimated_cost_usd == null ? "unknown" : fmtUsd(r.estimated_cost_usd, 5)}</td>
              <td><span className={`pill ${r.status === "ok" ? "good" : "warn"}`}>{r.status}</span></td></tr>))}
          </tbody></table></div>
      )}
    </Panel>
  );
}

export default function Overview() {
  return (
    <>
      <SavingsHero />
      <div className="grid">
        <QualityCard />
        <CostCard />
        <AllocationCard />
        <VaultCard />
      </div>
      <ActivityCard />
    </>
  );
}
