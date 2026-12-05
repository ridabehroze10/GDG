import type { Fact, Turn } from "../types";

export default function FactsLedger({ active, superseded, turnsById, onSource }:
  { active: Fact[]; superseded: Fact[]; turnsById: Record<string, Turn>; onSource: (id: string) => void }) {
  const row = (f: Fact) => (
    <tr key={f.id}>
      <td className="mono">{f.key}</td>
      <td dir="auto">{f.value?.text}{f.value?.amount != null && <span className="muted"> ({f.value.amount}{f.value.unit ? " " + f.value.unit : ""}{f.value.operator ? ", " + f.value.operator : ""})</span>}</td>
      <td>{f.value?.polarity}</td>
      <td><span className={`badge ${f.status === "active" ? "teal" : f.status === "uncertain" ? "warn" : ""}`}>{f.status}</span>
        {f.ambiguity && <div className="warn small">{f.ambiguity}</div>}</td>
      <td dir="auto" className="small">“{f.source_quote}” <span className="idchip" onClick={() => onSource(f.source_turn_id)}>
        {turnsById[f.source_turn_id] ? `#${turnsById[f.source_turn_id].seq}` : f.source_turn_id.slice(0, 8)}</span></td>
    </tr>
  );
  return (
    <table>
      <thead><tr><th>key</th><th>value</th><th>polarity</th><th>status</th><th>source (verbatim)</th></tr></thead>
      <tbody>{active.map(row)}{superseded.map(row)}</tbody>
    </table>
  );
}
