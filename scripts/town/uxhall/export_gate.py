# Export the UI/UX Hall's gate hall for our engine's 3D town (the owner, 2026-12-25: "the UI/UX tower and hall is not here,
# apply it", "B. Build and push straight"): uxhall.bin + uxhall.json in the town mesh format (export_city.py). Meshes: see
# gate_kit.py; and the hall's leader, the checker, as 9 rigid parts on the shared skeleton (themed.py human):
# "w:checker:<part>". The apps' avatars are the house Leaders of shiphall.bin (one look per house).
# Run: blender -b -P export_gate.py -- <town scripts dir> <spec.json> <out dir>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]; TOWN_, SPEC_, OUTD_ = argv[0], argv[1], argv[2]
D3 = os.path.join(TOWN_, "city3d"); HEREM = os.path.dirname(os.path.abspath(__file__)); SHIPK = os.path.join(os.path.dirname(HEREM), "ship")
sys.argv = [sys.argv[0], "--", TOWN_, SPEC_, OUTD_]
src = open(os.path.join(D3, "ring_preview.py"), encoding="utf-8").read().split("# ---------- the scene ----------")[0]
__file__ = os.path.join(D3, "cut_floor.py"); exec(src)
import bpy, bmesh
from mathutils import Matrix, Vector
DY = {"PO": -0.92, "Leader": -0.46, "Dev": 0.0, "DBA": 0.46, "QA": 0.92}; SEAT = 0.2; TOP = {}; IN = 1.13
it = open(os.path.join(D3, "interiors.py"), encoding="utf-8").read(); it = it[:it.index("# ---------- the room plan")]
exec(it); exec(open(os.path.join(D3, "themed.py"), encoding="utf-8").read())
ex = open(os.path.join(D3, "export_city.py"), encoding="utf-8").read(); exec(ex[ex.index("def srgb(c)"):ex.index("buf = Buf()")])
sc = reset(); buf = Buf(); total = {}
# the hall's leader, the checker: a white coat over teal, glasses, a lanyard with a badge, a clipboard
CHECKER = dict(skin="#e2b48e", hair="#2a2019", hair_style="bun", top="#f4f2ee", top_kind="coat", under="#2f8f8a", pants="#2c2f3a", acc="#2f8f8a", extra=("glasses", "lanyard", "badge"), prop="clipboard", shoes="#1a1614")
def wipe():
    for o in list(bpy.context.scene.objects):
        if o.type == "MESH": bpy.data.objects.remove(o, do_unlink=True)
wipe(); parts = human("Hchecker", CHECKER); n = 0
for pn, objs in parts.items():
    for o in objs: o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
    bpy.context.view_layer.update(); buf.add("w:checker:%s" % pn, objs); n += buf.meshes[-1]["ni"] // 3
total["w:checker"] = n; wipe()
exec(open(os.path.join(SHIPK, "ship_kit.py"), encoding="utf-8").read()); exec(open(os.path.join(SHIPK, "ship_kit2.py"), encoding="utf-8").read())
tk = open(os.path.join(HEREM, "tower_kit.py"), encoding="utf-8").read(); exec(tk[:tk.index("def islet(")])
exec(open(os.path.join(HEREM, "gate_kit.py"), encoding="utf-8").read())
root = bpy.data.objects.new("uxhall", None); bpy.context.scene.collection.objects.link(root)
for name, build in (("uxhall", ux_base), ("uxhall:wall", ux_wall), ("uxhall:low", ux_low), ("uxhall:lamp", ux_lamp), ("uxhall:slamp", ux_slamp), ("uxhall:tile", ux_tile), ("uxhall:tile:s", ux_tile_s)):
    S = ux_mats(name.replace(":", "-")); build(S); objs = ux_done(S, root)
    bpy.context.view_layer.update(); buf.add(name, objs); total[name] = buf.meshes[-1]["ni"] // 3
    for o in objs: bpy.data.objects.remove(o, do_unlink=True)
os.makedirs(OUTD_, exist_ok=True)
open(os.path.join(OUTD_, "uxhall.bin"), "wb").write(bytes(buf.v) + bytes(buf.i))
man = {"vbytes": len(buf.v), "meshes": buf.meshes, "rig": RIG, "triangles": total, **ux_info()}
json.dump(man, open(os.path.join(OUTD_, "uxhall.json"), "w"))
print("UXHALL EXPORT", json.dumps(total), "bytes", len(buf.v) + len(buf.i), [(m["name"], [round(v, 2) for v in m["lo"]], [round(v, 2) for v in m["hi"]]) for m in buf.meshes if m["name"].startswith("uxhall")], flush=True)
