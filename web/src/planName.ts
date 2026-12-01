// A plan's name and its link (the owner, 2026-12-01: "plan need to give me the feature to custom the name of a plan, the
// link will need to use other identity and name will be the display"; "Title and list menu"; "Copy link + address bar").
// The link holds the plan's id only. The name is plans/<id>.title; firstTitle keeps the one the session gave.
import type { Plan } from "./data";

export const NAME_LIMIT = 200;

export const planLink = (id: string) => `/?plan=${encodeURIComponent(id)}`;

// The page's address: a plan's link while it is the one open, "/" on every other tab
// (picked: a plan still being read, or not found, keeps its link).
export const pageAddress = (tab: string, shown: { id: string } | undefined, picked: string | null) => {
  const id = tab === "plans" ? shown?.id ?? picked : null;
  return id ? planLink(id) : "/";
};

const clean = (text: string) => text.replace(/\s+/g, " ").trim();
export const nameLength = (text: string) => clean(text).length;
export const tooLong = (text: string) => nameLength(text) > NAME_LIMIT;

// The fields a rename writes; null: nothing to write. Blank puts the session's name back. A name over the limit is
// refused, never cut. updatedAt is not touched: a rename does not move the plan in the lists.
export function renameFields(plan: Pick<Plan, "title" | "firstTitle">, text: string): { title: string; firstTitle: string } | null {
  const first = plan.firstTitle ?? plan.title;
  const name = clean(text) || first;
  if (tooLong(text) || name === plan.title) return null;
  return { title: name, firstTitle: first };
}
