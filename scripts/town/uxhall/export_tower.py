# Export one UI/UX Hall watchtower for our engine's 3D town, in city.bin's vertex layout (export_city.py). Meshes: "tower"
# (all that never moves; origin = islet middle, z up) and "tower:head" (the lamp head, origin = the lamp point, emitter +x).
# Run: blender -b -P export_tower.py -- <town scripts dir> <spec.json> <out dir> <A|B|C>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]; TOWN_, SPEC_, OUTD_, KIND = argv[0], argv[1], argv[2], argv[3]
D3 = os.path.join(TOWN_, "city3d"); HEREM = os.path.dirname(os.path.abspath(__file__)); SHIPK = os.path.join(os.path.dirname(HEREM), "ship")
sys.argv = [sys.argv[0], "--", TOWN_, SPEC_, OUTD_]
src = open(os.path.join(D3, "ring_preview.py"), encoding="utf-8").read().split("# ---------- the scene ----------")[0]
__file__ = os.path.join(D3, "cut_floor.py"); exec(src)
import bpy, bmesh
from mathutils import Matrix, Vector
exec(open(os.path.join(SHIPK, "ship_kit.py"), encoding="utf-8").read()); exec(open(os.path.join(SHIPK, "ship_kit2.py"), encoding="utf-8").read())
exec(open(os.path.join(HEREM, "tower_kit.py"), encoding="utf-8").read())
ex = open(os.path.join(D3, "export_city.py"), encoding="utf-8").read(); exec(ex[ex.index("def srgb(c)"):ex.index("buf = Buf()")])
sc = reset(); body, head, info = build_tower(KIND)
bpy.context.view_layer.update()
buf = Buf(); buf.add("tower", body); buf.add("tower:head", head)
os.makedirs(OUTD_, exist_ok=True)
open(os.path.join(OUTD_, "tower-%s.bin" % KIND), "wb").write(bytes(buf.v) + bytes(buf.i))
man = {"vbytes": len(buf.v), "meshes": buf.meshes, "lamp": list(info["lamp"]), "top": info["top"], "ray": info["ray"], "triangles": info["triangles"]}
json.dump(man, open(os.path.join(OUTD_, "tower-%s.json" % KIND), "w"))
print("TOWER EXPORT", KIND, json.dumps({k: man[k] for k in ("vbytes", "triangles", "top", "lamp")}), [(m["name"], m["nv"], m["ni"] // 3, [round(v, 2) for v in m["lo"]], [round(v, 2) for v in m["hi"]]) for m in buf.meshes], flush=True)
