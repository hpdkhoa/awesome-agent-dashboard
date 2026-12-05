"""The restate check (plan 6ac2e964 s6, the owner's words 2026-12-04: "how to prevent the missing in my prompt with edge
cases because I worked with claude and even my dashboard plan mode but the result is not up with my expectation").

The session writes board.restate: the owner's goal said back in its own words. The bridge marks, like the quote check
(planfrom.mark_quotes), each word of the owner's quoted goal that the restate never covers: a gap the owner reads
beside the quote before any step is built.
"""

from __future__ import annotations

import re

from .redact import redact

_QUOTE = re.compile(r'"([^"\n]{3,})"|“([^”\n]{3,})”')
_WORD = re.compile(r"[A-Za-z][A-Za-z'-]{3,}")
# common words that carry no intent of their own; the gap list stays about what the owner asked for
STOP = frozenset("""
that this with from have what when then them they their there these those will would should could into than also just
your yours mine only some more most very much many like make made need needs want wants give gives take takes each every
about after before being been does done dont doesn't don't have having here where which while still such same over under
again into onto upon want goal plan plans owner owner's know think thing things please help work works using used use
because really maybe even though while instead another other others something anything
""".split())


def stem(w: str) -> str:
    w = w.lower().strip("'-")
    for end in ("ing", "ies", "ed", "es", "s"):
        if len(w) > len(end) + 3 and w.endswith(end):
            return w[: -len(end)] + ("y" if end == "ies" else "")
    return w


def owner_quotes(goal: str) -> list[str]:
    """The owner's own words in part 1: every quoted span."""
    return [a or b for a, b in _QUOTE.findall(goal or "")]


def gaps(quote: str, restate: str) -> list[str]:
    """Content words of the owner's quote that the restate never says (compared by a light stem), in quote order."""
    have = {stem(w) for w in _WORD.findall(restate or "")}
    out, seen = [], set()
    for w in _WORD.findall(quote or ""):
        s = stem(w)
        if w.lower() in STOP or s in STOP or s in seen:
            continue
        seen.add(s)
        if s not in have:
            out.append(w.lower())
    return out


def clean_restate(value, goal: str) -> dict | None:
    """board.restate as the page shows it: {"text", "quote", "gaps"}; None when the session wrote none."""
    text = redact(str((value.get("text") if isinstance(value, dict) else value) or "").strip(), 1200)
    if not text:
        return None
    quote = " / ".join(owner_quotes(goal))[:2000]
    return {"text": text, "quote": quote, "gaps": gaps(quote, text)[:60]}
