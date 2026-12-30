// House tags in the town: hidden at first, a house's tag shows when the camera comes close to it or the mouse is on the
// house, a button shows all
// (the owner, 2026-12-29: "The default tag of building in office view is hide, the when move move closer the tag will hover
// close the building, has button to show all."). The pick stays in localStorage aad.office.tags ("all" or unset = near).
const KEY = "aad.office.tags";
const subs = new Set<() => void>();
let all = (() => { try { return localStorage.getItem(KEY) === "all"; } catch { return false; } })();

export const tagsAll = () => all;
export function setTagsAll(on: boolean) {
  all = on; try { if (on) localStorage.setItem(KEY, "all"); else localStorage.removeItem(KEY); } catch { /* no storage */ }
  for (const f of subs) f();
}
export function onTags(f: () => void) { subs.add(f); return () => { subs.delete(f); }; }

/** A house counts as near when it stands at least this tall on screen (px, foot to roof); it hides again under 85% of it,
 *  so a tag at the edge does not blink. sessionStorage aad.office.tagnear overrides it for checks. */
export function nearPx() { try { const v = Number(sessionStorage.getItem("aad.office.tagnear")); if (v > 0) return v; } catch { /* no storage */ } return NEAR_PX; }
export const NEAR_PX = 120;
