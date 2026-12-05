// Compact 400px extension popup: measured savings at a glance + entry to the side panel. No inference is triggered.
import { AppProvider, connLabel, useApp } from "./app/AppContext";
import { LogoMark } from "./ui/Logo";
import { IExternal, IPin, IProof, IVault } from "./ui/icons";
import { Allocation, CompareBars, MeasuredTag, Panel, Skeleton, Sparkline, fmtCostChange, fmtInt, fmtPct, signClass } from "./ui/viz";
import { isExtension } from "./lib/platform";

// Resolve the window id up front so sidePanel.open() runs synchronously inside the click's user gesture.
let windowId: number | undefined;
if (isExtension) chrome.windows.getCurrent().then((w) => { windowId = w.id; }).catch(() => undefined);

function openSidePanel() {
  if (isExtension && chrome.sidePanel?.open && windowId != null) {
    chrome.sidePanel.open({ windowId }).then(() => window.close()).catch(() => undefined);
  } else {
    window.open("sidepanel.html", "_blank", "noopener");
  }
}

function PopupBody() {
  const { conn, health, evidence: ev, turns, lastChat } = useApp();
  const label = connLabel(conn, health?.provider.live_enabled);
  const incl = ev?.savings.cold_start_including_all_prep, excl = ev?.savings.cold_start_excluding_prep;
  const cases = ev?.cases.filter((c) => c.net_pct_incl_prep != null && c.kind === "cold_start" && c.category !== "fault_injection") ?? [];
  const o = ev?.per_arm.optimized;
  return (
    <div className="popup">
      <header className="between">
        <div className="brand"><LogoMark size={26} /><span>TokenEquity</span></div>
        <span className="pill"><span className={`dot ${label.dot}`} />{label.text}</span>
      </header>

      <Panel>
        {!ev || !incl || !excl ? <div className="stack"><Skeleton h={12} w="40%" /><Skeleton h={34} w="50%" /><Skeleton h={50} /></div> : (
          <div className="stack" style={{ gap: 12 }}>
            <div className="between"><span className="eyebrow">Net token savings</span><MeasuredTag ev={ev} /></div>
            <div className="row" style={{ alignItems: "baseline", gap: 14 }}>
              <span className={`metric metric-xl ${signClass(incl.weighted_pct)}`} style={{ fontSize: 40 }}>{fmtPct(incl.weighted_pct)}</span>
              <span className="tiny">{fmtInt(incl.net_saved)} tokens saved<br />all overhead included</span>
            </div>
            <Sparkline title="Per-case net savings" height={44} values={cases.map((c) => c.net_pct_incl_prep as number)} labels={cases.map((c) => c.id)} />
            <CompareBars baseline={incl.sum_baseline ?? 0} optimized={incl.sum_optimized ?? 0} overhead={(incl.sum_optimized ?? 0) - (excl.sum_optimized ?? 0)} />
          </div>)}
      </Panel>

      <div className="stat-row" style={{ gridTemplateColumns: "1fr 1fr 1fr" }}>
        <div className="glass-2 stat"><div className="tiny row" style={{ gap: 4 }}><IProof size={12} />Quality</div>
          <div className="metric">{o ? `${o.task_pass_final}/${o.cases}` : "—"}</div><div className="tiny">tasks passed</div></div>
        <div className="glass-2 stat"><div className="tiny row" style={{ gap: 4 }}><IVault size={12} />Vault</div>
          <div className="metric">{conn === "connected" ? turns.length : "—"}</div><div className="tiny">turns stored</div></div>
        <div className="glass-2 stat"><div className="tiny row" style={{ gap: 4 }}><IPin size={12} />Pinned</div>
          <div className="metric">{lastChat ? lastChat.context.pinned_fact_ids.length : "—"}</div><div className="tiny">facts in context</div></div>
      </div>

      {lastChat && !lastChat.context.bypassed && (
        <div className="glass-2 panel-sm">
          <div className="between" style={{ marginBottom: 8 }}><span className="eyebrow">Last request</span><span className="tiny">retrieval {lastChat.context.retrieval_mode}</span></div>
          <Allocation recent={lastChat.context.recent_ids.length} retrieved={lastChat.context.retrieved_ids.length} paged={lastChat.context.paged_out_ids.length} />
        </div>)}

      {ev && <div className="tiny">Estimated cost: each answer <b className={signClass(ev.cost_breakdown?.cold_start?.answer_only_pct)}>{fmtCostChange(ev.cost_breakdown?.cold_start?.answer_only_pct)}</b>, but the first question incl. one-time setup is <b className={signClass(ev.cost.cold_start.net_pct)}>{fmtCostChange(ev.cost.cold_start.net_pct)}</b>. Details in Proof.</div>}

      <button className="btn btn-primary btn-block" onClick={openSidePanel}>Open Side Panel <IExternal size={15} /></button>
      <footer className="between tiny"><span>{health?.provider.model ?? "Gemini via Vertex AI"}</span><span>{conn === "connected" ? "key active" : "no key"}</span></footer>
    </div>
  );
}

export default function Popup() {
  return <AppProvider><PopupBody /></AppProvider>;
}
