// Runtime surface + storage abstraction shared by the web app, the Chrome side panel and the popup.
// Secrets policy: the app API key is never bundled. It is kept in memory unless the user opts in to
// "Remember on this device" (web: localStorage; extension: chrome.storage.local, isolated to the extension).

export const DEFAULT_GATEWAY = "https://tokenequity-986323853135.asia-south1.run.app";

export type Surface = "web" | "sidepanel" | "popup";
export const isExtension = typeof chrome !== "undefined" && !!chrome.runtime?.id;
export const surface: Surface = (document.documentElement.dataset.surface as Surface) || "web";

type Store = { get(k: string): Promise<string | null>; set(k: string, v: string): Promise<void>; del(k: string): Promise<void> };

const webLocal: Store = {
  async get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  async set(k, v) { try { localStorage.setItem(k, v); } catch { /* storage unavailable */ } },
  async del(k) { try { localStorage.removeItem(k); } catch { /* storage unavailable */ } },
};
const webSession: Store = {
  async get(k) { try { return sessionStorage.getItem(k); } catch { return null; } },
  async set(k, v) { try { sessionStorage.setItem(k, v); } catch { /* storage unavailable */ } },
  async del(k) { try { sessionStorage.removeItem(k); } catch { /* storage unavailable */ } },
};
function chromeStore(area: "local" | "session"): Store {
  return {
    async get(k) { const r = await chrome.storage[area].get(k); return (r?.[k] as string) ?? null; },
    async set(k, v) { await chrome.storage[area].set({ [k]: v }); },
    async del(k) { await chrome.storage[area].remove(k); },
  };
}
/** Durable store (preferences, opt-in key). */
export const durable: Store = isExtension ? chromeStore("local") : webLocal;
/** Ephemeral store (cleared when the browser session ends). Used for the key when "remember" is off in the extension,
 *  and for sharing the latest context snapshot between side panel and popup. */
export const ephemeral: Store = isExtension ? chromeStore("session") : webSession;

const K_KEY = "te.apiKey", K_REMEMBER = "te.rememberKey", K_GATEWAY = "te.gateway", K_PREFS = "te.prefs";

export interface Prefs { mode: "efficient" | "balanced" | "strict" | "full"; reduceTransparency: boolean; reduceMotion: boolean }
export const defaultPrefs: Prefs = { mode: "balanced", reduceTransparency: false, reduceMotion: false };

export async function loadPrefs(): Promise<Prefs> {
  try { return { ...defaultPrefs, ...JSON.parse((await durable.get(K_PREFS)) || "{}") }; } catch { return defaultPrefs; }
}
export async function savePrefs(p: Prefs) { await durable.set(K_PREFS, JSON.stringify(p)); }

export async function loadKey(): Promise<{ key: string; remember: boolean }> {
  const remember = (await durable.get(K_REMEMBER)) === "1";
  const key = (remember ? await durable.get(K_KEY) : isExtension ? await ephemeral.get(K_KEY) : null) || "";
  return { key, remember };
}
export async function saveKey(key: string, remember: boolean) {
  await durable.set(K_REMEMBER, remember ? "1" : "0");
  if (remember) { await durable.set(K_KEY, key); await ephemeral.del(K_KEY); }
  else { await durable.del(K_KEY); if (isExtension) await ephemeral.set(K_KEY, key); }
}
export async function forgetKey() { await durable.del(K_KEY); await ephemeral.del(K_KEY); await durable.set(K_REMEMBER, "0"); }

/** Web app talks to its own origin; the extension talks to the configured gateway. */
export async function loadGateway(): Promise<string> {
  if (!isExtension) return "";
  return ((await durable.get(K_GATEWAY)) || DEFAULT_GATEWAY).replace(/\/+$/, "");
}
export async function saveGateway(url: string): Promise<boolean> {
  const clean = url.trim().replace(/\/+$/, "");
  const u = new URL(clean);
  if (u.protocol !== "https:" && !["127.0.0.1", "localhost"].includes(u.hostname)) throw new Error("Gateway must use HTTPS.");
  if (isExtension && clean !== DEFAULT_GATEWAY) {
    const ok = await chrome.permissions.request({ origins: [`${u.origin}/*`] });
    if (!ok) return false;
  }
  await durable.set(K_GATEWAY, clean);
  return true;
}

export const evidenceUrl = () => new URL("evidence.json", document.baseURI).toString();
