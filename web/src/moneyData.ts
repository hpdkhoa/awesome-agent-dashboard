import { collection, deleteDoc, doc, getDoc, getDocs, limit, orderBy, query, writeBatch } from "firebase/firestore";
import { db } from "./firebase";
import { countReads } from "./pageReads";

// Money and Rates moved to hpdkhoa/personal-tools (the owner, 2026-12-26: "B. Tabs and routes out, hayaku moved").
// What stays here is what the Storage tab and the Trash use on the same Firestore collections: the delete and the trash.
// The trash for money (the owner, 2026-12-15: "Xoá mềm có thùng rác 7 ngày cho các bảng moneyEntries, ..."; "có option
// xóa vĩnh viễn"). Money lives on Firestore, so its trash does too: trash/<id> with the entries, for TRASH_DAYS.
// Before this, a money delete went to the bridge, which has no money: the entry stayed on Firestore.
export const TRASH_DAYS = 7;
export type TrashEntry = { id: string; label: string; paths: string[]; count: number; deletedAt: string; until: string;
  untilTs: number; docs: Record<string, Record<string, unknown>>; where: string };

export async function deleteMoney(paths: string[], o: { forever?: boolean; trash?: string; label?: string } = {}) {
  if (!paths.length) return;
  const b = writeBatch(db);
  if (!o.forever) {
    const docs: Record<string, Record<string, unknown>> = {};
    for (const p of paths) {
      const s = await getDoc(doc(db, p));
      if (s.exists()) docs[p] = s.data();
    }
    countReads(paths.length);
    if (!Object.keys(docs).length) return;
    const id = o.trash || crypto.randomUUID().replace(/-/g, "").slice(0, 20);
    const now = Date.now();
    b.set(doc(db, "trash", id), { id, label: o.label || Object.keys(docs)[0], paths: Object.keys(docs), count: Object.keys(docs).length,
      docs, deletedAt: new Date(now).toISOString(), untilTs: now / 1000 + TRASH_DAYS * 86400,
      until: new Date(now + TRASH_DAYS * 86400_000).toISOString() });
  }
  for (const p of paths) b.delete(doc(db, p));
  await b.commit();
}

// The money trash, with the entries past TRASH_DAYS deleted for good first.
export async function moneyTrash(): Promise<TrashEntry[]> {
  const snap = await getDocs(query(collection(db, "trash"), orderBy("deletedAt", "desc"), limit(200)));
  countReads(Math.max(1, snap.size));
  const now = Date.now() / 1000;
  const out: TrashEntry[] = [];
  for (const d of snap.docs) {
    const e = { ...(d.data() as TrashEntry), id: d.id, where: "Firestore (money)" };
    if (Number(e.untilTs) <= now) await deleteDoc(d.ref);
    else out.push(e);
  }
  return out;
}

export async function restoreMoney(id: string) {
  const s = await getDoc(doc(db, "trash", id));
  countReads(1);
  if (!s.exists()) return false;
  const b = writeBatch(db);
  for (const [p, d] of Object.entries((s.data().docs ?? {}) as Record<string, Record<string, unknown>>)) b.set(doc(db, p), d);
  b.delete(s.ref);
  await b.commit();
  return true;
}

export const purgeMoney = (id: string) => deleteDoc(doc(db, "trash", id));
