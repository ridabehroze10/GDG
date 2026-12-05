import { useEffect, useState } from "react";
import { api, errText } from "../api";
import { useApp } from "../app/AppContext";
import type { Fact } from "../types";
import { IPin, ISearch, IVault } from "../ui/icons";
import { Empty, Panel } from "../ui/viz";

function FactRow({ f, onSource }: { f: Fact; onSource: (id: string) => void }) {
  const { turnsById } = useApp();
  const v = f.value ?? {};
  return (
    <details className="disclosure glass-2 panel-sm" style={{ opacity: f.status === "superseded" ? 0.6 : 1 }}>
      <summary style={{ color: "var(--text)", fontSize: 13 }}>
        <span className="mono" style={{ color: "var(--hi)" }}>{f.key}</span>
        <span dir="auto" style={{ flex: 1 }}>{v.text}{v.amount != null && <span className="muted"> · {v.amount}{v.unit ? ` ${v.unit}` : ""}</span>}</span>
        <span className={`pill ${f.status === "active" ? "blue" : f.status === "uncertain" ? "warn" : ""}`}>{f.status}</span>
      </summary>
      <div className="stack" style={{ gap: 6, marginTop: 8, fontSize: 12.5 }}>
        <div dir="auto" className="muted">Source quote: “{f.source_quote}”</div>
        <div className="row">
          <button className="chip" onClick={() => onSource(f.source_turn_id)}>source turn #{turnsById[f.source_turn_id]?.seq ?? f.source_turn_id.slice(0, 6)}</button>
          {v.polarity && <span className="pill">{v.polarity}</span>}
          {v.operator && <span className="pill">{v.operator}</span>}
          {f.superseded_by_id && <span className="pill">superseded by a newer statement</span>}
        </div>
        {f.ambiguity && <div className="warn">{f.ambiguity}</div>}
      </div>
    </details>
  );
}

export default function Vault() {
  const { sid, turns, conn, lastChat, setView } = useApp();
  const [facts, setFacts] = useState<{ active: Fact[]; superseded: Fact[] } | null>(null);
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | "retrieved" | "paged">("all");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!sid || conn !== "connected") return;
    let alive = true;
    api.facts(sid).then((f) => alive && setFacts(f)).catch((e) => alive && setErr(errText(e)));
    return () => { alive = false; };
  // oxlint-disable-next-line react/exhaustive-effect-dependencies -- turns.length is a deliberate refetch trigger (new turns may add facts)
  }, [sid, conn, turns.length]);
  useEffect(() => { if (focus) document.getElementById(`turn-${focus}`)?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [focus]);

  if (conn !== "connected" || !sid) return <Panel><Empty icon={<IVault size={22} />}>{conn !== "connected" ? "Connect in Settings to open the vault." : "Select or create a session."}<br />
    <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={() => setView(conn !== "connected" ? "settings" : "chat")}>{conn !== "connected" ? "Settings" : "Chat"}</button></Empty></Panel>;

  const ctx = lastChat?.session_id === sid ? lastChat.context : null;
  const retrieved = new Set(ctx?.retrieved_ids ?? []), paged = new Set(ctx?.paged_out_ids ?? []), recent = new Set(ctx?.recent_ids ?? []);
  const shown = turns.filter((t) => filter === "all" || (filter === "retrieved" ? retrieved.has(t.id) : paged.has(t.id)));

  async function search() {
    setErr(null);
    try { setRes(await api.search(sid, q)); } catch (e) { setErr(errText(e)); }
  }

  return (
    <>
      {err && <div className="notice error">{err}</div>}
      <div className="grid-2">
        <Panel title="Pinned facts" icon={<IPin />} right={facts && <span className="tiny">{facts.active.length} active · {facts.superseded.length} superseded</span>}>
          {!facts ? <Empty>Loading…</Empty> : facts.active.length + facts.superseded.length === 0
            ? <Empty>No facts yet. Facts are extracted once a session exceeds the short-history threshold.</Empty>
            : <div className="stack" style={{ gap: 8 }}>{[...facts.active, ...facts.superseded].map((f) => <FactRow key={f.id} f={f} onSource={(id) => { setFilter("all"); setFocus(id); }} />)}</div>}
        </Panel>
        <Panel title="Search memory" icon={<ISearch />} right={res && <span className="pill">{res.retrieval_mode}</span>}>
          <div className="row" style={{ flexWrap: "nowrap" }}>
            <input className="field" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && q && search()} placeholder="budget, 18456, mujhay…" aria-label="Search memory" />
            <button className="btn" disabled={!q} onClick={search}>Search</button>
          </div>
          <div className="tiny" style={{ marginTop: 6 }}>Hybrid lexical + semantic search over this session only. Semantic search makes one small embedding call.</div>
          {res && <div className="stack scroll" style={{ gap: 8, marginTop: 10, maxHeight: 360 }}>
            {res.warnings?.map((w: string, i: number) => <div key={i} className="tiny warn">{w}</div>)}
            {res.results.length === 0 && <Empty>No matches.</Empty>}
            {res.results.map((r: any) => (
              <button key={r.turn.id} className="turn" style={{ textAlign: "left", cursor: "pointer", color: "inherit" }} onClick={() => { setFilter("all"); setFocus(r.turn.id); }}>
                <div className="meta"><span>#{r.turn.seq}</span><span>{r.turn.role}</span>{r.cosine != null && <span>cos {r.cosine.toFixed(2)}</span>}<span>rank {r.semantic_rank ?? "–"}/{r.lexical_rank ?? "–"}</span></div>
                <div className="turn-text" dir="auto" style={{ fontSize: 12.5 }}>{r.turn.content}</div>
              </button>))}
          </div>}
        </Panel>
      </div>
      <Panel title={`Original conversation · ${turns.length} turns`} icon={<IVault />} right={
        <div className="seg" role="group" aria-label="Filter turns">
          {(["all", "retrieved", "paged"] as const).map((f) => <button key={f} aria-pressed={filter === f} disabled={f !== "all" && !ctx} onClick={() => setFilter(f)}>
            {f === "all" ? "All" : f === "retrieved" ? `Retrieved ${ctx ? retrieved.size : ""}` : `Paged ${ctx ? paged.size : ""}`}</button>)}
        </div>}>
        <div className="tiny" style={{ marginBottom: 10 }}>Stored verbatim with a SHA-256 hash; immutable except session deletion. {ctx ? "Labels reflect your latest optimized request." : "Send a chat to see which turns were sent, retrieved or paged."}</div>
        <div className="scroll">
          {shown.length === 0 && <Empty>No turns in this filter.</Empty>}
          {shown.map((t) => (
            <div key={t.id} id={`turn-${t.id}`} className={`turn ${focus === t.id ? "focus" : ""}`}>
              <div className="meta"><span>#{t.seq}</span><span>{t.role}</span><span>sha256 {t.content_hash.slice(0, 10)}…</span>
                {recent.has(t.id) && <span className="chip recent">active window</span>}
                {retrieved.has(t.id) && <span className="chip retrieved">retrieved</span>}
                {paged.has(t.id) && <span className="chip paged">paged to vault</span>}</div>
              <div className="turn-text" dir="auto">{t.content}</div>
            </div>))}
        </div>
      </Panel>
    </>
  );
}
