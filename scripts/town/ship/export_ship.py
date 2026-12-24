# Export the Sword mothership for our engine's 3D town (the owner, 2026-12-24: "I want the mothership is a 3D like the
# city"): the same vertex layout as city.bin (export_city.py: pos f32 x3, normal snorm8 x4, colour unorm8 x4 with
# emission / 8, params unorm8 x4; index u32). Meshes: "ship" (all that never moves, ship space: prow +x, z up, origin mid
# hull) and "ship:halo0..2" (the three astrolabe rings, each in the dome's pivot space, tilt baked in, so the engine turns
# them round z). Run: blender -b -P export_ship.py -- <town scripts dir> <spec.json> <out dir>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]; TOWN_, SPEC_, OUTD_ = argv[0], argv[1], argv[2]; KIND = argv[3] if len(argv) > 3 else "F"
D3 = os.path.join(TOWN_, "city3d"); HEREM = os.path.dirname(os.path.abspath(__file__))
sys.argv = [sys.argv[0], "--", TOWN_, SPEC_, OUTD_]
src = open(os.path.join(D3, "ring_preview.py"), encoding="utf-8").read().split("# ---------- the scene ----------")[0]
__file__ = os.path.join(D3, "cut_floor.py"); exec(src)
import bpy, bmesh
from mathutils import Matrix, Vector
exec(open(os.path.join(HEREM, "ship_kit.py"), encoding="utf-8").read()); exec(open(os.path.join(HEREM, "ship_kit2.py"), encoding="utf-8").read())
ex = open(os.path.join(D3, "export_city.py"), encoding="utf-8").read(); exec(ex[ex.index("def srgb(c)"):ex.index("buf = Buf()")])
sc = reset(); objs, info = build_ship2(KIND, True, (0, 0, 0), 0.0)
bpy.context.view_layer.update()
pro = info["protos"]; skip = set(pro["turret"]) | set(pro["radar"]) | set(info.get("copies", []))
for o in pro["turret"] + pro["radar"]: o.hide_render = False
rest = [o for o in objs if o.type == "MESH" and o not in skip]
buf = Buf(); buf.add("ship", rest); buf.add("ship:turret", pro["turret"]); buf.add("ship:radar", pro["radar"])
os.makedirs(OUTD_, exist_ok=True)
open(os.path.join(OUTD_, "ship-%s.bin" % KIND), "wb").write(bytes(buf.v) + bytes(buf.i))
man = {"vbytes": len(buf.v), "meshes": buf.meshes, "nozzles": info["nozzles"], "turrets": info["turrets"], "radars": info["radars"], "lights": info["lights"], "top": info["top"], "bottom": info["bottom"], "length": info["length"], "triangles": info["triangles"], "deco": info.get("deco"), "deco2": info.get("deco2")}
json.dump(man, open(os.path.join(OUTD_, "ship-%s.json" % KIND), "w"))
print("SHIP EXPORT", KIND, json.dumps({k: man[k] for k in ("vbytes", "triangles", "length")}), [(m["name"], m["nv"], m["ni"] // 3) for m in buf.meshes], len(info["turrets"]), "turrets", flush=True)
