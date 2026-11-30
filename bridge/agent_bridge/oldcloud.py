"""The agent data an older version left on Firestore: exported to one file on this PC, the counts compared (plan 1c08f4c2
s8; the owner's pick, 2026-11-29: "Export, then you OK a delete."). Reads only: nothing here deletes. Money, the bridge
list, claims and the sign-in check (meta/owner) are not agent data and are never read here, except that meta is read
without its owner record.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

# what the bridge and the page wrote to Firestore before s8. The owner's sign-in may not list collection ids (403), so
# the names the code wrote.
COLLECTIONS = ["avatarPacks", "boardSeen", "commands", "coordinator", "inbox", "jobs", "liveSessions", "machines", "meta",
               "planChains", "planChecks", "planEvidence", "planGenerated", "planGlance", "planHarness", "planPicks", "planProofs", "planScores",
               "planRevises", "planRounds", "planSteps", "planVersions", "plans", "pushSubs", "records", "sessions",
               "usage", "workTypes"]
STAYS = {"moneyEntries", "fxRates", "goldPrices", "bridges", "claims", "runNumbers"}
KEEP_DOCS = {"meta/owner"}
PAGE = 300


def read_collection(fs, coll: str, page: int = PAGE) -> dict[str, dict]:
    """Every document of one collection, a page at a time, by document name."""
    from .firestore import from_value

    out: dict[str, dict] = {}
    last = None
    while True:
        q = {"from": [{"collectionId": coll}], "orderBy": [{"field": {"fieldPath": "__name__"}}], "limit": page}
        if last:
            q["startAt"] = {"values": [{"referenceValue": last}], "before": False}
        rows = [r["document"] for r in fs._call(f"{fs.base}:runQuery", {"structuredQuery": q}) if "document" in r]
        for d in rows:
            doc_id = d["name"].split("/documents/", 1)[-1].split("/", 1)[1]
            out[doc_id] = {k: from_value(v) for k, v in d.get("fields", {}).items()}
        if len(rows) < page:
            return out
        last = rows[-1]["name"]


def count_collection(fs, coll: str) -> int:
    """Firestore's own count (an aggregation query), to compare with what was read."""
    got = fs._call(f"{fs.base}:runAggregationQuery", {"structuredAggregationQuery": {
        "structuredQuery": {"from": [{"collectionId": coll}]}, "aggregations": [{"alias": "n", "count": {}}]}})
    return int(got[0]["result"]["aggregateFields"]["n"]["integerValue"])


def export(fs, path: Path, collections=None, say=print) -> dict:
    """Writes one json file: {exportedAt, collections: {name: {id: data}}}. Returns {counts, firestore, kept, sha256,
    bytes, equal}: equal is true only when every collection's count in the file, read back from disk, is Firestore's."""
    data, theirs, kept = {}, {}, {}
    for coll in collections or COLLECTIONS:
        if coll in STAYS:
            raise ValueError(f"{coll} stays on Firestore: it is not exported")
        rows = read_collection(fs, coll)
        kept[coll] = sorted(i for i in rows if f"{coll}/{i}" in KEEP_DOCS)
        theirs[coll] = count_collection(fs, coll)
        data[coll] = {i: d for i, d in rows.items() if f"{coll}/{i}" not in KEEP_DOCS}
        say(f"{coll}: Firestore {theirs[coll]}, exported {len(data[coll])}" + (f", stays {len(kept[coll])}" if kept[coll] else ""))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise SystemExit(f"{path} is already there: an export never replaces another")
    text = json.dumps({"exportedAt": datetime.now().astimezone().isoformat(timespec="seconds"), "collections": data},
                      ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    back = json.loads(path.read_text(encoding="utf-8"))["collections"]
    counts = {c: len(back.get(c, {})) for c in data}
    equal = all(counts[c] + len(kept[c]) == theirs[c] for c in data) and back == json.loads(json.dumps(data))
    return {"counts": counts, "firestore": theirs, "kept": kept, "equal": equal, "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
