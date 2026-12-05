# UI verification — Midnight Blue Liquid Glass redesign

Spec: `TokenEquity_Midnight_Blue_UI_Prompt.md`. Verified 2026-12-05 with headless Chrome (CDP) against the local gateway
(live inference disabled, so no paid calls). Screenshots in `reports/ui/`; machine checks in `reports/ui/checks.json`.

## Surfaces delivered
| Surface | Entry | Build |
|---|---|---|
| Web app (served by the gateway / Cloud Run) | `index.html` → `src/main.tsx` | `npm run build` → `dist/` |
| Chrome MV3 popup (400px) | `popup.html` → `src/entries/popup.tsx` | `npm run build:extension` → `dist-extension/` |
| Chrome MV3 side panel (320–700px) | `sidepanel.html` → `src/main.tsx` | same |
| MV3 service worker | `src/entries/background.ts` | same |

Views: Overview · Chat · Memory Vault · Proof · Settings.

## Checks
| Check | Result | Evidence |
|---|---|---|
| Lint (oxlint, deny warnings) | PASS | `npm run lint` |
| Type-check + web build + extension build | PASS | `npm run build`, `npm run build:extension` |
| Backend tests incl. SEC05 (no innerHTML) | PASS 77/77 | `pytest` |
| No horizontal overflow at 320px side panel | PASS (0px) | checks.json `sidepanel320Overflow` |
| Popup width | 400px | checks.json |
| Popup triggers no paid inference | PASS: only GET /health, /api/sessions, /api/memory, evidence.json; 0 non-GET requests | checks.json `popupRequests` |
| prefers-reduced-motion honoured | PASS (transitions 0.001s) | checks.json |
| RTL / Urdu input (`dir=auto`, Nastaliq font stack) | PASS | `web-chat-rtl-1440.png` |
| API key never rendered into the DOM | PASS | checks.json `keyInDom: false` |
| Keyboard focus visible | PASS (focus ring via border + 3px box-shadow on fields; 2px outline on buttons) | checks.json |
| backdrop-filter fallback | `@supports not` → opaque panels; "Reduce transparency" toggle | `sidepanel-400-settings-opaque.png` |
| Metrics are measured, not fabricated | All numbers come from `public/evidence.json` (exported by `scripts/export_ui_evidence.py` from `benchmarks/results/case_results.json`) or live gateway responses; unknown values render "—"/"unknown" | Overview, Proof |
| Negative results visible | Cost −70.6%, 8 negative per-case results, warm −52.6% shown in amber | `web-proof-1440.png` |

## Security / permission notes
- Manifest permissions: `sidePanel`, `storage` only. Host permission: the Cloud Run gateway only; other hosts are optional and requested at runtime when the user changes the gateway.
- Extension CSP: `script-src 'self'; object-src 'self'`.
- The app API key is never bundled. It is held in memory, or persisted only if the user ticks "Remember on this device" (web: localStorage; extension: `chrome.storage.local`). "Forget key" clears it.
- The popup snapshot shared via session storage holds context IDs and usage only, never message or answer text.

## Known limitations
- Screenshots were taken with live inference disabled locally, so the per-response receipts/allocation panel in Chat is shown only in its empty state; it renders after a real `/api/chat` response.
- The extension was verified as built pages served over HTTP plus manifest review; it was not loaded into a signed-in Chrome profile (`chrome.sidePanel.open` path untested in automation).
- Quality numbers are deterministic checks on 14 curated cases, not proof of equivalence.

## Deployment (2026-12-05, owner-approved)
- Revision `tokenequity-ui-25361a9` serving 100% at https://tokenequity-986323853135.asia-south1.run.app (built from commit 25361a9; gate rerun 60a9567: all automated gates PASS).
- Existing service config preserved: public invoker (allUsers), APP_MAX_GENERATION_CALLS=250, budget $2.75, API key from Secret Manager.
- Post-deploy checks: /health ok (Firestore ok, live enabled); /api/sessions → 401 without key, 200 with key; /evidence.json 200; `reports/ui/live-public-1440.png`.
