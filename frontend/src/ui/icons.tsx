// Minimal 1.5px-stroke icon set (no sparkles/robots). Decorative unless a label is provided.
import type { SVGProps } from "react";

type P = SVGProps<SVGSVGElement> & { size?: number; label?: string };
const base = ({ size = 16, label, ...rest }: P) => ({
  width: size, height: size, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.6,
  strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  role: label ? "img" : undefined, "aria-label": label, "aria-hidden": label ? undefined : true, ...rest,
});

export const IOverview = (p: P) => <svg {...base(p)}><rect x="3.5" y="3.5" width="7" height="9" rx="2" /><rect x="13.5" y="3.5" width="7" height="5" rx="2" /><rect x="13.5" y="11.5" width="7" height="9" rx="2" /><rect x="3.5" y="15.5" width="7" height="5" rx="2" /></svg>;
export const IChat = (p: P) => <svg {...base(p)}><path d="M20 12.5c0 3.6-3.6 6.5-8 6.5-1.1 0-2.1-.2-3.1-.5L4 20l1.3-3.6C4.5 15.3 4 14 4 12.5 4 8.9 7.6 6 12 6s8 2.9 8 6.5Z" /></svg>;
export const IVault = (p: P) => <svg {...base(p)}><ellipse cx="12" cy="6" rx="7.5" ry="2.8" /><path d="M4.5 6v6c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8V6" /><path d="M4.5 12v6c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-6" /></svg>;
export const IProof = (p: P) => <svg {...base(p)}><path d="M12 3.5 5 6.2v5.3c0 4.2 2.9 7.6 7 9 4.1-1.4 7-4.8 7-9V6.2L12 3.5Z" /><path d="m9 12 2.2 2.2L15.5 10" /></svg>;
export const ISettings = (p: P) => <svg {...base(p)}><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2" /><circle cx="9" cy="17" r="2" /></svg>;
export const IChart = (p: P) => <svg {...base(p)}><path d="M4 19.5h16" /><path d="M6.5 15.5 10 11l3 3 4.5-6" /></svg>;
export const IShield = IProof;
export const IPin = (p: P) => <svg {...base(p)}><path d="M9 4h6l-1 5 3 3H7l3-3-1-5Z" /><path d="M12 12v8" /></svg>;
export const ILayers = (p: P) => <svg {...base(p)}><path d="m12 4 8 4-8 4-8-4 8-4Z" /><path d="m4 12 8 4 8-4" /><path d="m4 16 8 4 8-4" /></svg>;
export const ICoin = (p: P) => <svg {...base(p)}><circle cx="12" cy="12" r="8" /><path d="M14.5 9.5c-.5-.9-1.4-1.3-2.5-1.3-1.5 0-2.5.8-2.5 1.9 0 2.6 5.2 1.2 5.2 3.9 0 1.1-1.1 1.9-2.7 1.9-1.2 0-2.2-.5-2.7-1.4M12 6.8v1.4M12 15.8v1.4" /></svg>;
export const ISearch = (p: P) => <svg {...base(p)}><circle cx="11" cy="11" r="6" /><path d="m20 20-4.2-4.2" /></svg>;
export const ISend = (p: P) => <svg {...base(p)}><path d="M5 12h13M13 6l6 6-6 6" /></svg>;
export const IKey = (p: P) => <svg {...base(p)}><circle cx="8" cy="15" r="3.5" /><path d="m10.5 12.5 8-8M16 7l2 2M14 9l1.5 1.5" /></svg>;
export const ICloud = (p: P) => <svg {...base(p)}><path d="M7.5 18.5h9.5a3.5 3.5 0 0 0 .4-7 5 5 0 0 0-9.7-1.3A4.2 4.2 0 0 0 7.5 18.5Z" /></svg>;
export const IClock = (p: P) => <svg {...base(p)}><circle cx="12" cy="12" r="8" /><path d="M12 8v4.5l3 1.8" /></svg>;
export const IExternal = (p: P) => <svg {...base(p)}><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" /></svg>;
export const ITrash = (p: P) => <svg {...base(p)}><path d="M5 7h14M10 7V5h4v2M7 7l1 12h8l1-12" /></svg>;
export const IPlus = (p: P) => <svg {...base(p)}><path d="M12 5v14M5 12h14" /></svg>;
export const IRefresh = (p: P) => <svg {...base(p)}><path d="M19 12a7 7 0 1 1-2.1-5M19 4.5V8h-3.5" /></svg>;
export const IBolt = (p: P) => <svg {...base(p)}><path d="M13 3.5 5.5 13H11l-1 7.5L18.5 11H13l0-7.5Z" /></svg>;
export const IInfo = (p: P) => <svg {...base(p)}><circle cx="12" cy="12" r="8" /><path d="M12 11v5M12 8h.01" /></svg>;
export const IStop = (p: P) => <svg {...base(p)}><circle cx="12" cy="12" r="8" /><path d="M9.5 9.5h5v5h-5z" /></svg>;
