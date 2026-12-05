import { useApp, connLabel, AppProvider, type View } from "./app/AppContext";
import { Brand } from "./ui/Logo";
import { IChat, IOverview, IProof, IRefresh, ISettings, IVault } from "./ui/icons";
import Overview from "./views/Overview";
import Chat from "./views/Chat";
import Vault from "./views/Vault";
import Proof from "./views/Proof";
import Settings from "./views/Settings";
import { surface } from "./lib/platform";

const NAV: { id: View; label: string; icon: typeof IOverview }[] = [
  { id: "overview", label: "Overview", icon: IOverview },
  { id: "chat", label: "Chat", icon: IChat },
  { id: "vault", label: "Memory Vault", icon: IVault },
  { id: "proof", label: "Proof", icon: IProof },
  { id: "settings", label: "Settings", icon: ISettings },
];

function Shell() {
  const { view, setView, conn, health, sessions, sid, setSid, reconnect, error, setError } = useApp();
  const label = connLabel(conn, health?.provider.live_enabled);
  return (
    <div className={`shell surface-${surface}`}>
      <header className="topbar">
        <Brand sub={surface === "web"} />
        <div className="spacer" />
        {conn === "connected" && sessions.length > 0 && (
          <select className="select" style={{ maxWidth: 220, height: 32 }} value={sid} onChange={(e) => setSid(e.target.value)} aria-label="Active session">
            {sessions.map((s) => <option key={s.session_id} value={s.session_id}>{s.title || "Untitled"}</option>)}
          </select>
        )}
        <button className="pill" style={{ cursor: "pointer" }} onClick={() => (conn === "connected" ? reconnect() : setView("settings"))}
          aria-label={`Gateway status: ${label.text}`} data-tip={health?.provider.model ? `Gemini via Vertex AI · ${health.provider.model}` : undefined}>
          <span className={`dot ${label.dot}`} />{label.text}
        </button>
      </header>
      <nav className="nav" aria-label="Views">
        {NAV.map((n) => (
          <button key={n.id} aria-current={view === n.id ? "page" : undefined} onClick={() => setView(n.id)}>
            <n.icon /><span className="lbl">{n.label}</span>
          </button>))}
      </nav>
      <main className="content" key={view}>
        {(conn === "needs_key" || conn === "invalid_key") && view !== "settings" && (
          <div className="notice info between fade-in">
            <span>{conn === "invalid_key" ? "The saved API key was rejected." : "Add your app API key to use chat, memory and receipts. Measured evidence is shown without a key."}</span>
            <button className="btn btn-sm" onClick={() => setView("settings")}>Add key</button>
          </div>)}
        {conn === "disconnected" && (
          <div className="notice error between"><span>Gateway unreachable. Measured evidence is still shown; live features are paused.</span>
            <button className="btn btn-sm" onClick={reconnect}><IRefresh size={14} />Retry</button></div>)}
        {error && <div className="notice error between"><span>{error}</span><button className="btn btn-sm btn-ghost" onClick={() => setError(null)}>Dismiss</button></div>}
        {view === "overview" && <Overview />}
        {view === "chat" && <Chat />}
        {view === "vault" && <Vault />}
        {view === "proof" && <Proof />}
        {view === "settings" && <Settings />}
      </main>
    </div>
  );
}

export default function App() {
  return <AppProvider><Shell /></AppProvider>;
}
