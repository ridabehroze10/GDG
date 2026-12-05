import { useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../api";
import type { Fact, Turn } from "../types";
import FactsLedger from "./FactsLedger";

export default function MemoryVault({ sid, turns, onDeleted }: { sid: string; turns: Turn[]; onDeleted: () => void }) {
  const [facts, setFacts] = useState<{ active: Fact[]; superseded: Fact[] }>({ active: [], superseded: [] });
  const [q, setQ] = useState("");
  const [results, setResults] = useState<any>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const turnsById = useMemo(() => Object.fromEntries(turns.map((t) => [t.id, t])), [turns]);

  const turnCount = turns.length;
  useEffect(() => {
    if (!sid || turnCount < 0) return;  // turnCount: refetch facts whenever turns are added
    api.facts(sid).then(setFacts).catch((e) => setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)));
  }, [sid, turnCount]);
  useEffect(() => { if (focus) document.getElementById(`turn-${focus}`)?.scrollIntoView({ block: "center" }); }, [focus]);

  if (!sid) return <div className="panel muted">Select a session.</div>;
  async function search() {
    setErr(null);
    try { setResults(await api.search(sid, q)); } catch (e) { setErr(e instanceof ApiError ? `${e.code}: ${e.message}` : String(e)); }
  }
  async function del() {
    if (!confirm("Delete this session, its raw turns, embeddings, facts and receipts? This cannot be undone.")) return;
    try { await api.deleteSession(sid); onDeleted(); } catch (e) { setErr(String(e)); }
  }
  return (
    <>
      {err && <div className="alert error">{err}</div>}
      <section className="panel">
        <h3>Facts ledger <span className="muted small">({facts.active.length} active/uncertain, {facts.superseded.length} superseded)</span></h3>
        {facts.active.length + facts.superseded.length === 0
          ? <div className="muted small">No facts yet. Facts are extracted (one metered call) when a session first exceeds the bypass size, then incrementally.</div>
          : <FactsLedger active={facts.active} superseded={facts.superseded} turnsById={turnsById} onSource={setFocus} />}
      </section>
      <section className="panel">
        <h3>Search memory</h3>
        <div className="row">
          <input dir="auto" style={{ flex: 1 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder="e.g. budget, 18456, mujhay…" onKeyDown={(e) => e.key === "Enter" && q && search()} />
          <button disabled={!q} onClick={search}>Search</button>
        </div>
        {results && (
          <div className="small" style={{ marginTop: 8 }}>
            <span className="badge">mode: {results.retrieval_mode}</span>
            {results.warnings?.map((w: string, i: number) => <div key={i} className="warn">{w}</div>)}
            {results.results.map((r: any) => (
              <div key={r.turn.id} className={`turn ${r.turn.role}`}>
                <div className="meta">#{r.turn.seq} · {r.turn.role} · rrf {r.score.toFixed(4)} · sem rank {r.semantic_rank ?? "–"} · lex rank {r.lexical_rank ?? "–"}
                  {r.cosine != null && ` · cos ${r.cosine.toFixed(3)}`}</div>
                <div className="content" dir="auto">{r.turn.content}</div>
              </div>))}
          </div>
        )}
      </section>
      <section className="panel">
        <h3>Raw turns ({turns.length}) <span className="muted small">stored verbatim; immutable except deletion</span></h3>
        <div className="scroll">
          {turns.map((t) => (
            <div key={t.id} id={`turn-${t.id}`} className={`turn ${t.role}`} style={focus === t.id ? { background: "rgba(45,212,191,.08)" } : undefined}>
              <div className="meta">#{t.seq} · {t.role} · {t.id.slice(0, 8)} · sha256 {t.content_hash.slice(0, 12)}…</div>
              <div className="content" dir="auto">{t.content}</div>
            </div>))}
        </div>
        <div className="row" style={{ marginTop: 10 }}><button className="danger" onClick={del}>Delete session</button></div>
      </section>
    </>
  );
}
