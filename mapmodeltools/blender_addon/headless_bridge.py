"""Headless Blender bridge invoked via `blender --background ... --python headless_bridge.py -- --task-json <file>`."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Ensure repo parent dir is importable inside Blender's bundled Python
_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

import bpy  # noqa: E402

from mapmodeltools.blender_addon import register as mmt_register  # noqa: E402
from mapmodeltools.blender_addon.scene_extract import extract_blender_scene  # noqa: E402
from mapmodeltools.blender_addon.scene_import import import_bsp_into_blender, import_map_into_blender  # noqa: E402
from mapmodeltools.exporter import write_map_file  # noqa: E402


def _clear_default_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def _run_task(task: dict) -> int:
    action = str(task.get("action") or "")
    out_p = Path(task["output"]).resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)

    # Register properties cleanly if add-on isn't already enabled in user prefs
    if not hasattr(bpy.types.Scene, "mmt_settings"):
        mmt_register()

    if action == "blend_to_map":
        meshes, point_ents, settings = extract_blender_scene(
            bpy.context,
            selected_only=bool(task.get("selected_only", False)),
            game_override=task.get("game"),
            map_format_override=task.get("map_format"),
            scale_override=float(task["scale"]) if task.get("scale") is not None else None,
            mode_override=task.get("mode"),
            snap_override=float(task["snap"]) if task.get("snap") is not None else None,
            structural_override=True if task.get("structural") else None,
            thickness_override=float(task["thickness"]) if task.get("thickness") is not None else None,
            terrain_pad_override=float(task["terrain_pad"]) if task.get("terrain_pad") is not None else None,
            default_texture_override=task.get("texture") or None,
            phong_angle_override=float(task["phong_angle"]) if task.get("phong_angle") is not None else None,
            use_uvs_override=bool(task.get("use_uvs", True)),
            uv_scale_override=float(task["uv_scale"]) if task.get("uv_scale") is not None else None,
            export_lights_override=bool(task.get("export_lights", True)),
            export_empties_override=bool(task.get("export_empties", True)),
        )
        if task.get("sky"):
            settings.sky = str(task["sky"])
        if task.get("message"):
            settings.map_message = str(task["message"])
        if task.get("minlight"):
            settings.worldspawn_kv["_minlight"] = str(task["minlight"])
        if task.get("minlight_color"):
            settings.worldspawn_kv["_minlight_color"] = str(task["minlight_color"])
        if task.get("wrap_skybox"):
            settings.wrap_skybox = True
        if task.get("skybox_pad"):
            settings.skybox_pad = float(task["skybox_pad"])
        if task.get("add_spawn"):
            settings.add_default_spawn = True

        rep = write_map_file(out_p, meshes, point_ents, settings)
        print(f"[OK] {rep.summary()} -> {out_p}")
        for w in rep.warnings[:20]:
            print(f"[WARN] {w}")
        return 0

    if action == "blend_to_obj":
        scale = float(task.get("scale") or 1.0)
        keep_z = bool(task.get("keep_z_up", False))
        tri = bool(task.get("triangulate", False))
        sel_only = bool(task.get("selected_only", False))
        if hasattr(bpy.ops.wm, "obj_export"):
            bpy.ops.wm.obj_export(
                filepath=str(out_p),
                export_selected_objects=sel_only,
                global_scale=scale,
                forward_axis="Y" if keep_z else "NEGATIVE_Z",
                up_axis="Z" if keep_z else "Y",
                export_triangulated_mesh=tri,
                export_materials=True,
                export_uv=True,
                export_normals=True,
            )
        else:
            bpy.ops.export_scene.obj(
                filepath=str(out_p),
                use_selection=sel_only,
                global_scale=scale,
                axis_forward="Y" if keep_z else "-Z",
                axis_up="Z" if keep_z else "Y",
                use_triangles=tri,
                use_materials=True,
                use_uvs=True,
                use_normals=True,
            )
        print(f"[OK] Exported Blender scene -> {out_p}")
        return 0

    if action == "import_to_blend":
        _clear_default_scene()
        in_p = Path(task["input"]).resolve()
        ext = in_p.suffix.lower()
        gd = Path(task["gamedir"]) if task.get("gamedir") else None
        scale = float(task.get("scale") or (1.0 / 32.0 if ext in (".map", ".bsp") else 1.0))
        tex_sz_raw = task.get("default_tex_size") or [256, 256]
        tex_sz = (int(tex_sz_raw[0]), int(tex_sz_raw[1]))

        if ext == ".map":
            stats = import_map_into_blender(
                bpy.context,
                in_p,
                gamedir=gd,
                scale=scale,
                default_tex_size=tex_sz,
                skip_nodraw=bool(task.get("skip_nodraw", False)),
                skip_sky=bool(task.get("skip_sky", False)),
                skip_clip=bool(task.get("skip_clip", False)),
                skip_trigger=bool(task.get("skip_trigger", False)),
                split_brushes=bool(task.get("split_brushes", False)),
            )
            info = f"Imported .map ({stats['brushes']} brushes, {stats['faces']} faces, {stats['entities']} entities, {stats['materials']} materials)"
        elif ext == ".bsp":
            stats = import_bsp_into_blender(
                bpy.context,
                in_p,
                gamedir=gd,
                scale=scale,
                default_tex_size=tex_sz,
                skip_nodraw=bool(task.get("skip_nodraw", True)),
                skip_sky=bool(task.get("skip_sky", False)),
                skip_trigger=bool(task.get("skip_trigger", True)),
            )
            info = f"Imported .bsp ({stats['meshes']} models, {stats['faces']} faces, {stats['entities']} entities, {stats['materials']} materials)"
        elif ext == ".obj":
            if hasattr(bpy.ops.wm, "obj_import"):
                bpy.ops.wm.obj_import(filepath=str(in_p), global_scale=scale)
            else:
                bpy.ops.import_scene.obj(filepath=str(in_p))
            info = f"Imported .obj -> {in_p.name}"
        elif ext == ".stl":
            if hasattr(bpy.ops.wm, "stl_import"):
                bpy.ops.wm.stl_import(filepath=str(in_p), global_scale=scale)
            else:
                bpy.ops.import_mesh.stl(filepath=str(in_p), global_scale=scale)
            info = f"Imported .stl -> {in_p.name}"
        elif ext in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=str(in_p))
            info = f"Imported glTF -> {in_p.name}"
        else:
            raise ValueError(f"Unsupported input format for import_to_blend: {ext}")

        if task.get("pack_textures"):
            try:
                bpy.ops.file.pack_all()
            except Exception:
                pass

        bpy.ops.wm.save_as_mainfile(filepath=str(out_p))
        print(f"[OK] {info} -> {out_p}")
        return 0

    raise ValueError(f"Unknown headless_bridge action: {action!r}")


def main() -> int:
    argv = sys.argv
    extra = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-json", required=True)
    args = parser.parse_args(extra)
    task = json.loads(Path(args.task_json).read_text(encoding="utf-8"))
    return _run_task(task)


if __name__ == "__main__":
    raise SystemExit(main())
