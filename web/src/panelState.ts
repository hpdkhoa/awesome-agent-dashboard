// useState for a part that goes and comes back, such as a panel that closes: the value stays until the page loads again,
// and an answer that comes while the part is away is there when it is back. init: null, a number, a word or a boolean.
import { useSyncExternalStore } from "react";

const values = new Map<string, unknown>(), told = new Set<() => void>();
const hear = (f: () => void) => { told.add(f); return () => { told.delete(f); }; };
export function usePanelState<T>(key: string, init: T): [T, (v: T) => void] {
  const v = useSyncExternalStore(hear, () => (values.has(key) ? (values.get(key) as T) : init));
  return [v, (x) => { values.set(key, x); told.forEach((f) => f()); }];
}
