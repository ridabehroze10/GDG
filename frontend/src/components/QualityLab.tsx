import { useState } from "react";
import { api, ApiError } from "../api";
import type { Fixtures } from "../types";

function download(name: string, text: string, type: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name; a.click();
}

function toCsv(res: any): string {
  const rows = [["case", "arm", "passed", "critical_correct", "critical_total", "input_tokens", "generation_tokens",
    "overhead_tokens", "embedding_tokens", "cost_usd", "latency_ms", "fallback", "raw_turn_recall", "evidence_recall", "error"]];
  for (const r of res.results) for (const [arm, e] of Object.entries<any>(r.arms)) rows.push([
    r.id, arm, e.score?.passed ?? "", e.score?.critical_correct ?? "", e.score?.critical_total ?? "", e.usage.input_tokens ?? "",
    e.usage.generation_tokens, e.usage.overhead_tokens, e.usage.embedding_tokens, e.usage.estimated_cost_usd, e.latency_ms ?? "",
    e.fallback_used, e.retrieval?.raw_turn_recall ?? "", e.retrieval?.evidence_recall ?? "", e.error?.code ?? ""]);
  return rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
}

const pct = (s: any) => (s?.net_savings_pct === null || s?.net_savings_pct === undefined ? "unavailable" : `${s.net_savings_pct}%`);

export default function QualityLab({ fixtures }: { fixtures: Fixtures | null }) {
  const [sel, setSel] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!fixtures) return <div className="panel muted">Loading fixtures…</div>;
  const selected = sel ?? fixtures.default_cases.slice(0, 3);
  const toggle = (id: string) => setSel(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  async function run() {
    setBusy(true); setErr(null);
    try { setRes(await api.benchmark(selected)); } catch (e) { setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)); }
    finally { setBusy(false); }
  }
  const rep = res?.report;
  return (
    <>
      <section className="panel">
        <h3>Curated benchmark (frozen synthetic histories, controlled replay)</h3>
        <table>
          <thead><tr><th></th><th>id</th><th>category</th><th>language</th><th>turns</th><th>question</th><th>expected (critical)</th></tr></thead>
          <tbody>{fixtures.cases.map((c) => (
            <tr key={c.id}>
              <td><input type="checkbox" checked={selected.includes(c.id)} onChange={() => toggle(c.id)} /></td>
              <td className="mono">{c.id}</td><td>{c.category}</td><td>{c.language}</td><td className="num">{c.history_turns}</td>
              <td dir="auto" className="small">{c.question}</td>
              <td className="mono small">{JSON.stringify(Object.fromEntries(c.critical_keys.map((k) => [k, c.expected[k]])))}</td>
            </tr>))}
          </tbody>
        </table>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="primary" disabled={busy || !selected.length} onClick={run}>{busy ? `Running ${selected.length} case(s) sequentially…` : `Run ${selected.length} case(s)`}</button>
          <span className="muted small">≈ 3 generation calls + 1 extraction + 2 embedding requests per case. Start with 3 cases, check spend, then expand.</span>
        </div>
        {err && <div className="alert error" style={{ marginTop: 8 }}>{err}</div>}
      </section>
      {res && (
        <>
          <section className="panel">
            <h3>Report: {res.cases_completed}/{res.cases_requested.length} cases · model {res.model} · embed {res.embed_model}
              <button className="small" style={{ marginLeft: 8 }} onClick={() => download(`benchmark_${res.request_id}.json`, JSON.stringify(res, null, 1), "application/json")}>Export JSON</button>
              <button className="small" style={{ marginLeft: 4 }} onClick={() => download(`benchmark_${res.request_id}.csv`, toCsv(res), "text/csv")}>Export CSV</button></h3>
            {res.stopped_early && <div className="alert">Stopped early (partial results): {res.stopped_early}</div>}
            <table>
              <thead><tr><th>arm</th><th className="num">task pass</th><th className="num">critical correct</th><th className="num">input tokens</th>
                <th className="num">generation tok</th><th className="num">overhead tok</th><th className="num">embed tok</th><th className="num">cost USD</th>
                <th className="num">mean ms</th><th className="num">fallbacks</th><th className="num">errors</th></tr></thead>
              <tbody>{Object.entries<any>(rep.per_arm).map(([a, v]) => (
                <tr key={a}><td>{a}</td><td className="num">{v.task_pass}/{v.cases}</td><td className="num">{v.critical_correct}/{v.critical_total}</td>
                  <td className="num">{v.input_tokens}</td><td className="num">{v.generation_tokens}</td><td className="num">{v.overhead_tokens}</td>
                  <td className="num">{v.embedding_tokens}</td><td className="num">{v.estimated_cost_usd}</td><td className="num">{v.mean_latency_ms}</td>
                  <td className="num">{v.fallbacks}</td><td className="num">{v.errors}</td></tr>))}
              </tbody>
            </table>
            {rep.workload && (
              <div className="kpis" style={{ marginTop: 10 }}>
                <div className="kpi"><div className="v">{pct(rep.workload.gross_input_reduction)}</div><div className="l">gross input reduction vs full</div></div>
                <div className="kpi"><div className="v">{pct(rep.workload.net_savings_including_prep)}</div><div className="l">net savings incl. all prep (B={rep.workload.baseline_generation_tokens_B}, O={rep.workload.optimized_tokens_O_including_prep})</div></div>
                <div className="kpi"><div className="v">{pct(rep.workload.net_savings_excluding_prep)}</div><div className="l">net excl. one-time prep</div></div>
                <div className="kpi"><div className="v">{rep.workload.mean_evidence_recall ?? "n/a"}</div><div className="l">evidence recall on known source turns (raw {rep.workload.mean_raw_turn_recall ?? "n/a"})</div></div>
                <div className="kpi"><div className="v">${rep.actual_experiment_spend_usd}</div><div className="l">actual experiment spend (all arms, estimated from receipts)</div></div>
              </div>
            )}
            <div className="muted small" style={{ marginTop: 6 }}>{res.note}</div>
          </section>
          <section className="panel">
            <h3>Per-case details</h3>
            {res.results.map((r: any) => (
              <details key={r.id}>
                <summary><span className="mono">{r.id}</span> — {Object.entries<any>(r.arms).map(([a, e]) =>
                  <span key={a} className={`badge ${e.error ? "err" : e.score?.passed ? "ok" : "err"}`} style={{ marginLeft: 4 }}>{a}: {e.error ? "error" : e.score?.passed ? "pass" : "fail"}</span>)}
                  {r.savings?.available && <span className="muted small"> · net (excl. prep) {pct(r.savings.net_excluding_prep)}</span>}</summary>
                <div className="grid3">{Object.entries<any>(r.arms).map(([a, e]) => (
                  <div key={a} className="panel small">
                    <b>{a}</b> <span className="muted">({e.mode_used})</span>
                    {e.error ? <div className="err">{e.error.code}: {e.error.message}</div> : <div className="answer mono" dir="auto">{e.answer}</div>}
                    {e.score && <table><tbody>{Object.entries<any>(e.score.fields).map(([k, f]) => (
                      <tr key={k}><td className="mono">{k}{f.critical ? "*" : ""}</td><td>exp {JSON.stringify(f.expected)}</td><td>got {JSON.stringify(f.actual)}</td><td className={f.correct ? "ok" : "err"}>{f.correct ? "✓" : "✗"}</td></tr>))}</tbody></table>}
                    {e.retrieval && <div>raw-turn recall {e.retrieval.raw_turn_recall} · evidence recall {e.retrieval.evidence_recall}</div>}
                    <div>input {e.usage.input_tokens ?? "n/a"} · gen {e.usage.generation_tokens} · overhead {e.usage.overhead_tokens} · {e.latency_ms} ms</div>
                  </div>))}
                </div>
                <div className="small muted">Facts extracted: {r.facts.map((f: any) => `${f.key}=${f.value?.text} [${f.status}]`).join("; ") || "none"}</div>
              </details>
            ))}
          </section>
        </>
      )}
    </>
  );
}
