// The look of the Office's panels, picked in ≡: Soft (first) or Neo-brutal (office-neo.css). Kept on this device in
// localStorage aad.office.style; OfficeMenu puts it on html[data-ow-style]. Galaxy has a look of its own and takes neither.
export type OfficeStyle = "soft" | "neo";
export const STYLES: [OfficeStyle, string][] = [["soft", "Soft"], ["neo", "Neo-brutal"]];
const KEY = "aad.office.style";
export function savedStyle(): OfficeStyle { try { return localStorage.getItem(KEY) === "neo" ? "neo" : "soft"; } catch { return "soft"; } }
export function saveStyle(s: OfficeStyle) { try { localStorage.setItem(KEY, s); } catch { /* no storage */ } }
