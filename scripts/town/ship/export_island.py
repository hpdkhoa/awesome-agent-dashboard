# Export the island props (island_kit.py) in the town mesh format (export_city.py: pos f32 x3, normal snorm8 x4, colour
# unorm8 x4 with emission / 8, params unorm8 x4; index u32) as island.bin + island.json.
# Run: blender -b -P export_island.py -- <town scripts dir> <spec.json> <out dir>
import sys, os, math, json, struct
argv = sys.argv[sys.argv.index("--") + 1:]; TOWN_, SPEC_, OUTD_ = argv[0], argv[1], argv[2]
D3 = os.path.join(TOWN_, "city3d"); HEREM = os.path.dirname(os.path.abspath(__file__))
sys.argv = [sys.argv[0], "--", TOWN_, SPEC_, OUTD_]
src = open(os.path.join(D3, "ring_preview.py"), encoding="utf-8").read().split("# ---------- the scene ----------")[0]
__file__ = os.path.join(D3, "cut_floor.py"); exec(src)
import bpy, bmesh
from mathutils import Matrix, Vector
exec(open(os.path.join(HEREM, "ship_kit.py"), encoding="utf-8").read()); exec(open(os.path.join(HEREM, "ship_kit2.py"), encoding="utf-8").read()); exec(open(os.path.join(HEREM, "island_kit.py"), encoding="utf-8").read())
ex = open(os.path.join(D3, "export_city.py"), encoding="utf-8").read(); exec(ex[ex.index("def srgb(c)"):ex.index("buf = Buf()")])
sc = reset(); MM = island_mats(); buf = Buf(); total = 0
root = bpy.data.objects.new("island", None); bpy.context.scene.collection.objects.link(root)
for (name, build, pivot) in PROPS:
    S = {k: Mesh("%s-%s" % (name, k), m) for k, m in MM.items()}; S["roof"] = S["roof_s"]; S["trim"] = S["stone"]; S["gold"] = S["gold_s"]
    build(S); objs = []; seen = set()
    for k, m in S.items():
        if id(m) in seen: continue
        seen.add(id(m))
        if not len(m.bm.faces): m.bm.free(); continue
        if k not in NORECALC: bmesh.ops.recalc_face_normals(m.bm, faces=m.bm.faces[:])
        o = m.done(root)
        if k.endswith("_s") or (k in NORECALC and name in ("hill", "mount")): o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        objs.append(o)
    bpy.context.view_layer.update(); buf.add(name, objs); total += buf.meshes[-1]["ni"] // 3
    for o in objs: bpy.data.objects.remove(o, do_unlink=True)
os.makedirs(OUTD_, exist_ok=True)
open(os.path.join(OUTD_, "island.bin"), "wb").write(bytes(buf.v) + bytes(buf.i))
json.dump({"vbytes": len(buf.v), "meshes": buf.meshes, "triangles": total}, open(os.path.join(OUTD_, "island.json"), "w"))
print("ISLAND EXPORT", len(buf.meshes), "meshes", total, "triangles", flush=True)
