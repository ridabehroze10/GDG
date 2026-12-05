export const FPS = 60, W = 1920, H = 1080, TOTAL = 90 * FPS;
export const C = {
  bg0: "#050B18", bg1: "#081222", glass: "rgba(17,36,65,0.72)", glassSolid: "#112441", royal: "#1D4ED8", blue: "#3B82F6",
  blue2: "#60A5FA", ice: "#93C5FD", text: "#F1F5FF", text2: "#94A3B8", muted: "#64748B", border: "rgba(147,197,253,0.18)",
  borderStrong: "rgba(147,197,253,0.32)", good: "#34D399", warn: "#FBBF24", bad: "#F87171", slate: "#475569",
};
export const SANS = `"Geist Variable", "Inter", system-ui, sans-serif`;
export const MONO = `"Geist Mono Variable", ui-monospace, monospace`;
export const URDU = `"Noto Nastaliq Urdu", "Noto Naskh Arabic", "Noto Sans Arabic", ${SANS}`;
// Browser layout (css px == video px)
export const TAB_H = 44, TOOL_H = 48, TOP = TAB_H + TOOL_H;
export const PANEL_W = 560, PANEL_HEAD = 40, PANEL_X = W - PANEL_W, PANEL_Y = TOP + PANEL_HEAD;
export const ICON = { x: 1797, y: TAB_H + TOOL_H / 2 };      // TokenEquity toolbar icon centre
export const POPUP = { x: ICON.x + 18 - 400, y: TOP + 6 };   // popup anchored under the icon
