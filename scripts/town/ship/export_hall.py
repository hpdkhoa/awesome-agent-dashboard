# Export the Report mothership's great hall for our engine's 3D town (the owner, 2026-12-25: "The hall inside the ship, the
# Report tag, tap and fly-in on the ship" / "do it"): shiphall.bin + shiphall.json in the town mesh format (export_city.py:
# pos f32 x3, normal snorm8 x4, colour unorm8 x4 with emission / 8, params unorm8 x4; index u32).
# Meshes: "hall" (always drawn), "hall:wall:N|S|E|W" (a wall whole; the page leaves out the ones nearest the camera),
# "hall:pane", "hall:pad", "hall:cloth" (one bay's window, floor pad and banner, white: the page tints them in the
# project's colour), "hall:blk", "hall:ring" (the map table's lights), and the people as 9 rigid parts each on the shared
# skeleton (themed.py human): "w:<house id>:<part>" = the Leader of that house, "w:admiral:<part>" = the Report leader.
# Run: blender -b -P export_hall.py -- <town scripts dir> <spec.json> <out dir>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]; TOWN_, SPEC_, OUTD_ = argv[0], argv[1], argv[2]
D3 = os.path.join(TOWN_, "city3d"); HEREM = os.path.dirname(os.path.abspath(__file__))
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
# the Report leader: an old admiral in a dark coat, a peaked cap, gold epaulettes and a sash, a scroll in his hand
ADMIRAL = dict(skin="#d8a27a", hair="#d8d4cc", hair_style="short", top="#14182a", top_kind="coat", under="#f4f0e6", pants="#14182a", acc="#e0ae3c", hat="#14182a",
               extra=("peaked_cap", "epaulettes", "sash", "beard"), prop="scroll", boots=True, shoes="#1a1614")
def wipe():
    for o in list(bpy.context.scene.objects):
        if o.type == "MESH": bpy.data.objects.remove(o, do_unlink=True)
for who, look in [(h, PEOPLE[h]["Leader"]) for h in PEOPLE] + [("admiral", ADMIRAL)]:
    wipe(); parts = human("H" + who, look); n = 0
    for pn, objs in parts.items():
        for o in objs: o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        bpy.context.view_layer.update(); buf.add("w:%s:%s" % (who, pn), objs); n += buf.meshes[-1]["ni"] // 3
    total["w:" + who] = n
wipe()
exec(open(os.path.join(HEREM, "ship_kit.py"), encoding="utf-8").read()); exec(open(os.path.join(HEREM, "ship_kit2.py"), encoding="utf-8").read()); exec(open(os.path.join(HEREM, "hall_kit.py"), encoding="utf-8").read())
root = bpy.data.objects.new("shiphall", None); bpy.context.scene.collection.objects.link(root)
for hn, hd in (("hall", HALL1), ("hall2", HALL2)):
  hall_set(hd)
  for name, build in ((hn, hall_base), (hn + ":wall:N", lambda S: hall_wall_long(S, 1)), (hn + ":wall:S", lambda S: hall_wall_long(S, -1)), (hn + ":wall:E", hall_wall_E), (hn + ":wall:W", hall_wall_W)) + \
                     ((("hall:pane", hall_pane), ("hall:pad", hall_pad), ("hall:cloth", hall_cloth), ("hall:blk", hall_blk), ("hall:ring", hall_ring)) if hn == "hall" else ()):
    S = hall_mats(name.replace(":", "-")); build(S); objs, tris = hall_done(S, root)
    bpy.context.view_layer.update(); buf.add(name, objs); total[name] = buf.meshes[-1]["ni"] // 3
    for o in objs: bpy.data.objects.remove(o, do_unlink=True)
hall_set(HALL1)
os.makedirs(OUTD_, exist_ok=True)
open(os.path.join(OUTD_, "shiphall.bin"), "wb").write(bytes(buf.v) + bytes(buf.i))
man = {"vbytes": len(buf.v), "meshes": buf.meshes, "rig": RIG, "people": [h for h in PEOPLE] + ["admiral"], "triangles": total, **hall_info()}
json.dump(man, open(os.path.join(OUTD_, "shiphall.json"), "w"))
print("HALL EXPORT", json.dumps(total), "bytes", len(buf.v) + len(buf.i), flush=True)
