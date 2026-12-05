# TokenEquity — Midnight Blue Liquid Glass UI

## Master prompt for Google Antigravity

Act as a world-class UI/UX designer and senior frontend engineer. Redesign the existing TokenEquity Chrome browser extension using the supplied glassmorphism mockup as the primary visual reference, replacing its emerald accents with midnight sapphire and icy blue. Inspect the existing implementation before editing. This is a frontend redesign, not a backend rewrite.

## 1. Design direction

Create a premium, futuristic dark-blue glassmorphism interface inspired by Apple's Liquid Glass design language, with the sophistication of a high-end financial analytics and AI infrastructure product. Make it modern, luxurious, translucent, dimensional, minimal and professionally engineered. Preserve the reference layout and visual hierarchy. Avoid gaming-dashboard aesthetics.

## 2. Color palette

| Token | Value |
|---|---|
| Primary background | `#050B18` |
| Secondary background | `#081222` |
| Glass surface | `rgba(17, 36, 65, 0.55)` |
| Elevated glass | `rgba(29, 54, 92, 0.40)` |
| Primary accent | `#3B82F6` |
| Secondary accent | `#60A5FA` |
| Highlight | `#93C5FD` |
| Deep sapphire | `#1D4ED8` |
| Primary text | `#F1F5FF` |
| Secondary text | `#94A3B8` |
| Muted text | `#64748B` |
| Glass border | `rgba(147, 197, 253, 0.18)` |
| Success | `#34D399` |
| Warning | `#FBBF24` |
| Error | `#F87171` |

Blue is the dominant brand color. Green is reserved for meaningful success indicators. Verify contrast, especially muted labels over translucent surfaces.

## 3. Premium glassmorphism

- Backdrop blur between 16px and 28px.
- Semi-transparent midnight-blue surfaces and subtle blue ambient lighting.
- Thin translucent borders, soft directional edge reflections and restrained inner highlights.
- Diffused shadows for depth, subtle radial background gradients and 12–18px corner radii.
- Make glass resemble smoked sapphire crystal rather than transparent plastic.
- Reserve lighting effects for primary actions, selected states and important metrics. Avoid intense neon glows.
- Provide a readable opaque fallback where backdrop filters are unavailable. Browser extension glass effects should use the extension's own layered background, not assume access to the underlying webpage.

## 4. Typography

Use Geist or Inter for interface typography and Geist Mono for numerical and technical information. Bundle fonts locally if used. Use precise hierarchy, medium and semibold headings, elegant numerical metrics, tabular numerals and readable secondary labels. Maintain consistent spacing and alignment. Avoid oversized marketing headings and unnecessary copy.

## 5. Browser extension popup

Design a compact 380–420px-wide toolbar popup.

### Header
- Custom layered-glass TokenEquity logo and wordmark with sapphire accents.
- Actual gateway connection indicator, analytics and settings icons.
- Gemini and Google Cloud integration status.

### Main savings panel
- Prominent net token savings percentage and total tokens saved.
- Minimal blue sparkline based on measured history.
- Full-context baseline and optimized token consumption, shown with thin comparison bars.
- Optimization overhead information.
- This panel is the primary visual focal point.

### Secondary panels
Compact glass panels for quality verification, memory vault, pinned facts, context retrieval and estimated monetary savings. Use progressive disclosure where necessary rather than overcrowding the popup.

### Context allocation
A segmented horizontal visualization showing active context, retrieved historical context and context paged into the memory vault. Use mutually exclusive categories or clearly explain overlaps.

### Primary action and footer
Full-width premium blue glass button labeled **Open Side Panel**, with refined hover effects, subtle edge reflections and a restrained sapphire gradient. Footer displays version, connection status and Google Cloud / Gemini integration.

## 6. Native browser side panel

Extend the same visual language into the Chrome side panel. Design five cohesive views.

### Overview
- Net savings, token consumption trends, estimated cost reduction and optimization overhead.
- Context allocation, quality verification and recent optimization activity.

### Chat
- Premium minimal conversation interface, translucent message surfaces and sticky floating glass composer.
- Multilingual input, including Urdu and Roman Urdu, and proper RTL rendering.
- Optimization mode selector, expandable usage receipts, retrieval indicators and baseline comparison controls.

### Memory Vault
- Searchable original conversation history, pinned facts, retrieved and paged context.
- Source references, active and superseded constraints and expandable memory entries.

### Proof
- Full-context vs naive truncation vs TokenEquity comparisons.
- Actual net token savings, benchmark results, passed and failed checks.
- Optimization overhead breakdown, latency and estimated monetary cost comparison.
- Expandable API usage receipts and transparent reporting of negative savings.

### Settings
- Gateway connection, appearance, optimization levels and quality protection.
- Token budget controls, privacy and memory management.

## 7. Data visualization

Use thin sapphire line charts, subtle translucent area fills, segmented allocation bars, comparison bars and compact execution timelines with minimal gridlines and labels. Muted slate represents baseline data; luminous blue represents optimized data. Use accessible labels as well as colors.

Never fabricate metrics. Distinguish measured values, estimated costs and unavailable data. Only display quality checks passed when supported by real test results; do not imply guaranteed response equivalence. Any mock data used during development must be explicitly labeled and excluded from production metrics. Report net savings including production optimization overhead, not only gross input compression.

## 8. Micro-interactions

Use smooth glass reflections on hover, restrained button illumination, subtle numerical transitions, expandable metrics, skeleton loading states, progress animations, pressed states and responsive tooltips. Keep transitions between 120ms and 220ms. Respect reduced-motion preferences. Ensure every control has a real function.

## 9. Strictly avoid AI slop

No generic purple AI gradients, excessive neon lighting, cyberpunk styling, gaming dashboards, floating particles, robot illustrations, sparkle icons, excessive rounding, huge empty spaces, unmodified generic UI components, unnecessary badges, excessive shadows or distracting animations. Every visual effect must contribute to hierarchy, usability or material quality.

## 10. Implementation requirements

- Preserve existing React, TypeScript and Tailwind CSS architecture; use reusable glass components, CSS design tokens and consistent utilities.
- Chrome Manifest V3 extension, not a standalone website. Retain the real toolbar popup, side panel and background service worker.
- Optimize for a 380–420px popup and a 320–700px responsive side panel, without horizontal overflow.
- Preserve keyboard navigation, visible focus, accessible contrast, Urdu/RTL text and smooth rendering on ordinary hardware.
- Preserve the existing FastAPI backend, Google Cloud Run, Firestore, Gemini inference, memory management, token accounting, quality verification and spending safeguards.
- Do not change underlying optimization algorithms as part of the redesign. Use existing API contracts and display accurate loading, empty, disconnected and error states.
- Do not expose privileged credentials or request unnecessary browser permissions. Opening the extension must not trigger paid inference automatically.
- Do not claim integration with official ChatGPT, Claude or Gemini websites unless implemented and verified.
- Inspect actual rendered popup and side-panel screenshots after implementation. Refine typography, alignment, spacing, transparency and responsiveness.

## 11. Acceptance criteria

- Extension builds and loads in Chrome as an unpacked Manifest V3 extension.
- Popup and native side panel share the same midnight-blue glass visual system.
- All five side-panel views function, or unavailable backend features are explicitly identified rather than mocked as working.
- Live data connects through the existing gateway; no invented savings or quality claims.
- No overflow at supported widths; keyboard navigation, RTL and reduced-motion behavior are tested.
- No regressions in existing backend contracts, security or budget controls.
- Supply rendered screenshots and a concise UI verification report. Do not deploy or publish until the separate QA/security release gate has passed and human approval is provided.

The final interface should look like a commercially released premium AI infrastructure product built around midnight-blue liquid glass, precision analytics and sophisticated visual depth.
