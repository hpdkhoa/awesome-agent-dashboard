# The town past its 9 ring houses (the owner, 2026-12-21: "the office map need to have flexible display for building so
# more or less number of building still can draw on the town"; 2026-12-22: "can we have a random effect like cities in the
# real world?", picked "E. Grown streets (recommended)" and "A. Fixed (recommended)").
# Today's ring is the old town. Past its ring road, streets grow outward one stretch at a time, bend and branch, and houses
# line them: roads first, houses after, as a real city grows. Every random pick comes from one fixed number (seed 11), so
# project n always gets the same place and a new project never moves an older one: the places of a small town are the
# first places of a bigger one. Pure Python (no Blender): export_city.py writes the result into city.json ("grow").
# Run alone to check every town size: python grow.py [places]
import math, random
from collections import deque

R_OUT, LOT, AVE_HW = 14.6, 1.75, 0.56
LOTC = LOT * math.sqrt(2)                     # a lot's corner reach
pol = lambda r, a: (r * math.cos(a), r * math.sin(a))
AXES = (0, math.pi / 2, math.pi, 3 * math.pi / 2)

def seg_d(px, py, s):
    x0, y0, x1, y1 = s[:4]; vx, vy = x1 - x0, y1 - y0; t = max(0, min(1, ((px - x0) * vx + (py - y0) * vy) / (vx * vx + vy * vy))); return math.hypot(px - x0 - t * vx, py - y0 - t * vy)
def lot_pts(x, y): return [(x + i * LOT / 2, y + j * LOT / 2) for i in range(-2, 3) for j in range(-2, 3) if abs(i) == 2 or abs(j) == 2]
def adiff(a, b): return abs((a - b + math.pi) % (2 * math.pi) - math.pi)

def grow(places, seed=11):
    """Streets and house places, in the order they are made. Returns (segs, slots): a seg is (x0, y0, x1, y1), a slot is
    (x, y, index of the seg that made it). Town coords (the export flips y). Stops when `places` places exist."""
    rg = random.Random(seed); far = 4000.0; base = R_OUT + 0.95
    axes = [(*pol(R_OUT + 0.6, a), *pol(far, a)) for a in AXES]
    segs, slots, q, starts = [], [], deque(), []
    for _ in range(300):
        if len(starts) >= 7: break
        a = rg.uniform(0, 2 * math.pi)
        if all(adiff(a, b) > 0.6 for b in starts) and all(adiff(a, b) > 0.3 for b in AXES): starts.append(a)
    for a in starts: q.append((pol(R_OUT + 0.7, a), a, 0, None))
    def slot_ok(x, y):
        pts = lot_pts(x, y)
        if min(math.hypot(px, py) for px, py in pts) < base + 0.5: return False
        if any(seg_d(px, py, s) < AVE_HW + 0.2 for (px, py) in pts for s in segs + axes): return False
        return all(not (abs(x - a) < 2 * LOT + 0.3 and abs(y - b) < 2 * LOT + 0.3) for (a, b, _) in slots)
    while len(slots) < places and q:
        (px, py), h0, depth, parent = q.popleft(); ok = None
        for _ in range(8):
            L = rg.uniform(6.6, 8.8); h = h0 + rg.uniform(-0.5, 0.5) * (0.4 if depth == 0 else 1.0); ex, ey = px + L * math.cos(h), py + L * math.sin(h); s = (px, py, ex, ey)
            if math.hypot(ex, ey) < base + 4.5 or math.hypot((px + ex) / 2, (py + ey) / 2) < base + 2.0: continue
            if any(seg_d(a, b, s) < LOTC + AVE_HW + 0.1 for (a, b, _) in slots): continue
            if any(k != parent and (seg_d(ex, ey, o) < 3.4 or seg_d((px + ex) / 2, (py + ey) / 2, o) < 3.0) for k, o in enumerate(segs)): continue
            if any(seg_d(ex, ey, o) < 3.4 for o in axes): continue
            ok = (s, h, L); break
        if ok is None: continue
        s, h, L = ok; segs.append(s); me = len(segs) - 1
        sides = [1, -1]; rg.shuffle(sides)
        for k, side in enumerate(sides):
            if k == 1 and rg.random() > 0.75: break
            t = rg.uniform(0.38, 0.62); off = rg.uniform(3.25, 4.0)
            x = px + t * L * math.cos(h) - side * off * math.sin(h); y = py + t * L * math.sin(h) + side * off * math.cos(h)
            if slot_ok(x, y): slots.append((x, y, me))
        q.append(((s[2], s[3]), h, depth + 1, me))
        if rg.random() < 0.5: q.append(((s[2], s[3]), h + rg.choice((-1, 1)) * rg.uniform(0.9, 1.5), depth + 1, me))
    return segs, slots

def town(segs, slots, n):
    """The part of the grown town that n places use: the streets made up to the last used place, and those places."""
    use = slots[:n]; ns = (use[-1][2] + 1) if use else 0; return segs[:ns], use
def extent(segs, slots):
    return max([R_OUT] + [math.hypot(x, y) + LOTC for (x, y, _) in slots] + [math.hypot(s[2], s[3]) + 0.6 for s in segs])
def check(segs, slots):
    """The two walls of a layout: no two lots overlap, no lot lies on a street, a road out or the ring road."""
    axes = [(*pol(R_OUT + 0.6, a), *pol(4000.0, a)) for a in AXES]
    pairs = sum(1 for i, (ax, ay, _) in enumerate(slots) for (bx, by, _) in slots[i + 1:] if abs(ax - bx) < 2 * LOT and abs(ay - by) < 2 * LOT)
    hit = sum(1 for (x, y, _) in slots if any(seg_d(px, py, s) < AVE_HW for (px, py) in lot_pts(x, y) for s in segs + axes) or any(math.hypot(px, py) < R_OUT + 0.95 for (px, py) in lot_pts(x, y)))
    return pairs, hit

# PREVIEW (branch mothership-preview; the owner, 2026-12-24: "the shape can expand and building bigger also unlock the circle
# pattern in the center of city, let it free style too"): the whole town grown free. No ring of houses, no nine avenues, no
# ring road: the globe plaza stays as the heart, one main street runs west to east through it (harbour bridge to the hall),
# and every street grows from the plaza's ring by the same rule as above; project 1 takes place 1. `lot` is a lot's half
# size (1.75 = today's houses; bigger lots carry bigger houses), and stretch lengths and gaps grow with it.
R_IN = 4.8
FREE_AXES = (0, math.pi)
def grow_free(places, seed=24, lot=LOT, nstart=6):
    rg = random.Random(seed); far = 4000.0; base = R_IN + 0.15; k = 1 + (lot / LOT - 1) * 0.45; lotc = lot * math.sqrt(2)
    pts_of = lambda x, y: [(x + i * lot / 2, y + j * lot / 2) for i in range(-2, 3) for j in range(-2, 3) if abs(i) == 2 or abs(j) == 2]
    axes = [(*pol(base, a), *pol(far, a)) for a in FREE_AXES]
    segs, slots, q, starts = [], [], deque(), []
    for _ in range(400):
        if len(starts) >= nstart: break
        a = rg.uniform(0, 2 * math.pi)
        if all(adiff(a, b) > 0.75 for b in starts) and all(adiff(a, b) > 0.5 for b in FREE_AXES): starts.append(a)
    for a in starts: q.append((pol(base, a), a + rg.uniform(-0.35, 0.35), 0, None))
    def slot_ok(x, y):
        pts = pts_of(x, y)
        if min(math.hypot(px, py) for px, py in pts) < base + 0.6: return False
        if any(seg_d(px, py, s) < AVE_HW + 0.2 for (px, py) in pts for s in segs + axes): return False
        return all(not (abs(x - a) < 2 * lot + 0.3 and abs(y - b) < 2 * lot + 0.3) for (a, b, _) in slots)
    while len(slots) < places and q:
        (px, py), h0, depth, parent = q.popleft(); ok = None
        for _ in range(10):
            L = rg.uniform(6.6, 8.8) * k; h = h0 + rg.uniform(-0.5, 0.5); ex, ey = px + L * math.cos(h), py + L * math.sin(h); s = (px, py, ex, ey)
            if math.hypot(ex, ey) < math.hypot(px, py) + 2.5 or math.hypot((px + ex) / 2, (py + ey) / 2) < base + 1.5: continue
            if any(seg_d(a, b, s) < lotc + AVE_HW + 0.1 for (a, b, _) in slots): continue
            if any(n != parent and (seg_d(ex, ey, o) < 3.4 * k or seg_d((px + ex) / 2, (py + ey) / 2, o) < 3.0 * k) for n, o in enumerate(segs)): continue
            if any(seg_d(ex, ey, o) < 3.4 * k or seg_d((px + ex) / 2, (py + ey) / 2, o) < 2.2 for o in axes): continue
            ok = (s, h, L); break
        if ok is None: continue
        s, h, L = ok; segs.append(s); me = len(segs) - 1
        sides = [1, -1]; rg.shuffle(sides)
        for n, side in enumerate(sides):
            if n == 1 and rg.random() > 0.75: break
            t = rg.uniform(0.38, 0.62); off = lot + rg.uniform(1.5, 2.25)
            x = px + t * L * math.cos(h) - side * off * math.sin(h); y = py + t * L * math.sin(h) + side * off * math.cos(h)
            if slot_ok(x, y): slots.append((x, y, me))
        q.append(((s[2], s[3]), h, depth + 1, me))
        if rg.random() < 0.55: q.append(((s[2], s[3]), h + rg.choice((-1, 1)) * rg.uniform(0.9, 1.5), depth + 1, me))
    return segs, slots
def check_free(segs, slots, lot=LOT):
    """The walls of the free layout: no two lots overlap; no lot on a street, on the main street or on the plaza ring."""
    axes = [(*pol(R_IN + 0.15, a), *pol(4000.0, a)) for a in FREE_AXES]
    pts_of = lambda x, y: [(x + i * lot / 2, y + j * lot / 2) for i in range(-2, 3) for j in range(-2, 3) if abs(i) == 2 or abs(j) == 2]
    pairs = sum(1 for i, (ax, ay, _) in enumerate(slots) for (bx, by, _) in slots[i + 1:] if abs(ax - bx) < 2 * lot and abs(ay - by) < 2 * lot)
    hit = sum(1 for (x, y, _) in slots if any(seg_d(px, py, s) < AVE_HW for (px, py) in pts_of(x, y) for s in segs + axes) or any(math.hypot(px, py) < R_IN + 0.15 for (px, py) in pts_of(x, y)))
    return pairs, hit

if __name__ == "__main__":
    import sys
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 191
    segs, slots = grow(want); bad = 0
    for n in range(0, len(slots) + 1):
        sg, sl = town(segs, slots, n); pairs, hit = check(sg, sl)
        if pairs or hit or len(sl) != n: bad += 1; print("FAIL", n, pairs, hit, len(sl))
        if n and sl != town(segs, slots, n - 1)[1] + [slots[n - 1]]: bad += 1; print("MOVED", n)
    small = grow(7)[1]
    print("places", len(slots), "of", want, "streets", len(segs), "extent", round(extent(segs, slots), 1), "towns failing", bad, "small town is a prefix", small == slots[:len(small)])
    for lot in (1.75, 2.6):
        segs, slots = grow_free(120, lot=lot); bad = 0
        for n in range(0, len(slots) + 1):
            sg, sl = town(segs, slots, n); pairs, hit = check_free(sg, sl, lot)
            if pairs or hit or len(sl) != n: bad += 1
        r9 = max(math.hypot(x, y) for x, y, _ in slots[:9]); e = lambda n: round(max([math.hypot(x, y) + lot * 1.414 for x, y, _ in slots[:n]] + [math.hypot(s[2], s[3]) + 0.6 for s in town(segs, slots, n)[0]]), 1)
        print("free lot", lot, "places", len(slots), "streets", len(segs), "towns failing", bad, "first 9 within", round(r9, 1), "extent at 9, 10, 30, 60:", e(9), e(10), e(30), e(60), "streets at 10, 30, 60:", len(town(segs, slots, 10)[0]), len(town(segs, slots, 30)[0]), len(town(segs, slots, 60)[0]))
