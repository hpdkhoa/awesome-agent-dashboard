# Export city v3 for our engine's 3D mode (the owner, 2026-12-17: "B: Full 3D town in our engine", "Build as shown"):
# one binary of meshes + a JSON manifest. Vertex: pos f32 x3, normal snorm8 x4, colour unorm8 x4 (sRGB rgb, emission / 8),
# params unorm8 x4 (roughness, metal, flag: 0 solid 1 water 2 glass, -). Index u32. World = Blender coords (z up).
# Meshes: "static" (everything that never moves), "house:<id>" (each project house), moving parts in their own pivot
# space (ferris rotor, carousel rotor, globe, orbit rings), prototypes for instances (car:<colour>:<bus>, robot, cabin:<colour>).
# Instances and night lights go to the manifest. Run: blender -b -P export_city.py -- <town scripts> <spec.json> <out dir>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "city_v3.py"), encoding="utf-8").read().split("def shoot_at")[0]
exec(src)
import bpy, bmesh
from mathutils import Vector, Matrix
OUTD = OUTDIR; os.makedirs(OUTD, exist_ok=True)

# ---- lighter spheres: detail by size (small flowers and eyes do not need 336 vertices) ----
def ball(name, m, x, y, z, r, sx=1, sy=1, sz=1):
    big = r * max(sx, sy, sz)
    seg, ring = (8, 5) if big < 0.06 else (12, 7) if big < 0.16 else (18, 10) if big < 0.5 else (32, 18)
    return obj(name, lambda: bpy.ops.mesh.primitive_uv_sphere_add(segments=seg, ring_count=ring, radius=r), m, (*B(x, y), z), scale=(sx, sy, sz), smooth=True)

# ---- records instead of geometry for moving things ----
ROBOTS, CARS, LIGHTS = [], [], []
_car = car
CUR = [None]
def robot(x, y, night): ROBOTS.append([round(x, 3), round(-y, 3)])          # Blender coords
def group(fn, x, y, ang): CUR[0] = (x, y, ang); fn(0, 0); CUR[0] = None
def car(x, y, along_x, col, night, bus=False):
    if CUR[0] is not None:
        gx, gy, ang = CUR[0]; CARS.append({"x": gx, "y": -gy, "ang": ang, "col": col, "bus": bool(bus)}); return
    _car(x, y, along_x, col, False, bus)
def plight(x, y, z, e, col, r=0.2): LIGHTS.append([x, -y, z, e, col])

# ---- which part of the town each piece belongs to (the owner, 2026-12-22: "E. Grown streets (recommended)"): the old town
# inside the ring road stays where it is ("static"); the land outside it is cut into pieces the page moves outward when
# streets grow past the ring road (river west, rides north-east, park south-west, sports south-east, playground north,
# meadow east); the loose trees outside the ring ("scatter") are drawn only while no street has grown. Each piece made by
# a top call of build_v3 is tagged by where that call puts it (town coords).
TAG, _depth, _zone_now, _otree = {}, [0], [None], [0]
def _zone(x, y, name=""):
    if name in ("ground", "out") or math.hypot(x, y) <= 15.6: return "static"
    if x < -15.3: return "out:river"
    if x > 9.3 and y < -9.6: return "out:fun"
    if x < -8.8 and y > 9.4: return "out:park"
    if x > 9.3 and y > 9.6: return "out:sport"
    if abs(x) < 4 and y < -14: return "out:play"
    if x > 15 and abs(y) < 6: return "out:east"
    return "scatter"
def _tagged(fn, where):
    def w(*a, **k):
        if _depth[0]: return fn(*a, **k)
        z = where(*a); before = set(o.name for o in bpy.context.scene.collection.objects); _depth[0] = 1; _zone_now[0] = z
        try: r = fn(*a, **k)
        finally: _depth[0] = 0; _zone_now[0] = None
        for o in bpy.context.scene.collection.objects:
            if o.name not in before: TAG[o.name] = z
        return r
    return w
def _tree_zone(x, y, *a):
    z = _zone(x, y)
    if z == "static": return z
    _otree[0] += 1; return "out:park" if _otree[0] <= 10 else "scatter"     # build_v3: the park's 10 trees, then the loose ones
box = _tagged(box, lambda name, m, x0, y0, z0, x1, y1, z1: _zone((x0 + x1) / 2, (y0 + y1) / 2, name))
cyl = _tagged(cyl, lambda name, m, x, y, *a: _zone(x, y, name))
tree = _tagged(tree, _tree_zone)
bench = _tagged(bench, lambda x, y, *a: _zone(x, y)); pond = _tagged(pond, lambda x, y, *a: _zone(x, y)); lamp_post = _tagged(lamp_post, lambda x, y, *a: _zone(x, y))
flower_bed = _tagged(flower_bed, lambda x0, y0, x1, y1: _zone((x0 + x1) / 2, (y0 + y1) / 2))
ferris = _tagged(ferris, lambda *a: "out:fun"); carousel = _tagged(carousel, lambda *a: "out:fun"); balloon_stand = _tagged(balloon_stand, lambda *a: "out:fun")
sport = _tagged(sport, lambda *a: "out:sport"); playground = _tagged(playground, lambda *a: "out:play")
def plight(x, y, z, e, col, r=0.2): LIGHTS.append([x, -y, z, e, col, _zone_now[0] or _zone(x, y)])

# pass 1: night build, only to record where the night lights are
build_v3(True)
NIGHT_LIGHTS = list(LIGHTS); ROBOTS.clear(); CARS.clear(); TAG.clear(); _otree[0] = 0
# pass 2: the geometry at noon (the engine lights it; emission and lamps come on at night in the shader)
sc = build_v3(False)

def srgb(c): return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
def mat_info(m):
    if m is None: return (0.8, 0.8, 0.8, 0.0, 0.6, 0.0, 0)
    b = m.node_tree.nodes.get("Principled BSDF") if m.use_nodes else None
    if b is None: return (0.8, 0.8, 0.8, 0.0, 0.6, 0.0, 0)
    c = b.inputs["Base Color"].default_value; ec = b.inputs["Emission Color"].default_value; es = b.inputs["Emission Strength"].default_value
    emit = es if (ec[0] + ec[1] + ec[2]) > 0.05 else 0.0
    n = m.name.lower(); flag = 1 if ("water" in n or n.startswith("ocean") or "fw" == n) else 2 if "glass" in n else 0
    return (c[0], c[1], c[2], emit, b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value, flag)

class Buf:
    def __init__(self): self.v = bytearray(); self.i = bytearray(); self.meshes = []
    def add(self, name, objs, pivot=Vector((0, 0, 0)), drop_world=None):
        dg = bpy.context.evaluated_depsgraph_get(); key = {}; vb = bytearray(); ib = []; nv = 0
        lo = [1e9] * 3; hi = [-1e9] * 3
        for o in objs:
            e = o.evaluated_get(dg); me = e.to_mesh()
            if me is None: continue
            me.calc_loop_triangles()
            M = o.matrix_world if drop_world is None else drop_world @ o.matrix_world
            N = M.to_3x3().inverted_safe().transposed()
            cn = me.corner_normals
            mats = [mat_info(s.material) for s in o.material_slots] or [mat_info(None)]
            for t in me.loop_triangles:
                mi = mats[min(t.material_index, len(mats) - 1)]
                col = (max(0, min(255, round(srgb(mi[0]) * 255))), max(0, min(255, round(srgb(mi[1]) * 255))), max(0, min(255, round(srgb(mi[2]) * 255))), max(0, min(255, round(min(mi[3], 8) / 8 * 255))))
                prm = (round(max(0, min(1, mi[4])) * 255), round(max(0, min(1, mi[5])) * 255), mi[6] * 60, 0)
                for li in t.loops:
                    vi = me.loops[li].vertex_index
                    p = M @ me.vertices[vi].co - pivot
                    n = (N @ Vector(cn[li].vector)).normalized()
                    k = (round(p.x, 4), round(p.y, 4), round(p.z, 4), round(n.x * 127), round(n.y * 127), round(n.z * 127), col, prm)
                    j = key.get(k)
                    if j is None:
                        j = nv; key[k] = j; nv += 1
                        vb += struct.pack("<3f4b4B4B", p.x, p.y, p.z, k[3], k[4], k[5], 0, *col, *prm)
                        for a in range(3): lo[a] = min(lo[a], p[a]); hi[a] = max(hi[a], p[a])
                    ib.append(j)
            e.to_mesh_clear()
        self.meshes.append({"name": name, "v0": len(self.v), "nv": nv, "i0": len(self.i), "ni": len(ib), "lo": lo, "hi": hi, "pivot": list(pivot)})
        self.v += vb; self.i += struct.pack(f"<{len(ib)}I", *ib)
        print("MESH", name, nv, len(ib) // 3)

# PREVIEW (branch mothership-preview; the owner, 2026-12-24: "unlock the circle pattern in the center of city, let it free
# style too"): CITY_FREE=1 writes city-free.bin + city-free.json (today's lots) and city-freebig.json (bigger lots for
# bigger houses): the old town without its ring of lots, its nine avenues, its ring road and its four roads out. The globe
# plaza and its small ring stay; the streets and house places come from grow.py grow_free; the page lays them.
FREE = bool(os.environ.get("CITY_FREE"))
def top(o):
    while o.parent is not None: o = o.parent
    return o
if FREE:
    R_KEEP = R_IN + 0.5
    def _mid(o):
        c = sum((o.matrix_world @ Vector(q) for q in o.bound_box), Vector()) / 8; return math.hypot(c.x, c.y)
    gone = 0
    for o in [o for o in sc.objects if o.type == "MESH"]:
        t = top(o).name; nm = o.name.split(".")[0]
        if t.startswith("root-") or nm == "ground" or TAG.get(o.name, "static") != "static": continue
        if nm in ("outerwalk", "outer", "innergrass", "ave", "ln", "out", "lot") or _mid(o) > R_KEEP: bpy.data.objects.remove(o); gone += 1
    ROBOTS[:] = [r for r in ROBOTS if math.hypot(r[0], r[1]) < R_KEEP]; CARS[:] = [c for c in CARS if math.hypot(c["x"], c["y"]) < R_KEEP]
    NIGHT_LIGHTS[:] = [l for l in NIGHT_LIGHTS if l[5] != "static" or math.hypot(l[0], l[1]) < R_KEEP]
    print("FREE: ring pieces removed", gone, "robots", len(ROBOTS), "cars", len(CARS), "lights", len(NIGHT_LIGHTS))
buf = Buf()
objs = [o for o in sc.objects if o.type == "MESH"]
def base(o): return o.name.split(".")[0]
used = set()
# houses
houses = []
for k, s in enumerate(SPEC["buildings"]):
    hs = [o for o in objs if top(o).name == "root-" + s["id"]]
    hx, hy = pol(R_HOUSE, ANG[k])
    used.update(hs); buf.add("house:" + s["id"], hs, Vector((hx, -hy, 0)))
    houses.append({"id": s["id"], "x": hx, "y": -hy, "mesh": "house:" + s["id"]})
# the Free work hall (free_hall.py): its own mesh in its own space; the manifest gives its place, door and gate (engine coords)
hall_objs = [o for o in objs if top(o).name == "root-hall"]; HX, HY = HALL_TOWN
used.update(hall_objs); buf.add("hall", hall_objs, Vector((HX, -HY, 0)))
HALL = {"x": HX, "y": -HY, "door": [HX + HALL_DOOR[0], -HY + HALL_DOOR[1]], "gate": [HX, 0.48], "lot": HALL_LOT}
# moving parts, each in its pivot space
F = (13.6, 14.8, 2.6); C = (16.6, 11.2)
def take(names, near=None, rad=99):
    out = [o for o in objs if o not in used and base(o) in names and (near is None or math.hypot(o.matrix_world.translation.x - near[0], o.matrix_world.translation.y - near[1]) < rad)]
    used.update(out); return out
buf.add("ferris", take({"rim", "spoke", "hub"}), Vector((F[0], F[1], F[2])))
cabs = take({"cab"}); cabins = []
for c in cabs:
    p = c.matrix_world.translation; col = c.material_slots[0].material.name[3:] if c.material_slots else "#e74c3c"
    cabins.append({"x": p.x, "y": p.y, "z": p.z, "col": col})
seen = set()
for c in cabs:
    col = c.material_slots[0].material.name[3:]
    if col in seen: continue
    seen.add(col); buf.add("cabin:" + col, [c], c.matrix_world.translation.copy())
buf.add("carousel", take({"croof", "croofc", "ctop", "cpole", "horse"}, (C[0], C[1]), 2.0), Vector((C[0], C[1], 0)))
buf.add("globe", take({"globe", "land"}, (0, 0), 2.0), Vector((0, 0, 2.2)))
orbits = take({"orbit"}, (0, 0), 3.0)
for k, o in enumerate(orbits): buf.add(f"orbit{k}", [o], Vector((0, 0, 2.2)))
ZONES = {"out:river": [-1, 0], "out:fun": [1, 1], "out:park": [-1, -1], "out:sport": [1, -1], "out:play": [0, 1], "out:east": [1, 0]}   # the way each piece moves out (engine coords)
for z in list(ZONES) + ["scatter"]:
    zs = [o for o in objs if o not in used and TAG.get(o.name) == z]; used.update(zs); buf.add(z, zs)
buf.add("static", [o for o in objs if o not in used])

# prototypes for the grown town, made by the same builders and materials as the old town: unit blocks (x, y -0.5..0.5,
# z 0..1) the page stretches into ground, street, walk, lot, bank and water; trees (3 kinds, leafy ones in 3 shapes), a
# pond, a flower bed, a street lamp
def proto(name, fn):
    before = set(bpy.context.scene.collection.objects); fn()
    new = [o for o in set(bpy.context.scene.collection.objects) - before if o.type == "MESH"]; buf.add(name, new)
    for o in set(bpy.context.scene.collection.objects) - before: bpy.data.objects.remove(o)
for nm, mt in (("grass", mat("grass", "#9ccc78", 0.95)), ("road", mat("road", "#8f857b", 0.9)), ("walk", mat("walk", "#e6d9c4", 0.85)), ("line", mat("line", "#f4e7b0", 0.6)),
               ("lot", mat("lot", "#efdcbc", 0.85)), ("bank", mat("sandbank", "#d9c08f", 0.95)), ("water", mat("water", "#3f8fc7", 0.05, 0.2))):
    proto("u:" + nm, lambda mt=mt: box("u", mt, -0.5, -0.5, 0, 0.5, 0.5, 1))
for kind, shapes in ((0, 3), (1, 1), (2, 3)):
    for v in range(shapes): proto(f"tree:{kind}:{v}", lambda kind=kind: tree(0, 0, 1.0, kind))
proto("pond", lambda: pond(0, 0, 0.75, 0.5, False)); proto("bed", lambda: flower_bed(-0.5, -0.35, 0.5, 0.35)); proto("lamp", lambda: lamp_post(0, 0, False))
sys.path.insert(0, os.path.join(TOWN, "city3d")); import grow as GROW   # TOWN: the town scripts dir (ring_preview.py)
GSEG, GSLOT = GROW.grow(191)      # places for projects 10 to 200, in the order they are made (town coords; y flips below)

# prototypes: one car per colour and kind, one robot
protos = sorted({(c["col"], c["bus"]) for c in CARS})
for col, bus in protos:
    before = set(bpy.context.scene.collection.objects)
    CUR[0] = None; _car(0, 0, True, col, False, bus)
    new = [o for o in set(bpy.context.scene.collection.objects) - before if o.type == "MESH"]
    buf.add(f"car:{col}:{int(bus)}", new)
    for o in new: bpy.data.objects.remove(o)
before = set(bpy.context.scene.collection.objects)
w = mat("eve", "#f6f8fb", 0.18); v = mat("visor", "#0b0f18", 0.1); e = mat("eye", "#6fd3ff", 0.2, 0, "#6fd3ff")
ball("rb", w, 0, 0, 0.3, 0.11, 1, 1, 1.45); ball("rh", w, 0, 0, 0.5, 0.1, 1.05, 1.05, 0.78); ball("rv", v, 0.05, 0.05, 0.5, 0.07, 1, 1, 0.6)
ball("re", e, 0.095, 0.06, 0.505, 0.017); ball("re", e, 0.06, 0.095, 0.505, 0.017)
buf.add("robot", [o for o in set(bpy.context.scene.collection.objects) - before if o.type == "MESH"])

man = {"format": "pos f32x3, normal snorm8x4, colour unorm8x4 (sRGB, emit/8), params unorm8x4 (rough, metal, flag*60, -)", "stride": 24,
       "meshes": buf.meshes, "houses": houses, "robots": ROBOTS, "cars": CARS, "cabins": cabins,
       "lights": [[l[0], l[1], l[2], l[3], l[4]] for l in NIGHT_LIGHTS], "light_zone": [l[5] for l in NIGHT_LIGHTS], "zones": ZONES,
       "grow": {"segs": [[round(s[0], 3), round(-s[1], 3), round(s[2], 3), round(-s[3], 3)] for s in GSEG], "slots": [[round(x, 3), round(-y, 3), k] for (x, y, k) in GSLOT], "lot": GROW.LOT, "lamp": [0.95, 14, "#ffd08a"]},
       "hall": HALL, "extra_slots": [[-2.6, -17.4], [2.6, 17.6]], "rings": {"plaza": R_PLAZA, "inner": R_IN, "house": R_HOUSE, "outer": R_OUT, "half": H}, "ferris": list(F), "carousel": [C[0], C[1]],
       "vbytes": len(buf.v), "ibytes": len(buf.i)}
if FREE:
    open(os.path.join(OUTD, "city-free.bin"), "wb").write(bytes(buf.v) + bytes(buf.i))
    for nm, lot, hk in (("city-free", GROW.LOT, 1.0), ("city-freebig", 2.6, 1.45)):
        fs, fl = GROW.grow_free(120, lot=lot)
        man["grow"] = {"segs": [[round(s[0], 3), round(-s[1], 3), round(s[2], 3), round(-s[3], 3)] for s in fs], "slots": [[round(x, 3), round(-y, 3), k] for (x, y, k) in fl], "lot": lot, "lamp": [0.95, 14, "#ffd08a"]}
        man["free"] = True; man["housek"] = hk
        json.dump(man, open(os.path.join(OUTD, nm + ".json"), "w"), indent=0)
    print("DONE free export", len(buf.v), len(buf.i)); sys.exit(0)
open(os.path.join(OUTD, "city.bin"), "wb").write(bytes(buf.v) + bytes(buf.i))
json.dump(man, open(os.path.join(OUTD, "city.json"), "w"), indent=0)
print("DONE export", len(buf.v), len(buf.i), "robots", len(ROBOTS), "cars", len(CARS), "lights", len(NIGHT_LIGHTS))
