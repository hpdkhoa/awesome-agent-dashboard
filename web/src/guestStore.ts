// Where the guest's copy lives (the owner, 2026-12-08: "another sub url which no need to login, exampl the <base
// url>/guest. So guest is a view only with the replay"). The guest page has no sign-in, so it cannot ask the bridges;
// it reads one published copy, written only by the owner's Publish press and removed by Unpublish.
//
// NO STORE YET. The place of that copy is the owner's open decision (question 4ed4e8a1, 2026-12-08: one public
// Firestore document, a Cloudflare store, or not yet). The page's rule is that only Money, the bridge list, claims and
// the sign-in check use Firestore (tests/boxes.test.ts; the owner, 2026-11-29: "no more back up"), so nothing is
// stored here until the owner picks: Publish says so, and the guest page says nothing is published. The three calls
// below are the whole seam: the chosen store goes behind them.
import type { GuestCopy } from "./field";

export const GUEST_WAITS = "The guest copy has no place to live yet: it waits for your answer on where it is stored. Nothing was published.";
export async function readGuest(): Promise<GuestCopy | null> { return null; }
export async function publishGuest(_copy: GuestCopy): Promise<void> { throw new Error(GUEST_WAITS); }
export async function unpublishGuest(): Promise<void> { throw new Error(GUEST_WAITS); }
/** Why a store call failed, in the page's words. */
export const guestError = (e: unknown) => (e instanceof Error ? e.message : String((e as { code?: string }).code ?? e));
