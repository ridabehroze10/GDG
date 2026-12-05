import { useEffect, useState } from "react";
import { api, errText } from "../api";
import { useApp } from "../app/AppContext";
import type { Fixtures } from "../types";
import { IClock, ICoin, IProof } from "../ui/icons";
import { CompareBars, CostBars, Diverge, Empty, MeasuredTag, Panel, Skeleton, fmtCostChange, fmtInt, fmtPct, fmtUsd, signClass } from "../ui/viz";

const ARM_LABEL: Record<string, string> = { full: "Full context", truncated: "Naive last-6", optimized: "TokenEquity" };
const passMark = (v: boolean | null | undefined) => v == null ? <span className="muted">error</span> : v ? <span className="good">pass</span> : <span className="bad">fail</span>;

function download(name: string, text: string, type: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name; a.click(); URL.revokeObjectURL(a.href);
}

function RunBenchmark() {
  const { conn } = useApp();
  const [fx, setFx] = useState<Fixtures | null>(null);
  const [sel, setSel] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { if (conn === "connected") api.fixtures().then(setFx).catch(() => undefined); }, [conn]);
  if (conn !== "connected") return <div className="tiny">Connect with an operator key to run benchmarks.</div>;
  if (!fx) return <Skeleton h={60} />;
  const toggle = (id: string) => setSel(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id]);
  async function run() {
    setBusy(true); setErr(null);
    try { setRes(await api.benchmark(sel)); } catch (e) { setErr(errText(e)); } finally { setBusy(false); }
  }
  return (
    <div className="stack">
      <div className="notice">Each case makes ≈4 metered Gemini calls plus embeddings and is charged against the budget guard. Opening this page never runs a benchmark.</div>
      <div className="table-wrap"><table className="data">
        <thead><tr><th></th><th>case</th><th>category</th><th>language</th><th className="n">turns</th><th>question</th></tr></thead>
        <tbody>{fx.cases.map((c) => (
          <tr key={c.id}><td><input type="checkbox" aria-label={`Select ${c.id}`} checked={sel.includes(c.id)} onChange={() => toggle(c.id)} /></td>
            <td className="mono">{c.id}</td><td>{c.category.replace(/_/g, " ")}</td><td>{c.language.replace(/_/g, " ")}</td><td className="n">{c.history_turns}</td>
            <td dir="auto" className="tiny" style={{ maxWidth: 360 }}>{c.question}</td></tr>))}
        </tbody></table></div>
      <div className="row">
        <button className="btn btn-primary" disabled={busy || !sel.length} onClick={run}>{busy ? <><span className="spin" />Running {sel.length} case(s)…</> : `Run ${sel.length || ""} selected case${sel.length === 1 ? "" : "s"}`}</button>
        {res && <>
          <button className="btn btn-sm" onClick={() => download(`benchmark_${res.request_id}.json`, JSON.stringify(res, null, 1), "application/json")}>Export JSON</button>
        </>}
      </div>
      {err && <div className="notice error">{err}</div>}
      {res && (
        <div className="glass-2 panel-sm stack">
          {res.stopped_early && <div className="notice">Stopped early: {res.stopped_early}</div>}
          <div className="table-wrap"><table className="data">
            <thead><tr><th>arm</th><th className="n">passed</th><th className="n">critical</th><th className="n">gen tokens</th><th className="n">cost</th><th className="n">median ms</th></tr></thead>
            <tbody>{Object.entries<any>(res.report.per_arm).map(([a, v]) => (
              <tr key={a}><td>{ARM_LABEL[a] ?? a}</td><td className="n">{v.task_pass_final}/{v.cases}</td><td className="n">{v.critical_correct}/{v.critical_total}</td>
                <td className="n">{fmtInt(v.generation_tokens)}</td><td className="n">{fmtUsd(v.estimated_cost_usd, 5)}</td><td className="n">{fmtInt(v.median_latency_ms)}</td></tr>))}
            </tbody></table></div>
          <div className="tiny">Net incl. setup: <b className={signClass(res.report.savings.cold_start_including_all_prep.weighted_pct)}>{fmtPct(res.report.savings.cold_start_including_all_prep.weighted_pct)}</b> · excl. setup {fmtPct(res.report.savings.cold_start_excluding_prep.weighted_pct)} · run spend {fmtUsd(res.report.experiment_spend.estimated_usd_from_receipts, 5)}</div>
        </div>)}
    </div>
  );
}

export default function Proof() {
  const { evidence: ev } = useApp();
  if (!ev) return <Panel><Empty>Measured evidence is not available in this build.</Empty></Panel>;
  const arms = ["full", "truncated", "optimized"].filter((a) => ev.per_arm[a]);
  const incl = ev.savings.cold_start_including_all_prep, excl = ev.savings.cold_start_excluding_prep;
  const cost = ev.cost.cold_start;
  const bd = ev.cost_breakdown?.cold_start;
  const neg = ev.cases.filter((c) => (c.net_pct_incl_prep ?? 0) < 0);
  return (
    <>
      <Panel title="Full context vs naive truncation vs TokenEquity" icon={<IProof />} right={<MeasuredTag ev={ev} />}>
        <div className="table-wrap"><table className="data">
          <thead><tr><th>arm</th><th className="n">tasks passed</th><th className="n">first attempt</th><th className="n">critical fields</th><th className="n">input tokens</th><th className="n">generation tokens</th><th className="n">est. cost</th><th className="n">median latency</th><th className="n">fallbacks</th></tr></thead>
          <tbody>{arms.map((a) => { const v = ev.per_arm[a]; return (
            <tr key={a}><td><b style={{ color: a === "optimized" ? "var(--hi)" : undefined }}>{ARM_LABEL[a]}</b></td>
              <td className="n">{v.task_pass_final}/{v.cases}</td><td className="n">{v.task_pass_first_attempt}/{v.cases}</td><td className="n">{v.critical_correct}/{v.critical_total}</td>
              <td className="n">{fmtInt(v.input_tokens)}</td><td className="n">{fmtInt(v.generation_tokens)}</td><td className="n">{fmtUsd(v.estimated_cost_usd, 4)}</td>
              <td className="n">{fmtInt(v.median_latency_ms)} ms</td><td className="n">{v.fallbacks}</td></tr>); })}
          </tbody></table></div>
        <div className="tiny" style={{ marginTop: 8 }}>Generation tokens here are in-arm only; TokenEquity's one-time fact extraction is added in the net figures below. {ev.definition}</div>
      </Panel>

      <div className="grid-2">
        <Panel title="Net savings, every overhead counted" right={<span className={`pill ${neg.length ? "warn" : "good"}`}>{neg.length} negative cases</span>}>
          <div className="row" style={{ gap: 24, marginBottom: 14 }}>
            <div><div className={`metric metric-lg ${signClass(incl.weighted_pct)}`}>{fmtPct(incl.weighted_pct)}</div><div className="tiny">incl. one-time setup</div></div>
            <div><div className={`metric metric-lg ${signClass(excl.weighted_pct)}`}>{fmtPct(excl.weighted_pct)}</div><div className="tiny">excl. one-time setup</div></div>
            <div><div className="metric metric-md">{fmtPct(incl.median_pct)}</div><div className="tiny">median case</div></div>
          </div>
          <CompareBars baseline={incl.sum_baseline ?? 0} optimized={incl.sum_optimized ?? 0} overhead={(incl.sum_optimized ?? 0) - (excl.sum_optimized ?? 0)} />
        </Panel>
        <Panel title="Estimated cost vs full context" icon={<ICoin />} right={<span className="pill">estimate</span>}>
          <div className="row" style={{ gap: 24, marginBottom: 14 }}>
            <div><div className={`metric metric-lg ${signClass(bd?.answer_only_pct)}`}>{fmtCostChange(bd?.answer_only_pct)}</div><div className="tiny">per answer, after setup</div></div>
            <div><div className={`metric metric-lg ${signClass(cost.net_pct)}`}>{fmtCostChange(cost.net_pct)}</div><div className="tiny">first question, incl. one-time setup</div></div>
          </div>
          {bd && <CostBars b={bd} />}
          <div className="tiny" style={{ marginTop: 10 }}>The prompt is about half the size, so each answer costs less. The one-time setup (reading the history to extract facts, plus embedding it) is larger than those savings on these ~2k-token test chats, and new turns are re-extracted as a session grows.</div>
        </Panel>
      </div>

      <Panel title="Per-case results" icon={<IClock />} right={<span className="tiny">every measured case shown, including failures and negatives</span>}>
        <div className="table-wrap"><table className="data">
          <thead><tr><th>case</th><th>category</th><th>language</th><th>full</th><th>last-6</th><th>TokenEquity</th><th className="n">baseline</th><th className="n">TokenEquity incl. setup</th><th>net</th><th className="n"></th><th className="n">latency full / TE</th></tr></thead>
          <tbody>{ev.cases.map((c) => (
            <tr key={c.id}>
              <td className="mono">{c.id}{c.fallback_used && <span className="pill warn" style={{ marginLeft: 6 }}>fallback</span>}</td>
              <td>{c.category.replace(/_/g, " ")}</td><td>{c.language.replace(/_/g, " ")}</td>
              <td>{passMark(c.pass.full)}</td><td>{c.pass.truncated === undefined ? <span className="muted">—</span> : passMark(c.pass.truncated)}</td><td>{passMark(c.pass.optimized)}</td>
              <td className="n">{fmtInt(c.baseline_tokens)}</td><td className="n">{fmtInt(c.optimized_tokens_incl_prep)}</td>
              <td><Diverge value={c.net_pct_incl_prep} /></td><td className={`n ${signClass(c.net_pct_incl_prep)}`}>{fmtPct(c.net_pct_incl_prep)}</td>
              <td className="n">{fmtInt(c.latency_ms.full)} / {fmtInt(c.latency_ms.optimized)} ms</td>
            </tr>))}
          </tbody></table></div>
        <div className="tiny" style={{ marginTop: 8 }}>“Fault injection” deliberately removes context on the first attempt to test recovery; it is excluded from the savings totals. Errors in the last-6 arm are timeouts and are not used in any claim.</div>
      </Panel>

      <Panel title="Limitations">
        <ul className="stack" style={{ gap: 4, margin: 0, paddingLeft: 18, fontSize: 12.5, color: "var(--text-2)" }}>{ev.limitations.map((l) => <li key={l}>{l}</li>)}
          <li>Quality is scored with deterministic checks on predeclared fields; it does not prove equivalence for open-ended answers.</li></ul>
      </Panel>

      <Panel title="Run a new benchmark">
        <details className="disclosure"><summary>Select cases (metered, operator only)</summary><div style={{ marginTop: 10 }}><RunBenchmark /></div></details>
      </Panel>
    </>
  );
}
