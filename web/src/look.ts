// A bridge's shown name and colour (the owner, 2026-12-08: "the bridge need a name and each bridge need a color, via
// that color then which agent run on which bridge will need to have that bridge color"). The owner sets both in Bridge
// health; they live in the bridge's registry document (label, color) next to `plugged`. The registered name stays the
// bridge's id everywhere in the data: only what the page shows changes. A bridge with no colour set takes the first
// free colour of the palette, in name order, so two bridges never share one while the palette lasts.
export const BRIDGE_COLOURS = ["#4c9be8", "#e8744c", "#6cc24a", "#c96fe0", "#e0c040", "#4cc0d8", "#e86a9a", "#c9c9d6"];
export const NO_BRIDGE_COLOUR = "#8a8a96"; // a name no registered bridge has
export const LABEL_MAX = 24;

export type Look = { name: string; label: string; colour: string; own: boolean }; // own: the owner picked this colour
export type Looks = Record<string, Look>;
type Entry = { name: string; label?: string; color?: string };

export const isColour = (c: unknown): c is string => typeof c === "string" && /^#[0-9a-f]{6}$/i.test(c);
export const cleanLabel = (s: string) => s.replace(/\s+/g, " ").trim().slice(0, LABEL_MAX);

export function looksOf(boxes: Entry[]): Looks {
  const sorted = [...boxes].sort((a, b) => a.name.localeCompare(b.name));
  const taken = new Set(sorted.filter((b) => isColour(b.color)).map((b) => b.color!.toLowerCase()));
  const free = BRIDGE_COLOURS.filter((c) => !taken.has(c));
  const out: Looks = {};
  let k = 0;
  for (const b of sorted) {
    const own = isColour(b.color);
    out[b.name] = { name: b.name, label: cleanLabel(b.label ?? "") || b.name, colour: own ? b.color!.toLowerCase() : (free[k++] ?? BRIDGE_COLOURS[(k - 1) % BRIDGE_COLOURS.length]), own };
  }
  return out;
}

export const lookFor = (looks: Looks, name: string | undefined): Look =>
  (name && looks[name]) || { name: name ?? "", label: name || "?", colour: NO_BRIDGE_COLOUR, own: false };
