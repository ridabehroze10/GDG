import { useState } from "react";
import type { ContextInfo, Turn } from "../types";

export default function ContextInspector({ ctx, turnsById }: { ctx: ContextInfo; turnsById: Record<string, Turn> }) {
  const [open, setOpen] = useState<string | null>(null);
  const chips = (ids: string[], cls: string) =>
    ids.length ? ids.map((id) => (
      <span key={id} className={`idchip ${cls}`} onClick={() => setOpen(open === id ? null : id)} title="Show raw source">
        {turnsById[id] ? `#${turnsById[id].seq}` : id.slice(0, 8)}
      </span>
    )) : <span className="muted small">none</span>;
  const t = open ? turnsById[open] : null;
  return (
    <div className="small">
      <div className="row">
        <span className="badge">retrieval: {ctx.retrieval_mode}</span>
        {ctx.bypassed && <span className="badge warn" title={ctx.bypass_reason ?? ""}>bypassed (short history)</span>}
        <span className="muted">prompt estimate (heuristic): <span className="num">{ctx.assembled_input_estimate ?? "n/a"}</span>
          {" "}vs full-history estimate <span className="num">{ctx.full_input_estimate ?? "n/a"}</span></span>
      </div>
      <div><b>Recent window</b> {chips(ctx.recent_ids, "recent")}</div>
      <div><b className="teal">Retrieved older turns</b> {chips(ctx.retrieved_ids, "retrieved")}</div>
      <div><b>Pinned facts</b> <span className="num">{ctx.pinned_fact_ids.length}</span></div>
      <div><b>Paged out (still stored)</b> {chips(ctx.paged_out_ids, "paged")}</div>
      {open && (
        <div className="turn" style={{ marginTop: 8 }}>
          {t ? (<>
            <div className="meta">#{t.seq} · {t.role} · {t.id.slice(0, 8)} · sha256 {t.content_hash.slice(0, 12)}…</div>
            <div className="content" dir="auto">{t.content}</div>
          </>) : <span className="muted">Turn {open.slice(0, 8)} not loaded in this view (refresh Memory).</span>}
        </div>
      )}
    </div>
  );
}
