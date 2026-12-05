// Thin sapphire visualizations. Slate = baseline, luminous blue = optimized. Every chart has a text equivalent.
import type { ReactNode } from "react";

export const fmtInt = (v: number | null | undefined) => (v == null ? "—" : Math.round(v).toLocaleString("en-US"));
export const fmtPct = (v: number | null | undefined, digits = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(digits)}%`);
export const fmtUsd = (v: number | null | undefined, digits = 4) => (v == null ? "—" : `${v < 0 ? "−" : ""}$${Math.abs(v).toFixed(digits)}`);
/** Cost change in words: positive = cheaper, negative = more expensive. Avoids a bare "-70%" being misread as a saving. */
export const fmtCostChange = (v: number | null | undefined, digits = 1) =>
  v == null ? "—" : v >= 0 ? `${v.toFixed(digits)}% cheaper` : `${Math.abs(v).toFixed(digits)}% more`;
export const signClass = (v: number | null | undefined) => (v == null ? "muted" : v > 0 ? "pos" : v < 0 ? "neg" : "muted");

/** Sparkline over measured values (e.g. per-case net %), with a dashed zero line so negative results stay visible. */
export function Sparkline({ values, labels, height = 64, title }: { values: number[]; labels?: string[]; height?: number; title: string }) {
  if (values.length < 2) return <div className="tiny">Not enough measured points.</div>;
  const w = 300, pad = 4;
  const lo = Math.min(0, ...values), hi = Math.max(0, ...values);
  const span = hi - lo || 1;
  const x = (i: number) => pad + (i * (w - 2 * pad)) / (values.length - 1);
  const y = (v: number) => pad + ((hi - v) * (height - 2 * pad)) / span;
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const area = `${d} L${x(values.length - 1)},${y(0)} L${x(0)},${y(0)} Z`;
  const desc = values.map((v, i) => `${labels?.[i] ?? i + 1}: ${v.toFixed(1)}%`).join(", ");
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" role="img" aria-label={`${title}. ${desc}`}>
      <title>{title}</title>
      <defs>
        <linearGradient id="spark-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#3B82F6" stopOpacity=".28" /><stop offset="1" stopColor="#3B82F6" stopOpacity="0" /></linearGradient>
      </defs>
      <line x1={pad} x2={w - pad} y1={y(0)} y2={y(0)} stroke="rgba(147,197,253,.28)" strokeDasharray="3 4" vectorEffect="non-scaling-stroke" />
      <path d={area} fill="url(#spark-fill)" />
      <path d={d} fill="none" stroke="#60A5FA" strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
      {values.map((v, i) => (
        <circle key={i} cx={x(i)} cy={y(v)} r="2.2" fill={v < 0 ? "#FBBF24" : "#93C5FD"} vectorEffect="non-scaling-stroke">
          <title>{`${labels?.[i] ?? i + 1}: ${v.toFixed(1)}%`}</title>
        </circle>
      ))}
    </svg>
  );
}

/** Baseline vs optimized comparison with the optimization overhead shown as a hatched segment. */
export function CompareBars({ baseline, optimized, overhead, unit = "tokens" }:
  { baseline: number; optimized: number; overhead?: number; unit?: string }) {
  const max = Math.max(baseline, optimized, 1);
  const core = Math.max(0, optimized - (overhead ?? 0));
  return (
    <div className="stack" style={{ gap: 12 }}>
      <div>
        <div className="between label"><span>Full-context baseline</span><span className="num">{fmtInt(baseline)} {unit}</span></div>
        <div className="bar" style={{ marginTop: 6 }}><span className="base" style={{ width: `${(baseline / max) * 100}%` }} /></div>
      </div>
      <div>
        <div className="between label"><span>TokenEquity, all overhead included</span><span className="num">{fmtInt(optimized)} {unit}</span></div>
        <div className="bar" style={{ marginTop: 6 }}>
          <span className="opt" style={{ width: `${(core / max) * 100}%` }} />
          {overhead ? <span className="ovh" style={{ left: `${(core / max) * 100}%`, width: `${(overhead / max) * 100}%`, borderRadius: 0 }} /> : null}
        </div>
        {overhead ? <div className="legend" style={{ marginTop: 6 }}>
          <span><i style={{ background: "linear-gradient(90deg,#1D4ED8,#60A5FA)" }} />answer generation {fmtInt(core)}</span>
          <span><i style={{ background: "repeating-linear-gradient(135deg,rgba(147,197,253,.7) 0 2px,rgba(147,197,253,.25) 2px 4px)" }} />one-time fact extraction {fmtInt(overhead)}</span>
        </div> : null}
      </div>
    </div>
  );
}

/** Mutually exclusive context allocation: recent window, retrieved older turns, paged out (vault only). */
export function Allocation({ recent, retrieved, paged, pinned }: { recent: number; retrieved: number; paged: number; pinned?: number }) {
  const total = recent + retrieved + paged;
  if (!total) return <div className="tiny">No allocation yet.</div>;
  const seg = (n: number, cls: string, label: string) => n > 0 && <span className={cls} style={{ flexGrow: n }} title={`${label}: ${n}`} />;
  return (
    <div className="stack" style={{ gap: 8 }}>
      <div className="alloc" role="img" aria-label={`Context allocation: ${recent} recent turns sent, ${retrieved} older turns retrieved and sent, ${paged} turns kept in the vault only`}>
        {seg(recent, "a-recent", "Active window")}{seg(retrieved, "a-retrieved", "Retrieved")}{seg(paged, "a-paged", "Paged to vault")}
      </div>
      <div className="legend">
        <span><i style={{ background: "#3B82F6" }} />Active window <b className="num">{recent}</b></span>
        <span><i style={{ background: "#93C5FD" }} />Retrieved <b className="num">{retrieved}</b></span>
        <span><i style={{ background: "#475569" }} />Paged to vault <b className="num">{paged}</b></span>
        {pinned != null && <span>Pinned facts <b className="num">{pinned}</b></span>}
      </div>
    </div>
  );
}

export function Diverge({ value, max = 100 }: { value: number | null; max?: number }) {
  if (value == null) return <span className="tiny">unknown</span>;
  const w = Math.min(Math.abs(value), max) / max * 50;
  return (
    <span className="diverge" role="img" aria-label={`${value.toFixed(1)}%`}>
      <span style={value >= 0 ? { left: "50%", width: `${w}%`, background: "linear-gradient(90deg,#3B82F6,#93C5FD)" }
        : { right: "50%", width: `${w}%`, background: "#FBBF24" }} />
    </span>
  );
}

/** Full context vs TokenEquity cost, with the one-time setup shown as its own segments. */
export function CostBars({ b }: { b: { full_usd: number; answer_only_usd: number; fact_extraction_usd: number; history_embedding_usd: number; total_usd: number } }) {
  const max = Math.max(b.full_usd, b.total_usd, 1e-9);
  const pc = (v: number) => `${(v / max) * 100}%`;
  return (
    <div className="stack" style={{ gap: 12 }}>
      <div>
        <div className="between label"><span>Full context</span><span className="num">{fmtUsd(b.full_usd)}</span></div>
        <div className="bar" style={{ marginTop: 6 }}><span className="base" style={{ width: pc(b.full_usd) }} /></div>
      </div>
      <div>
        <div className="between label"><span>TokenEquity, setup included</span><span className="num">{fmtUsd(b.total_usd)}</span></div>
        <div className="bar" style={{ marginTop: 6 }}>
          <span className="opt" style={{ width: pc(b.answer_only_usd), borderRadius: 0 }} />
          <span className="ovh" style={{ left: pc(b.answer_only_usd), width: pc(b.fact_extraction_usd), borderRadius: 0 }} />
          <span style={{ left: pc(b.answer_only_usd + b.fact_extraction_usd), width: pc(b.history_embedding_usd), background: "rgba(251,191,36,.55)", borderRadius: 0 }} />
        </div>
        <div className="legend" style={{ marginTop: 6 }}>
          <span><i style={{ background: "linear-gradient(90deg,#1D4ED8,#60A5FA)" }} />answers {fmtUsd(b.answer_only_usd)}</span>
          <span><i style={{ background: "repeating-linear-gradient(135deg,rgba(147,197,253,.7) 0 2px,rgba(147,197,253,.25) 2px 4px)" }} />fact extraction {fmtUsd(b.fact_extraction_usd)}</span>
          <span><i style={{ background: "rgba(251,191,36,.55)" }} />embedding history {fmtUsd(b.history_embedding_usd)}</span>
        </div>
      </div>
    </div>
  );
}

export function Panel({ title, icon, right, children, className = "", tight }: { title?: ReactNode; icon?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; tight?: boolean }) {
  return (
    <section className={`glass ${tight ? "panel-sm" : "panel"} ${className}`}>
      {(title || right) && <div className="panel-head"><h2 className="panel-title">{icon}{title}</h2>{right}</div>}
      {children}
    </section>
  );
}

export function Skeleton({ h = 14, w = "100%" }: { h?: number; w?: number | string }) {
  return <div className="skeleton" style={{ height: h, width: w }} aria-hidden="true" />;
}

export function Empty({ icon, children }: { icon?: ReactNode; children: ReactNode }) {
  return <div className="empty">{icon}<div>{children}</div></div>;
}

export function MeasuredTag({ ev }: { ev: { exported_at: string; exported_from_commit: string; case_count: number } }) {
  return (
    <span className="tag-measured" data-tip={`Live Vertex AI runs on the release candidate. Exported ${ev.exported_at.slice(0, 10)} from commit ${ev.exported_from_commit}.`} tabIndex={0}>
      <span className="dot blue" /> <b>Measured</b> · {ev.case_count} live cases
    </span>
  );
}
