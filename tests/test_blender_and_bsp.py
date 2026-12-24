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
# Exercise clean unregister -> register lifecycle (zero leaked handlers/menus/props!)
mapmodeltools.unregister()
mapmodeltools.register()

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scfg = scene.mmt_settings
scfg.game = "kingpin"
scfg.map_format = "valve220"
scfg.gamedir = {str(gamedir)!r}
scfg.scale = 32.0
scfg.sky = "sr"
scfg.map_message = "Blend2Map Showcase\\\\nBoilerRoom"
scfg.minlight = "0.08"
scfg.minlight_color = "190 210 255"
scfg.fogdensity = "0.0002"
scfg.fogval = "0.18 0.20 0.24"
scfg.wrap_skybox = True
scfg.skybox_pad = 192.0
scfg.add_default_spawn = False

from mapmodeltools.flags import CONTENTS_ORIGIN, SURF_LIGHT, SURF_NODRAW, to_i32
from mapmodeltools.blender_addon.utils import get_obj_kv_dict, get_obj_spawnflags, set_obj_classname, set_obj_kv

# Exercise Quake grid + UV Lock setup operator
assert bpy.ops.mapmodeltools.setup_quake_grid(preset="METRIC_32", grid_units="16") == {{"FINISHED"}}
assert scfg.scale == 32.0 and scfg.grid_snap == 16.0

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

# 1b. Per-Face Override test in real Edit Mode (set top face SURF_LIGHT value=240 + UV World Box / Fit / Flow!)
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(3.0, -1.5, 0.5))
crate = bpy.context.active_object
crate.name = "CratePerFace"
crate.data.materials.append(mat_wall)
bpy.context.view_layer.objects.active = crate
bpy.ops.object.mode_set(mode="EDIT")
bm_c = bmesh.from_edit_mesh(crate.data)
bm_c.faces.ensure_lookup_table()
for f in bm_c.faces:
    f.select = (f.normal.z > 0.9)
    if f.select:
        bm_c.faces.active = f
bmesh.update_edit_mesh(crate.data)
assert bpy.ops.mapmodeltools.set_face_value(value=240, also_set_surf_light=True) == {{"FINISHED"}}
assert bpy.ops.mapmodeltools.uv_world_box(scale_u=1.0, scale_v=1.0) == {{"FINISHED"}}
assert bpy.ops.mapmodeltools.uv_fit(axis="BOTH") == {{"FINISHED"}}
assert bpy.ops.mapmodeltools.uv_transform(action="ROT90") == {{"FINISHED"}}
assert bpy.ops.mapmodeltools.uv_aim_flow(mode="DOWN") == {{"FINISHED"}}
# Also mark bottom face NODRAW via per-face preset without creating extra custom material!
for f in bm_c.faces:
    f.select = (f.normal.z < -0.9)
    if f.select:
        bm_c.faces.active = f
bmesh.update_edit_mesh(crate.data)
assert bpy.ops.mapmodeltools.toggle_face_flag(flag_kind="SURFACE", bit_i32=to_i32(SURF_NODRAW)) == {{"FINISHED"}}
bpy.ops.object.mode_set(mode="OBJECT")

# 1c. Anti-Snag Glide Skirt around CratePerFace
assert bpy.ops.mapmodeltools.create_glide_skirt() == {{"FINISHED"}}

# 1d. Parent-Child Multi-Brush func_door_rotating + Origin Brush at Pivot + Spawnflags!
bpy.ops.mesh.primitive_cube_add(size=1.0, location=(-2.0, 2.0, 1.5))
door = bpy.context.active_object
door.name = "HingedDoor"
door.scale = (1.5, 0.2, 3.0)
bpy.ops.object.transform_apply(scale=True)
door.data.materials.append(mat_wall)
set_obj_classname(door, "func_door_rotating")
set_obj_kv(door, "distance", "90")
set_obj_kv(door, "speed", "120")
assert bpy.ops.mapmodeltools.toggle_spawnflag(bit_i32=32) == {{"FINISHED"}}  # Toggle
assert bpy.ops.mapmodeltools.toggle_spawnflag(bit_i32=2) == {{"FINISHED"}}   # Reverse
assert get_obj_spawnflags(door) == 34
assert bpy.ops.mapmodeltools.add_origin_brush() == {{"FINISHED"}}

# 1e. Non-exported Player Scale Reference guide (MUST NOT appear in exported .map!)
assert bpy.ops.mapmodeltools.spawn_player_scale_ref() == {{"FINISHED"}}

# 1f. Spawn real Kingpin entities via MMT_OT_spawn_entity (checks safe defaults!)
scene.cursor.location = (1.0, 1.0, 0.5)
assert bpy.ops.mapmodeltools.spawn_entity(classname="dm_cashspawn") == {{"FINISHED"}}
cash_obj = bpy.context.active_object
assert get_obj_kv_dict(cash_obj).get("type") == "cashroll"
scene.cursor.location = (0.0, 0.0, 2.8)
assert bpy.ops.mapmodeltools.spawn_entity(classname="lightflare") == {{"FINISHED"}}
flare_obj = bpy.context.active_object
assert get_obj_spawnflags(flare_obj) & 2
scene.cursor.location = (-1.0, -1.0, 0.5)
assert bpy.ops.mapmodeltools.spawn_entity(classname="props_steam_machine") == {{"FINISHED"}}
steam_obj = bpy.context.active_object
assert get_obj_kv_dict(steam_obj).get("angles") == "0 0 1"

# 1g. Link Target -> Targetname test (trigger_relay -> HingedDoor)
scene.cursor.location = (-1.5, 1.5, 1.0)
assert bpy.ops.mapmodeltools.spawn_entity(classname="trigger_relay") == {{"FINISHED"}}
relay_obj = bpy.context.active_object
for o in bpy.context.selected_objects:
    o.select_set(False)
relay_obj.select_set(True)
door.select_set(True)
bpy.context.view_layer.objects.active = door
assert bpy.ops.mapmodeltools.link_target(link_key="target") == {{"FINISHED"}}
assert get_obj_kv_dict(relay_obj)["target"] == get_obj_kv_dict(door)["targetname"]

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

# Run live Scene Validator BEFORE exporting -> must report 0 errors!
assert bpy.ops.mapmodeltools.validate_scene() == {{"FINISHED"}}
val_errs = [it for it in scfg.validation_items if it.severity == "ERROR"]
assert not val_errs, f"Unexpected scene validation errors: {{[(e.code, e.message) for e in val_errs]}}"

# Test visibility filters toggle cleanly off & back on
assert bpy.ops.mapmodeltools.apply_visibility_filters(filter_kind="CLIP") == {{"FINISHED"}}
assert bpy.ops.mapmodeltools.apply_visibility_filters(filter_kind="CLIP") == {{"FINISHED"}}

# Test Leak Pointfile (.pts) loader
pts_file = Path({str(out_dir)!r}) / "fake_leak.pts"
pts_file.write_text("0 0 32\\n64 0 32\\n128 64 96\\n", encoding="utf-8")
assert bpy.ops.mapmodeltools.load_leak_pointfile(filepath=str(pts_file)) == {{"FINISHED"}}
assert bpy.data.objects.get("MMT_LEAK_POINTFILE") is not None
assert bpy.data.objects["MMT_LEAK_POINTFILE"].mmt_obj.export_enabled is False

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

# Verify fast bsputil entity-only patch on the compiled BSP!
assert scfg.last_compiled_bsp == str(out_bsp)
assert bpy.ops.mapmodeltools.patch_bsp_entities() == {{"FINISHED"}}

# Verify Valve-220 .map contains per-face light=240, bundled 2-brush func_door_rotating w/ spawnflags 34, and NO PlayerScaleRef!
from mapmodeltools.map_parser import parse_map_file as _pmf
p_v220 = _pmf(v220_map)
rot_doors = [e for e in p_v220.entities if e.classname == "func_door_rotating"]
assert len(rot_doors) == 1 and len(rot_doors[0].brushes) == 2, f"Expected 1 bundled door w/ origin brush, got {{len(rot_doors)}}"
assert rot_doors[0].properties.get("spawnflags") == "34"
assert any(f.value == 240 and (f.surface & SURF_LIGHT) for e in p_v220.entities for b in e.brushes for f in b.faces), "Lost per-face SURF_LIGHT value=240!"

# Now clear scene and test lossless .map Import (split_brushes=False!) -> Re-Export + Prefab Stamp + .bsp Import!
bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.import_scene.mapmodeltools_map(filepath=str(v220_map), gamedir={str(gamedir)!r}, scale=1.0/32.0, split_brushes=False) == {{"FINISHED"}}
assert bpy.context.scene.mmt_settings.minlight == "0.08", f"Lost _minlight: {{bpy.context.scene.mmt_settings.minlight!r}}"
assert bpy.context.scene.mmt_settings.minlight_color == "190 210 255"
assert bpy.context.scene.mmt_settings.fogdensity == "0.0002"
# Re-export the merged worldspawn mesh -> mmt_brush_id + per-face overrides MUST survive losslessly!
rt_map = Path({str(out_dir)!r}) / "test_scene_roundtrip.map"
assert bpy.ops.export_scene.mapmodeltools_map(filepath=str(rt_map), game="kingpin", map_format="valve220", scale=32.0, wrap_skybox=False) == {{"FINISHED"}}
p_rt = _pmf(rt_map)
assert any(f.value == 240 and (f.surface & SURF_LIGHT) for e in p_rt.entities for b in e.brushes for f in b.faces), "Lost per-face SURF_LIGHT value=240 across .map -> .blend -> .map!"
assert p_rt.brush_count <= p_v220.brush_count + 2, f"Round-trip brush explosion! orig={{p_v220.brush_count}}, rt={{p_rt.brush_count}}"
assert p_rt.entities[0].classname == "worldspawn" and len(p_rt.entities[0].brushes) >= 6, "worldspawn structural hull was wrongly promoted away from worldspawn!"

# Verify Stamp Prefab does NOT overwrite worldspawn _minlight!
bpy.context.scene.mmt_settings.minlight = "0.12"
bpy.context.scene.cursor.location = (10.0, 0.0, 0.0)
assert bpy.ops.mapmodeltools.stamp_prefab(filepath=str(v220_map)) == {{"FINISHED"}}
assert bpy.context.scene.mmt_settings.minlight == "0.12", "stamp_prefab clobbered worldspawn _minlight!"

bpy.ops.wm.read_factory_settings(use_empty=True)
assert bpy.ops.import_scene.mapmodeltools_bsp(filepath=str(out_bsp), gamedir={str(gamedir)!r}, scale=1.0/32.0) == {{"FINISHED"}}
assert bpy.context.scene.mmt_settings.minlight == "0.08", f"Lost _minlight from BSP: {{bpy.context.scene.mmt_settings.minlight!r}}"
assert bpy.context.scene.mmt_settings.minlight_color == "190 210 255"
assert len([o for o in bpy.context.scene.objects if o.type == "MESH"]) >= 1

print("[PASS] Blender 4.3 Add-on v0.2.0 FULL TrenchBroom-parity Export/Import/Face-Flags/Origin-Bundle/UVs/Validator/bsputil/Prefab round-trip!")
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
