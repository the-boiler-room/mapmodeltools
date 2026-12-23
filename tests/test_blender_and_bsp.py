"""End-to-end integration test exercising real Blender 4.3, ericw-tools 2.0, check_kingpin_map.py, and live BSPs."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mapmodeltools.cli import find_blender_executable
from mapmodeltools.compiler import find_ericw_tools
from mapmodeltools.converter import ConvertOptions, convert_file
from mapmodeltools.map_parser import parse_map_file


def _blender_build_and_test_script(out_dir: Path, gamedir: Path, addon_root: Path) -> str:
    return f"""
import sys, math
from pathlib import Path
sys.path.insert(0, {str(addon_root)!r})
import bpy, bmesh

import mapmodeltools
mapmodeltools.register()

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scfg = scene.mmt_settings
scfg.game = "kingpin"
scfg.map_format = "valve220"
scfg.gamedir = {str(gamedir)!r}
scfg.scale = 32.0
scfg.sky = "sr"
scfg.map_message = "Blend2Map Showcase\\nBoilerRoom"
scfg.minlight = "0.08"
scfg.minlight_color = "190 210 255"
scfg.fogdensity = "0.0002"
scfg.fogval = "0.18 0.20 0.24"
scfg.wrap_skybox = True
scfg.skybox_pad = 192.0
scfg.add_default_spawn = False

def make_mat(name, tex_override, preset="SOLID_DETAIL"):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    mat.mmt_mat.texture_override = tex_override
    mat.mmt_mat.preset = preset
    from mapmodeltools.flags import KINGPIN_MATERIAL_PRESETS
    p = KINGPIN_MATERIAL_PRESETS[preset]
    mat.mmt_mat.apply_masks(p.contents, p.surface, p.value)
    return mat

mat_floor = make_mat("floor_mat", "cereal/granite_top", "STRUCTURAL")
mat_wall = make_mat("wall_mat", "cereal/kitchen_tile", "SOLID_DETAIL")
mat_arch = make_mat("arch_mat", "cereal/porcelain", "SOLID_DETAIL")
mat_lamp = make_mat("lamp_mat", "cereal/pendant_bulb", "LIGHT_FIXTURE")

# 1. Floor slab (structural 12m x 12m x 0.5m = 384u x 384u x 16u)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.0, -0.25))
floor = bpy.context.active_object
floor.name = "FloorSlab"
floor.scale = (12.0, 12.0, 0.5)
bpy.ops.object.transform_apply(scale=True)
floor.data.materials.append(mat_floor)
floor.mmt_obj.brush_role = "STRUCTURAL"

# 2. Concave L-shaped architectural wall (tests automatic reflex-edge BSP concave decomposition!)
me_l = bpy.data.meshes.new("ConcaveLWall")
bm = bmesh.new()
pts = [(-4.0, -4.0), (4.0, -4.0), (4.0, -2.5), (-2.5, -2.5), (-2.5, 4.0), (-4.0, 4.0)]
bot = [bm.verts.new((x, y, 0.0)) for x, y in pts]
top = [bm.verts.new((x, y, 4.0)) for x, y in pts]
bm.faces.new(list(reversed(bot)))
bm.faces.new(top)
for i in range(len(pts)):
    j = (i + 1) % len(pts)
    bm.faces.new([bot[i], bot[j], top[j], top[i]])
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
uv_l = bm.loops.layers.uv.new("UVMap")
for f in bm.faces:
    for loop in f.loops:
        co = loop.vert.co
        loop[uv_l].uv = ((co.x + co.y) * 0.25, co.z * 0.25)
bm.to_mesh(me_l)
bm.free()
obj_l = bpy.data.objects.new("ConcaveLWall", me_l)
scene.collection.objects.link(obj_l)
obj_l.data.materials.append(mat_wall)
obj_l.mmt_obj.brush_role = "DETAIL"
obj_l.mmt_obj.decompose_mode = "AUTO"

# 3. Smooth Phong 12-sided column (tests automatic func_group _phong 1!)
bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=0.6, depth=4.0, location=(2.5, 2.0, 2.0))
cyl = bpy.context.active_object
cyl.name = "SmoothColumn"
for p in cyl.data.polygons:
    p.use_smooth = True
cyl.data.materials.append(mat_arch)
cyl.mmt_obj.brush_role = "DETAIL"
cyl.mmt_obj.phong_angle = 70.0

# 4. Wall sconce light fixture using Trickle's CONTENTS_WINDOW shadow-free preset!
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, -2.3, 2.5))
lamp = bpy.context.active_object
lamp.name = "WallSconce"
lamp.scale = (0.4, 0.25, 0.6)
bpy.ops.object.transform_apply(scale=True)
lamp.data.materials.append(mat_lamp)

# 5. Blender Point Light + Player Spawn Empty
ldata = bpy.data.lights.new("WarmFill", type="POINT")
ldata.energy = 160.0
ldata.color = (1.0, 0.92, 0.82)
lobj = bpy.data.objects.new("WarmFill", ldata)
lobj.location = (0.0, 0.0, 3.0)
scene.collection.objects.link(lobj)

sp = bpy.data.objects.new("info_player_start", None)
sp.location = (1.5, -0.5, 1.0)
scene.collection.objects.link(sp)

dm = bpy.data.objects.new("info_player_deathmatch", None)
dm.location = (2.0, -1.0, 1.0)
scene.collection.objects.link(dm)

# Save .blend, export Valve-220 .map, export Standard Q2 .map, AND export compiled .bsp directly!
blend_path = Path({str(out_dir)!r}) / "test_scene.blend"
v220_map = Path({str(out_dir)!r}) / "test_scene_v220.map"
std_map = Path({str(out_dir)!r}) / "test_scene_std.map"
out_bsp = Path({str(out_dir)!r}) / "test_scene_direct.bsp"

bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
assert bpy.ops.export_scene.mapmodeltools_map(filepath=str(v220_map), game="kingpin", map_format="valve220", scale=32.0, wrap_skybox=True) == {{"FINISHED"}}
assert bpy.ops.export_scene.mapmodeltools_map(filepath=str(std_map), game="kingpin", map_format="standard", scale=32.0, wrap_skybox=True) == {{"FINISHED"}}
assert bpy.ops.export_scene.mapmodeltools_bsp(filepath=str(out_bsp), game="kingpin", map_format="valve220", bsp_format="ibsp", compile_quality="fast", scale=32.0, wrap_skybox=True, add_default_spawn=True) == {{"FINISHED"}}
assert out_bsp.is_file() and out_bsp.stat().st_size > 1000

# Now clear scene and test BOTH .map importer AND .bsp importer + metadata round-trip!
bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.import_scene.mapmodeltools_map(filepath=str(v220_map), gamedir={str(gamedir)!r}, scale=1.0/32.0) == {{"FINISHED"}}
assert bpy.context.scene.mmt_settings.minlight == "0.08", f"Lost _minlight: {{bpy.context.scene.mmt_settings.minlight!r}}"
assert bpy.context.scene.mmt_settings.minlight_color == "190 210 255"
assert bpy.context.scene.mmt_settings.fogdensity == "0.0002"
assert len([o for o in bpy.context.scene.objects if o.type == "MESH"]) >= 1
assert len([o for o in bpy.context.scene.objects if o.type == "LIGHT"]) >= 1

bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.import_scene.mapmodeltools_bsp(filepath=str(out_bsp), gamedir={str(gamedir)!r}, scale=1.0/32.0) == {{"FINISHED"}}
assert bpy.context.scene.mmt_settings.minlight == "0.08", f"Lost _minlight from BSP: {{bpy.context.scene.mmt_settings.minlight!r}}"
assert bpy.context.scene.mmt_settings.minlight_color == "190 210 255"
assert len([o for o in bpy.context.scene.objects if o.type == "MESH"]) >= 1

print("[PASS] Blender 4.3 Add-on full Export(.map v220/std + .bsp) & Import(.map + .bsp) + _minlight transfer!")
"""


def run_integration() -> None:
    blender_exe = find_blender_executable()
    tools = find_ericw_tools()
    if blender_exe is None:
        print("[SKIP] Blender not found.")
        return
    if tools["qbsp"] is None:
        print("[SKIP] ericw-tools not found.")
        return

    gd_env = os.getenv("MMT_TEST_GAMEDIR", "").strip()
    gamedir = Path(gd_env) if (gd_env and Path(gd_env).is_dir()) else None
    chk_env = os.getenv("MMT_TEST_CHECK_MAP", "").strip()
    check_script = Path(chk_env) if (chk_env and Path(chk_env).is_file()) else None

    with tempfile.TemporaryDirectory() as td:
        out_dir = Path(td)
        py_script = out_dir / "run_blender_e2e.py"
        py_script.write_text(_blender_build_and_test_script(out_dir, gamedir or out_dir, ROOT), encoding="utf-8")

        res = subprocess.run(
            [str(blender_exe), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(py_script)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
        print(res.stdout[-2500:])
        if res.returncode != 0:
            print(res.stderr[-2500:], file=sys.stderr)
            raise SystemExit(res.returncode)

        v220_map = out_dir / "test_scene_v220.map"
        direct_bsp = out_dir / "test_scene_direct.bsp"
        blend_file = out_dir / "test_scene.blend"

        # Lint exported .map and compiled .bsp with check_kingpin_map.py if MMT_TEST_CHECK_MAP is provided
        if check_script is not None and check_script.is_file():
            for args in (
                ["check-map", str(v220_map), "--strict-vanilla"] + (["--gamedir", str(gamedir)] if gamedir else []),
                ["check-bsp", str(direct_bsp)],
            ):
                chk = subprocess.run([sys.executable, "-B", str(check_script), *args], capture_output=True, text=True)
                print(chk.stdout)
                assert chk.returncode == 0, f"check_kingpin_map failed: {chk.stdout}\n{chk.stderr}"

        # Exercise Universal Converter matrix pairs!
        # 1) bsp -> obj
        r_b2o = convert_file(direct_bsp, out_dir / "from_bsp.obj", ConvertOptions(gamedir=gamedir, copy_textures=bool(gamedir)))
        assert r_b2o.ok and (out_dir / "from_bsp.obj").is_file(), r_b2o.summary
        # 2) bsp -> map (LUMP_BRUSHES decompiler!)
        r_b2m = convert_file(direct_bsp, out_dir / "from_bsp.map", ConvertOptions(map_format="valve220"))
        assert r_b2m.ok and (out_dir / "from_bsp.map").is_file(), r_b2m.summary
        decomp_sc = parse_map_file(out_dir / "from_bsp.map")
        assert decomp_sc.brush_count >= 10
        assert decomp_sc.entities[0].properties.get("_minlight") == "0.08"
        # 3) bsp -> blend
        r_b2bl = convert_file(direct_bsp, out_dir / "from_bsp.blend", ConvertOptions(gamedir=gamedir, blender_exe=blender_exe))
        assert r_b2bl.ok and (out_dir / "from_bsp.blend").is_file(), r_b2bl.summary
        # 4) blend -> obj
        r_bl2o = convert_file(blend_file, out_dir / "from_blend.obj", ConvertOptions(blender_exe=blender_exe))
        assert r_bl2o.ok and (out_dir / "from_blend.obj").is_file(), r_bl2o.summary
        # 5) obj -> blend
        r_o2bl = convert_file(out_dir / "from_bsp.obj", out_dir / "from_obj.blend", ConvertOptions(blender_exe=blender_exe))
        assert r_o2bl.ok and (out_dir / "from_obj.blend").is_file(), r_o2bl.summary
        # 6) Optional real-world BSP stress test when MMT_TEST_BSP is set
        extra_bsp_env = os.getenv("MMT_TEST_BSP", "").strip()
        if extra_bsp_env and Path(extra_bsp_env).is_file():
            extra_bsp = Path(extra_bsp_env)
            rc1 = convert_file(extra_bsp, out_dir / "stress.obj", ConvertOptions(gamedir=gamedir))
            assert rc1.ok, rc1.summary
            rc2 = convert_file(extra_bsp, out_dir / "stress_decompiled.map", ConvertOptions(map_format="valve220"))
            assert rc2.ok, rc2.summary
            print(f"[PASS] Real-world stress test on {extra_bsp.name} -> .obj + decompiled .map!")

    print("ALL BLENDER 4.3 + ERICW-TOOLS + UNIVERSAL MATRIX INTEGRATION TESTS PASSED!")


if __name__ == "__main__":
    run_integration()
