// MV3 service worker: only wires the toolbar to the side panel. No network calls, no inference.
chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: false }).catch(() => undefined);
});
