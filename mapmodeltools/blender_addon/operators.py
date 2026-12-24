"""Blender Import/Export, TrenchBroom Face/UV, Entity/KV, Level-Helper, Validator, and Compile/Launch Operators."""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import bmesh
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper
from mathutils import Vector

from ..compiler import CompileSettings, compile_map_to_bsp, find_ericw_tools, patch_bsp_entities
from ..entity_defs import (
    ERICW_BRUSH_COMPILER_PROPS,
    ERICW_LIGHT_PROPS,
    default_spawn_properties,
    get_entity_def,
    get_entity_registry,
)
from ..exporter import write_map_file
from ..flags import (
    CONTENTS_AREAPORTAL,
    CONTENTS_DETAIL,
    CONTENTS_MONSTERCLIP,
    CONTENTS_ORIGIN,
    CONTENTS_PLAYERCLIP,
    KINGPIN_MATERIAL_PRESETS,
    SURF_HINT,
    SURF_NODRAW,
    SURF_SKIP,
    SURF_SKY,
    to_i32,
    to_u32,
)
from ..map_writer import _sanitize_kv_token
from ..math3d import fmt_num, plane_basis, vdot, vnorm, vsub
from ..uv_valve220 import box_project_uv, solve_valve220_uv
from ..validator import validate_entities_and_brushes
from .overlays import request_overlay_rebuild
from .scene_extract import extract_blender_scene, extract_validation_snapshot
from .scene_import import import_bsp_into_blender, import_map_into_blender
from .utils import (
    ATTR_FACE_OVERRIDE,
    apply_entity_viewport_style,
    clear_resolver_cache,
    configure_material_viewport,
    ensure_bmesh_face_layers,
    format_rgb_triplet,
    get_obj_classname,
    get_obj_kv_dict,
    get_obj_kv_value,
    get_obj_spawnflags,
    get_or_create_game_material,
    get_scene_extra_fgd,
    get_scene_game,
    get_scene_resolver,
    get_scene_scale,
    parse_rgb_triplet,
    populate_obj_kv_from_dict,
    quake_to_blend,
    read_bmesh_face_flags,
    resolve_mesh_face_texture_and_size,
    set_obj_classname,
    set_obj_kv,
    set_obj_spawnflags,
)

# Module-level pinned string cache for dynamic EnumProperty callbacks (prevents Blender C-RNA GC segfaults!)
_ENUM_CACHE: Dict[str, List[Tuple[str, str, str]]] = {}


def _pin_enum(key: str, items: List[Tuple[str, str, str]]) -> List[Tuple[str, str, str]]:
    if not items:
        items = [("", "(None)", "No entries available")]
    _ENUM_CACHE[key] = items
    return _ENUM_CACHE[key]


def _enum_entity_classes(self, context) -> List[Tuple[str, str, str]]:
    scene = getattr(context, "scene", None)
    game = get_scene_game(scene)
    fgd_p = get_scene_extra_fgd(scene)
    reg = get_entity_registry(game=game, extra_fgd_path=fgd_p)
    kind_filter = getattr(self, "kind_filter", "ALL")
    out: List[Tuple[str, str, str]] = []
    for cname in sorted(reg):
        edef = reg[cname]
        if kind_filter == "SOLID" and edef.kind != "solid":
            continue
        if kind_filter == "POINT" and edef.kind != "point":
            continue
        out.append((cname, f"{cname}  [{edef.category}]", edef.description[:140]))
    return _pin_enum(f"ent_{game}_{kind_filter}", out)


def _enum_game_textures(self, context) -> List[Tuple[str, str, str]]:
    scene = getattr(context, "scene", None)
    resolver = get_scene_resolver(scene)
    tex_list = resolver.list_available_textures(limit=1200)
    items = [(t, t, f"Assign texture '{t}'") for t in tex_list]
    if not items:
        items = [
            ("common/0_default", "common/0_default (set Game/Textures Dir to browse PAKs)", ""),
            ("common/0_nodraw", "common/0_nodraw", ""),
            ("common/0_clip", "common/0_clip", ""),
            ("common/0_trigger", "common/0_trigger", ""),
            ("common/0_hint", "common/0_hint", ""),
            ("common/0_skip", "common/0_skip", ""),
            ("common/0_sky", "common/0_sky", ""),
            ("common/0_origin", "common/0_origin", ""),
            ("common/0_areaportal", "common/0_areaportal", ""),
        ]
    return _pin_enum("game_textures", items)


def _load_pts_into_viewport(context: bpy.types.Context, pts_path: Path) -> int:
    """Parse an ericw-tools / qbsp .pts or .lin leak file into a glowing red 3D Curve."""
    if not pts_path.is_file():
        return 0
    coords: List[Tuple[float, float, float]] = []
    for raw in pts_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw.strip().split()
        if len(parts) >= 3:
            try:
                coords.append((
                    quake_to_blend(float(parts[0]), context.scene),
                    quake_to_blend(float(parts[1]), context.scene),
                    quake_to_blend(float(parts[2]), context.scene),
                ))
            except ValueError:
                continue
    if len(coords) < 2:
        return 0

    # Replace previous leak visualization cleanly
    old = bpy.data.objects.get("MMT_LEAK_POINTFILE")
    if old is not None:
        bpy.data.objects.remove(old, do_unlink=True)

    curve_data = bpy.data.curves.new("MMT_LEAK_POINTFILE", type="CURVE")
    curve_data.dimensions = "3D"
    curve_data.bevel_depth = max(0.01, quake_to_blend(2.0, context.scene))
    spline = curve_data.splines.new("POLY")
    spline.points.add(len(coords) - 1)
    for i, (x, y, z) in enumerate(coords):
        spline.points[i].co = (x, y, z, 1.0)

    mat = bpy.data.materials.get("MMT_LeakRed") or bpy.data.materials.new("MMT_LeakRed")
    mat.diffuse_color = (1.0, 0.05, 0.05, 1.0)
    curve_data.materials.append(mat)

    obj = bpy.data.objects.new("MMT_LEAK_POINTFILE", curve_data)
    obj.show_in_front = True
    obj.mmt_obj.export_enabled = False
    context.scene.collection.objects.link(obj)
    return len(coords)


# ---------------------------------------------------------------------------
# 1. Core Import / Export / Stamp Prefab / Compile / bsputil Patch / Launch
# ---------------------------------------------------------------------------

class MMT_OT_export_map(Operator, ExportHelper):
    """Export scene/selection to a Kingpin or Quake 2 .map file (Valve-220 or Standard)"""

    bl_idname = "export_scene.mapmodeltools_map"
    bl_label = "Export Kingpin / Quake 2 (.map)"
    filename_ext = ".map"

    filter_glob: StringProperty(default="*.map", options={"HIDDEN"})
    selected_only: BoolProperty(name="Selected Only", default=False)
    game: EnumProperty(
        name="Target Engine",
        items=[("kingpin", "Kingpin: Life of Crime", ""), ("quake2", "Quake 2 / Q2 Engine", "")],
        default="kingpin",
    )
    map_format: EnumProperty(
        name="Map Format",
        items=[
            ("valve220", "Quake 2 (Valve 220)", "TrenchBroom & ericw-tools 2.0 native Valve-220"),
            ("standard", "Quake 2 (Standard)", "QuArK / KPRadiant / QERadiant classic Q2 format"),
        ],
        default="valve220",
    )
    scale: FloatProperty(name="Units per Meter", default=32.0, min=0.01, max=1024.0)
    grid_snap: FloatProperty(name="Grid Snap (u)", default=0.0, min=0.0, max=64.0)
    wrap_skybox: BoolProperty(name="Wrap Sealed Skybox", default=False)
    add_default_spawn: BoolProperty(name="Add Default Spawn", default=False)

    def invoke(self, context, event):
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None:
            self.game = scfg.game
            self.map_format = scfg.map_format
            self.scale = scfg.scale
            self.grid_snap = scfg.grid_snap
            self.wrap_skybox = scfg.wrap_skybox
            self.add_default_spawn = scfg.add_default_spawn
        return super().invoke(context, event)

    def execute(self, context):
        meshes, point_ents, settings = extract_blender_scene(
            context,
            selected_only=self.selected_only,
            game_override=self.game,
            map_format_override=self.map_format,
            scale_override=self.scale,
            snap_override=self.grid_snap,
        )
        settings.wrap_skybox = self.wrap_skybox
        settings.add_default_spawn = self.add_default_spawn
        report = write_map_file(Path(self.filepath), meshes, point_ents, settings)
        self.report({"INFO"}, report.summary())
        for w in report.warnings[:5]:
            self.report({"WARNING"}, w)
        return {"FINISHED"}


class MMT_OT_export_bsp(Operator, ExportHelper):
    """Export .map and compile directly to a Kingpin / Quake 2 .bsp via ericw-tools 2.0"""

    bl_idname = "export_scene.mapmodeltools_bsp"
    bl_label = "Export Kingpin / Quake 2 (.bsp)"
    filename_ext = ".bsp"

    filter_glob: StringProperty(default="*.bsp", options={"HIDDEN"})
    selected_only: BoolProperty(name="Selected Only", default=False)
    game: EnumProperty(
        name="Target Engine",
        items=[("kingpin", "Kingpin: Life of Crime", ""), ("quake2", "Quake 2 / Q2 Engine", "")],
        default="kingpin",
    )
    map_format: EnumProperty(
        name="Intermediate .map Format",
        items=[("valve220", "Quake 2 (Valve 220)", ""), ("standard", "Quake 2 (Standard)", "")],
        default="valve220",
    )
    bsp_format: EnumProperty(
        name="BSP Format",
        items=[("ibsp", "Vanilla IBSP v38", ""), ("qbsp", "Extended QBSP v38 (KPX)", "")],
        default="ibsp",
    )
    compile_quality: EnumProperty(
        name="Compile Quality",
        items=[
            ("fast", "Fast Playtest (vis -fast + light)", ""),
            ("extra4", "High Quality (full vis + light -extra4)", ""),
            ("qbsp_only", "QBSP Geometry Only", ""),
        ],
        default="fast",
    )
    scale: FloatProperty(name="Units per Meter", default=32.0, min=0.01, max=1024.0)
    grid_snap: FloatProperty(name="Grid Snap (u)", default=0.0, min=0.0, max=64.0)
    wrap_skybox: BoolProperty(name="Wrap Sealed Skybox", default=False)
    add_default_spawn: BoolProperty(name="Add Default Spawn", default=False)
    launch_game: BoolProperty(name="Launch Game After Compile", default=False)

    def invoke(self, context, event):
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None:
            self.game = scfg.game
            self.map_format = scfg.map_format
            self.bsp_format = scfg.bsp_format
            self.compile_quality = scfg.compile_quality
            self.scale = scfg.scale
            self.grid_snap = scfg.grid_snap
            self.wrap_skybox = scfg.wrap_skybox
            self.add_default_spawn = scfg.add_default_spawn
        return super().invoke(context, event)

    def execute(self, context):
        out_bsp = Path(self.filepath)
        out_map = out_bsp.with_suffix(".map")
        meshes, point_ents, settings = extract_blender_scene(
            context,
            selected_only=self.selected_only,
            game_override=self.game,
            map_format_override=self.map_format,
            scale_override=self.scale,
            snap_override=self.grid_snap,
        )
        settings.wrap_skybox = self.wrap_skybox
        settings.add_default_spawn = self.add_default_spawn
        map_rep = write_map_file(out_map, meshes, point_ents, settings)

        scfg = getattr(context.scene, "mmt_settings", None)
        gd = Path(bpy.path.abspath(scfg.gamedir)) if (scfg and scfg.gamedir.strip()) else None
        tdir = Path(bpy.path.abspath(scfg.ericw_tools_dir)) if (scfg and scfg.ericw_tools_dir.strip()) else None
        comp = compile_map_to_bsp(
            out_map,
            output_bsp=out_bsp,
            settings=CompileSettings(
                game=self.game,
                bsp_format=self.bsp_format,
                quality=self.compile_quality,
                gamedir=gd,
                tools_dir=tdir,
            ),
        )
        if not comp.ok:
            if comp.leaked:
                for ext in (".pts", ".lin"):
                    pts_p = out_map.with_suffix(ext)
                    n_pts = _load_pts_into_viewport(context, pts_p)
                    if n_pts >= 2:
                        self.report({"WARNING"}, f"Loaded red leak line ({n_pts} pts) from {pts_p.name} into viewport!")
                        break
            self.report({"ERROR"}, comp.summary())
            return {"CANCELLED"}

        if scfg is not None:
            scfg.last_compiled_bsp = str(out_bsp)

        if self.launch_game and scfg is not None and scfg.game_exe.strip():
            exe = Path(bpy.path.abspath(scfg.game_exe))
            if exe.is_file():
                subprocess.Popen([str(exe), "+map", out_bsp.stem], cwd=str(exe.parent))
                self.report({"INFO"}, f"{map_rep.summary()} | {comp.summary()} | Launched {exe.name}")
                return {"FINISHED"}

        self.report({"INFO"}, f"{map_rep.summary()} | {comp.summary()}")
        return {"FINISHED"}


class MMT_OT_import_map(Operator, ImportHelper):
    """Import a Kingpin / Quake 2 .map file (TrenchBroom, QuArK, KPRadiant; Valve-220 or Standard)"""

    bl_idname = "import_scene.mapmodeltools_map"
    bl_label = "Import Kingpin / Quake 2 (.map)"
    filename_ext = ".map"

    filter_glob: StringProperty(default="*.map", options={"HIDDEN"})
    gamedir: StringProperty(name="Game / Textures Dir", subtype="DIR_PATH", default="")
    scale: FloatProperty(name="Import Scale", description="1/32 (0.03125) converts Quake units to Blender meters; 1.0 keeps Quake units", default=0.03125, min=0.0001, max=100.0)
    skip_nodraw: BoolProperty(name="Skip NoDraw/Skip/Hint", default=False)
    skip_sky: BoolProperty(name="Skip Sky Faces", default=False)
    skip_clip: BoolProperty(name="Skip Clip Brushes", default=False)
    skip_trigger: BoolProperty(name="Skip Trigger/Origin", default=False)
    split_brushes: BoolProperty(name="Separate Object Per Brush", default=False)
    import_entities: BoolProperty(name="Import Point Entities & Lights", default=True)

    def invoke(self, context, event):
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None and scfg.gamedir.strip():
            self.gamedir = scfg.gamedir
        return super().invoke(context, event)

    def execute(self, context):
        gd = Path(bpy.path.abspath(self.gamedir)) if self.gamedir.strip() else None
        stats = import_map_into_blender(
            context,
            Path(self.filepath),
            gamedir=gd,
            scale=self.scale,
            skip_nodraw=self.skip_nodraw,
            skip_sky=self.skip_sky,
            skip_clip=self.skip_clip,
            skip_trigger=self.skip_trigger,
            split_brushes=self.split_brushes,
            import_entities=self.import_entities,
        )
        request_overlay_rebuild(context.scene)
        self.report(
            {"INFO"},
            f"Imported {stats['brushes']} brushes ({stats['faces']} faces), {stats['entities']} entities, {stats['materials']} materials",
        )
        return {"FINISHED"}


class MMT_OT_stamp_prefab(Operator, ImportHelper):
    """Stamp a .map prefab at the 3D Cursor without overwriting worldspawn settings or scene scale"""

    bl_idname = "mapmodeltools.stamp_prefab"
    bl_label = "Stamp Prefab (.map at Cursor)"
    filename_ext = ".map"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.map", options={"HIDDEN"})
    split_brushes: BoolProperty(name="Separate Object Per Brush", default=False)

    def execute(self, context):
        scfg = getattr(context.scene, "mmt_settings", None)
        gd = Path(bpy.path.abspath(scfg.gamedir)) if (scfg and scfg.gamedir.strip()) else None
        inv_scale = 1.0 / get_scene_scale(context.scene)
        cur = context.scene.cursor.location
        stats = import_map_into_blender(
            context,
            Path(self.filepath),
            gamedir=gd,
            scale=inv_scale,
            split_brushes=self.split_brushes,
            import_entities=True,
            as_prefab=True,
            offset_location=(float(cur.x), float(cur.y), float(cur.z)),
        )
        request_overlay_rebuild(context.scene)
        self.report({"INFO"}, f"Stamped prefab ({stats['brushes']} brushes, {stats['entities']} entities) at 3D cursor")
        return {"FINISHED"}


class MMT_OT_import_bsp(Operator, ImportHelper):
    """Import a compiled Kingpin / Quake 2 .bsp file (vanilla IBSP v38 or KPX QBSP v38)"""

    bl_idname = "import_scene.mapmodeltools_bsp"
    bl_label = "Import Kingpin / Quake 2 (.bsp)"
    filename_ext = ".bsp"

    filter_glob: StringProperty(default="*.bsp", options={"HIDDEN"})
    gamedir: StringProperty(name="Game / Textures Dir", subtype="DIR_PATH", default="")
    scale: FloatProperty(name="Import Scale", default=0.03125, min=0.0001, max=100.0)
    skip_nodraw: BoolProperty(name="Skip NoDraw/Skip/Hint", default=True)
    skip_sky: BoolProperty(name="Skip Sky Faces", default=False)
    skip_trigger: BoolProperty(name="Skip Trigger/Clip", default=True)
    include_bmodels: BoolProperty(name="Include Brush Entities (*1, *2...)", default=True)
    import_entities: BoolProperty(name="Import Point Entities & Lights", default=True)

    def invoke(self, context, event):
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None and scfg.gamedir.strip():
            self.gamedir = scfg.gamedir
        return super().invoke(context, event)

    def execute(self, context):
        gd = Path(bpy.path.abspath(self.gamedir)) if self.gamedir.strip() else None
        stats = import_bsp_into_blender(
            context,
            Path(self.filepath),
            gamedir=gd,
            scale=self.scale,
            skip_nodraw=self.skip_nodraw,
            skip_sky=self.skip_sky,
            skip_trigger=self.skip_trigger,
            include_bmodels=self.include_bmodels,
            import_entities=self.import_entities,
        )
        request_overlay_rebuild(context.scene)
        self.report(
            {"INFO"},
            f"Imported {stats['meshes']} BSP models ({stats['faces']} faces), {stats['entities']} entities, {stats['materials']} materials",
        )
        return {"FINISHED"}


class MMT_OT_load_leak_pointfile(Operator, ImportHelper):
    """Load an ericw-tools / qbsp .pts or .lin leak file as a glowing red 3D line in the viewport"""

    bl_idname = "mapmodeltools.load_leak_pointfile"
    bl_label = "Load Leak Pointfile (.pts/.lin)"
    filename_ext = ".pts"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.pts;*.lin", options={"HIDDEN"})

    def execute(self, context):
        n = _load_pts_into_viewport(context, Path(self.filepath))
        if n < 2:
            self.report({"WARNING"}, "No valid leak coordinates found in pointfile.")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Loaded leak path ({n} points) as 'MMT_LEAK_POINTFILE'")
        return {"FINISHED"}


class MMT_OT_patch_bsp_entities(Operator):
    """Update worldspawn & point entities in Last Compiled BSP via bsputil (<0.5s, skips qbsp/vis/light)"""

    bl_idname = "mapmodeltools.patch_bsp_entities"
    bl_label = "Fast Patch Entities (bsputil)"

    def execute(self, context):
        scfg = context.scene.mmt_settings
        bsp_raw = scfg.last_compiled_bsp.strip()
        if not bsp_raw:
            self.report({"ERROR"}, "Set 'Last Compiled BSP' (or compile a .bsp first).")
            return {"CANCELLED"}
        bsp_p = Path(bpy.path.abspath(bsp_raw))
        if not bsp_p.is_file():
            self.report({"ERROR"}, f"BSP not found: {bsp_p}")
            return {"CANCELLED"}

        tdir = Path(bpy.path.abspath(scfg.ericw_tools_dir)) if scfg.ericw_tools_dir.strip() else None
        tools = find_ericw_tools(tdir)
        if tools.get("bsputil") is None:
            self.report({"ERROR"}, "Could not find bsputil (ericw-tools 2.0).")
            return {"CANCELLED"}

        # Extract existing entity lump so we preserve compiled *1, *2... brush-model bindings verbatim!
        ext_proc = subprocess.run([str(tools["bsputil"]), "--extract-entities", str(bsp_p)], capture_output=True, text=True)
        ent_p = bsp_p.with_suffix(".ent")
        if ext_proc.returncode != 0 or not ent_p.is_file():
            self.report({"ERROR"}, f"bsputil --extract-entities failed: {ext_proc.stderr}")
            return {"CANCELLED"}

        # Parse existing bmodel blocks ("model" "*N")
        old_txt = ent_p.read_text(encoding="latin-1", errors="replace")
        bmodel_blocks: List[str] = []
        cur_block: List[str] = []
        in_blk = False
        for ln in old_txt.splitlines():
            s = ln.strip()
            if s == "{":
                in_blk = True
                cur_block = ["{"]
            elif s == "}" and in_blk:
                cur_block.append("}")
                block_str = "\n".join(cur_block)
                if '"model" "*' in block_str or '"model"\t"*' in block_str:
                    bmodel_blocks.append(block_str)
                in_blk = False
            elif in_blk:
                cur_block.append(ln)

        _, point_ents, settings = extract_blender_scene(context, selected_only=False)
        out_blocks: List[str] = []

        # Worldspawn block
        ws_lines = ["{", '"classname" "worldspawn"']
        if settings.sky:
            ws_lines.append(f'"sky" "{_sanitize_kv_token(settings.sky)}"')
        if settings.map_message:
            ws_lines.append(f'"message" "{_sanitize_kv_token(settings.map_message)}"')
        for k, v in settings.worldspawn_kv.items():
            if k not in ("classname", "Version", "sky", "message") and not k.startswith("_tb_") and v != "":
                ws_lines.append(f'"{_sanitize_kv_token(k)}" "{_sanitize_kv_token(v)}"')
        ws_lines.append("}")
        out_blocks.append("\n".join(ws_lines))

        # Preserve compiled *1..*N brush-model blocks
        out_blocks.extend(bmodel_blocks)

        # Write live point entities from Blender scene
        for pe in point_ents:
            pl = ["{", f'"classname" "{_sanitize_kv_token(pe.classname)}"']
            pl.append(f'"origin" "{fmt_num(pe.origin[0])} {fmt_num(pe.origin[1])} {fmt_num(pe.origin[2])}"')
            for k, v in pe.properties.items():
                if k not in ("classname", "origin") and not k.startswith("_tb_"):
                    pl.append(f'"{_sanitize_kv_token(k)}" "{_sanitize_kv_token(v)}"')
            pl.append("}")
            out_blocks.append("\n".join(pl))

        rep = patch_bsp_entities(bsp_p, "\n".join(out_blocks) + "\n", tools_dir=tdir)
        if not rep.ok:
            self.report({"ERROR"}, rep.summary())
            return {"CANCELLED"}
        self.report({"INFO"}, f"Patched {len(point_ents)} point entity(s) + worldspawn in {bsp_p.name} ({len(bmodel_blocks)} bmodels kept)")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# 2. Material & Edit-Mode Per-Face Flag Operators (Table-Driven, Zero Stale State)
# ---------------------------------------------------------------------------

class MMT_OT_apply_material_preset(Operator):
    """Apply the selected Kingpin / Quake 2 material flag preset to the active material"""

    bl_idname = "mapmodeltools.apply_material_preset"
    bl_label = "Apply Preset"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        mat = getattr(context, "material", None)
        if mat is None and context.active_object:
            mat = context.active_object.active_material
        if mat is None:
            self.report({"WARNING"}, "No active material selected.")
            return {"CANCELLED"}
        mmt = mat.mmt_mat
        preset = KINGPIN_MATERIAL_PRESETS.get(mmt.preset)
        if preset is None:
            return {"CANCELLED"}
        mmt.apply_masks(preset.contents, preset.surface, preset.value)
        if preset.texture_override:
            mmt.texture_override = preset.texture_override
        configure_material_viewport(mat, preset.contents, preset.surface, preset.texture_override or mat.name)
        self.report({"INFO"}, f"Applied preset '{preset.label}' to {mat.name}")
        return {"FINISHED"}


class MMT_OT_toggle_mat_flag(Operator):
    """Toggle a single Content or Surface flag bit on the active Material"""

    bl_idname = "mapmodeltools.toggle_mat_flag"
    bl_label = "Toggle Material Flag"
    bl_options = {"REGISTER", "UNDO"}

    flag_kind: StringProperty(default="CONTENT")  # CONTENT | SURFACE
    bit_i32: IntProperty(default=0)
    tip: StringProperty(default="")

    @classmethod
    def description(cls, context, properties):
        return properties.tip or "Toggle Kingpin / Quake 2 material flag"

    def execute(self, context):
        mat = getattr(context, "material", None)
        if mat is None and context.active_object:
            mat = context.active_object.active_material
        if mat is None:
            return {"CANCELLED"}
        mmt = mat.mmt_mat
        bit = to_u32(self.bit_i32)
        c = mmt.contents_mask()
        s = mmt.surface_mask()
        if self.flag_kind == "CONTENT":
            c ^= bit
        else:
            s ^= bit
        mmt.apply_masks(c, s, mmt.light_value)
        configure_material_viewport(mat, c, s, mmt.texture_override or mat.name)
        return {"FINISHED"}


class MMT_OT_toggle_face_flag(Operator):
    """Toggle a Content or Surface flag bit directly on selected Edit-Mode faces (per-face override)"""

    bl_idname = "mapmodeltools.toggle_face_flag"
    bl_label = "Toggle Face Flag"
    bl_options = {"REGISTER", "UNDO"}

    flag_kind: StringProperty(default="SURFACE")  # CONTENT | SURFACE
    bit_i32: IntProperty(default=0)
    tip: StringProperty(default="")

    @classmethod
    def description(cls, context, properties):
        return properties.tip or "Toggle per-face flag override on selected Edit Mode faces"

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        # Allocate CustomData int layers BEFORE collecting BMFace references (layer creation reallocates BMFace pool!)
        ov_l, co_l, su_l, va_l = ensure_bmesh_face_layers(bm)
        sel = [f for f in bm.faces if f.select]
        if not sel:
            self.report({"WARNING"}, "Select at least one face in Edit Mode.")
            return {"CANCELLED"}
        ref_face = bm.faces.active if (bm.faces.active and bm.faces.active.select) else sel[0]
        _, ref_c, ref_s, _ = read_bmesh_face_flags(obj, bm, ref_face)
        bit = to_u32(self.bit_i32)
        turn_on = not bool((ref_c if self.flag_kind == "CONTENT" else ref_s) & bit)

        for f in sel:
            _, fc, fs, fv = read_bmesh_face_flags(obj, bm, f)
            if self.flag_kind == "CONTENT":
                fc = (fc | bit) if turn_on else (fc & ~bit)
            else:
                fs = (fs | bit) if turn_on else (fs & ~bit)
            f[ov_l] = 1
            f[co_l] = to_i32(fc)
            f[su_l] = to_i32(fs)
            f[va_l] = int(fv)
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


class MMT_OT_set_face_value(Operator):
    """Set per-face light brightness `value` on selected Edit-Mode faces"""

    bl_idname = "mapmodeltools.set_face_value"
    bl_label = "Set Face Light Value"
    bl_options = {"REGISTER", "UNDO"}

    value: IntProperty(name="Light Value", default=200, min=0, max=20000)
    also_set_surf_light: BoolProperty(name="Enable SURF_LIGHT if > 0", default=True)

    def invoke(self, context, event):
        obj = context.active_object
        if obj and obj.type == "MESH" and obj.mode == "EDIT":
            bm = bmesh.from_edit_mesh(obj.data)
            ref = bm.faces.active or next((f for f in bm.faces if f.select), None)
            if ref is not None:
                _, _, _, fv = read_bmesh_face_flags(obj, bm, ref)
                self.value = int(fv)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        ov_l, co_l, su_l, va_l = ensure_bmesh_face_layers(bm)
        sel = [f for f in bm.faces if f.select]
        if not sel:
            return {"CANCELLED"}
        from ..flags import SURF_LIGHT

        for f in sel:
            _, fc, fs, _ = read_bmesh_face_flags(obj, bm, f)
            if self.also_set_surf_light:
                fs = (fs | SURF_LIGHT) if self.value > 0 else (fs & ~SURF_LIGHT)
            f[ov_l] = 1
            f[co_l] = to_i32(fc)
            f[su_l] = to_i32(fs)
            f[va_l] = int(self.value)
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


class MMT_OT_apply_face_preset(Operator):
    """Apply a Kingpin / Q2 quick flag preset directly onto selected Edit-Mode faces"""

    bl_idname = "mapmodeltools.apply_face_preset"
    bl_label = "Apply Face Preset"
    bl_options = {"REGISTER", "UNDO"}

    preset_key: StringProperty(default="")

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        pkey = self.preset_key or context.scene.mmt_settings.face_preset
        preset = KINGPIN_MATERIAL_PRESETS.get(pkey)
        if preset is None:
            return {"CANCELLED"}

        me = obj.data
        # Append utility material slot BEFORE grabbing edit BMesh & allocating CustomData layers!
        target_slot: Optional[int] = None
        if preset.texture_override:
            resolver = get_scene_resolver(context.scene)
            mat = get_or_create_game_material(
                preset.texture_override,
                resolver,
                contents=preset.contents,
                surface=preset.surface,
                value=preset.value,
            )
            for idx, m in enumerate(me.materials):
                if m == mat:
                    target_slot = idx
                    break
            if target_slot is None:
                me.materials.append(mat)
                target_slot = len(me.materials) - 1

        bm = bmesh.from_edit_mesh(me)
        ov_l, co_l, su_l, va_l = ensure_bmesh_face_layers(bm)
        sel = [f for f in bm.faces if f.select]
        if not sel:
            self.report({"WARNING"}, "Select at least one face in Edit Mode.")
            return {"CANCELLED"}

        for f in sel:
            if target_slot is not None:
                f.material_index = target_slot
                f[ov_l] = 0
            else:
                f[ov_l] = 1
                f[co_l] = to_i32(preset.contents)
                f[su_l] = to_i32(preset.surface)
                f[va_l] = int(preset.value)
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"Applied '{preset.label}' to {len(sel)} face(s)")
        return {"FINISHED"}


class MMT_OT_clear_face_override(Operator):
    """Clear per-face overrides on selected Edit-Mode faces so they inherit their material flags"""

    bl_idname = "mapmodeltools.clear_face_override"
    bl_label = "Inherit Material (Clear Override)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        ov_l = bm.faces.layers.int.get(ATTR_FACE_OVERRIDE)
        if ov_l is None:
            return {"FINISHED"}
        cnt = 0
        for f in bm.faces:
            if f.select and f[ov_l] != 0:
                f[ov_l] = 0
                cnt += 1
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"Cleared per-face override on {cnt} face(s)")
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# 3. Game Texture Browser (pak*.pak + loose) & TrenchBroom UV Alignment Tools
# ---------------------------------------------------------------------------

class MMT_OT_assign_game_texture(Operator):
    """Search and assign a Kingpin / Q2 texture directly from loose textures/ or pak*.pak archives"""

    bl_idname = "mapmodeltools.assign_game_texture"
    bl_label = "Assign Game Texture (PAK / Folder)"
    bl_property = "texture_choice"
    bl_options = {"REGISTER", "UNDO"}

    texture_choice: EnumProperty(name="Texture", items=_enum_game_textures)

    def invoke(self, context, event):
        clear_resolver_cache()
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        tname = (self.texture_choice or "").strip()
        if not tname:
            return {"CANCELLED"}
        resolver = get_scene_resolver(context.scene)
        mat = get_or_create_game_material(tname, resolver)

        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"INFO"}, f"Created material '{mat.name}'")
            return {"FINISHED"}

        me = obj.data
        slot_idx = next((i for i, m in enumerate(me.materials) if m == mat), None)
        if slot_idx is None:
            me.materials.append(mat)
            slot_idx = len(me.materials) - 1

        if obj.mode == "EDIT":
            bm = bmesh.from_edit_mesh(me)
            cnt = 0
            for f in bm.faces:
                if f.select:
                    f.material_index = slot_idx
                    cnt += 1
            bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
            self.report({"INFO"}, f"Assigned '{tname}' to {cnt} face(s)")
        else:
            obj.active_material_index = slot_idx
            for poly in me.polygons:
                poly.material_index = slot_idx
            self.report({"INFO"}, f"Assigned '{tname}' to '{obj.name}'")
        return {"FINISHED"}


class MMT_OT_toggle_uv_lock(Operator):
    """Toggle TrenchBroom-style Texture Lock (Blender Correct Face Attributes) during Edit Mode moves/extrudes"""

    bl_idname = "mapmodeltools.toggle_uv_lock"
    bl_label = "Toggle UV Lock"

    def execute(self, context):
        ts = context.scene.tool_settings
        new_val = not bool(getattr(ts, "use_transform_correct_face_attributes", False))
        if hasattr(ts, "use_transform_correct_face_attributes"):
            ts.use_transform_correct_face_attributes = new_val
        if hasattr(ts, "use_transform_correct_keep_connected"):
            ts.use_transform_correct_keep_connected = new_val
        self.report({"INFO"}, f"UV Texture Lock {'ON' if new_val else 'OFF'}")
        return {"FINISHED"}


class MMT_OT_uv_world_box(Operator):
    """Project world-space Quake-unit box UVs using each face's real texture pixel size (seamless across brushes!)"""

    bl_idname = "mapmodeltools.uv_world_box"
    bl_label = "World Box Project UVs"
    bl_options = {"REGISTER", "UNDO"}

    scale_u: FloatProperty(name="Scale U", default=1.0, min=-64.0, max=64.0)
    scale_v: FloatProperty(name="Scale V", default=1.0, min=-64.0, max=64.0)

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        sel = [f for f in bm.faces if f.select]
        if not sel:
            return {"CANCELLED"}
        mw = obj.matrix_world
        n_mat = mw.to_3x3().inverted_safe().transposed()
        sc = get_scene_scale(context.scene)

        for f in sel:
            wn_v = (n_mat @ f.normal).normalized()
            wn = (float(wn_v.x), float(wn_v.y), float(wn_v.z))
            _, (tw, th) = resolve_mesh_face_texture_and_size(obj, f.material_index, context.scene)
            proj = box_project_uv(wn, scale_u=self.scale_u or 1.0, scale_v=self.scale_v or 1.0)
            for loop in f.loops:
                wp = mw @ loop.vert.co
                qp = (float(wp.x) * sc, float(wp.y) * sc, float(wp.z) * sc)
                s_px, t_px = proj.eval_texel(qp)
                loop[uv_layer].uv = (s_px / float(tw), 1.0 - (t_px / float(th)))
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


class MMT_OT_uv_fit(Operator):
    """Fit texture cleanly 1x onto each selected face (Both axes, U only, or V only)"""

    bl_idname = "mapmodeltools.uv_fit"
    bl_label = "Fit Face UVs"
    bl_options = {"REGISTER", "UNDO"}

    axis: EnumProperty(
        name="Axis",
        items=[("BOTH", "Fit 1x1", ""), ("U", "Fit U", ""), ("V", "Fit V", "")],
        default="BOTH",
    )

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        sel = [f for f in bm.faces if f.select]
        if not sel:
            return {"CANCELLED"}
        for f in sel:
            us = [l[uv_layer].uv.x for l in f.loops]
            vs = [l[uv_layer].uv.y for l in f.loops]
            du = max(us) - min(us)
            dv = max(vs) - min(vs)
            u0, v0 = min(us), min(vs)
            for l in f.loops:
                u, v = l[uv_layer].uv.x, l[uv_layer].uv.y
                if self.axis in ("BOTH", "U") and du > 1e-6:
                    u = (u - u0) / du
                if self.axis in ("BOTH", "V") and dv > 1e-6:
                    v = (v - v0) / dv
                l[uv_layer].uv = (u, v)
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


class MMT_OT_uv_transform(Operator):
    """Texel-exact UV shift, 90-degree rotation, flip, or scale on selected Edit-Mode faces"""

    bl_idname = "mapmodeltools.uv_transform"
    bl_label = "Transform Face UVs"
    bl_options = {"REGISTER", "UNDO"}

    action: StringProperty(default="ROT90")  # ROT90 | ROT_N90 | FLIP_U | FLIP_V | SCALE_HALF | SCALE_DOUBLE | NUDGE_U | NUDGE_V
    amount: FloatProperty(default=8.0)

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        sel = [f for f in bm.faces if f.select]
        if not sel:
            return {"CANCELLED"}

        for f in sel:
            _, (tw, th) = resolve_mesh_face_texture_and_size(obj, f.material_index, context.scene)
            cu = sum(l[uv_layer].uv.x for l in f.loops) / len(f.loops)
            cv = sum(l[uv_layer].uv.y for l in f.loops) / len(f.loops)
            for l in f.loops:
                u, v = l[uv_layer].uv.x, l[uv_layer].uv.y
                du, dv = u - cu, v - cv
                if self.action == "ROT90":
                    u, v = cu - dv, cv + du
                elif self.action == "ROT_N90":
                    u, v = cu + dv, cv - du
                elif self.action == "FLIP_U":
                    u = cu - du
                elif self.action == "FLIP_V":
                    v = cv - dv
                elif self.action == "SCALE_HALF":
                    u, v = cu + du * 2.0, cv + dv * 2.0
                elif self.action == "SCALE_DOUBLE":
                    u, v = cu + du * 0.5, cv + dv * 0.5
                elif self.action == "NUDGE_U":
                    u += float(self.amount) / float(max(1, tw))
                elif self.action == "NUDGE_V":
                    v += float(self.amount) / float(max(1, th))
                l[uv_layer].uv = (u, v)
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


class MMT_OT_uv_align_active(Operator):
    """TrenchBroom Alt+Click UV continuation: project active face's world Valve-220 UV onto all selected faces"""

    bl_idname = "mapmodeltools.uv_align_active"
    bl_label = "Align UVs to Active Face"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        act = bm.faces.active
        sel = [f for f in bm.faces if f.select and f != act]
        if act is None or not sel:
            self.report({"WARNING"}, "Select target face(s) plus one active reference face.")
            return {"CANCELLED"}
        mw = obj.matrix_world
        n_mat = mw.to_3x3().inverted_safe().transposed()
        sc = get_scene_scale(context.scene)

        a_pts = []
        a_uvs = []
        for l in act.loops:
            wp = mw @ l.vert.co
            a_pts.append((float(wp.x) * sc, float(wp.y) * sc, float(wp.z) * sc))
            a_uvs.append((float(l[uv_layer].uv.x), float(l[uv_layer].uv.y)))
        an_v = (n_mat @ act.normal).normalized()
        _, (atw, ath) = resolve_mesh_face_texture_and_size(obj, act.material_index, context.scene)
        proj = solve_valve220_uv(a_pts, a_uvs, tex_size=(atw, ath), outward_normal=(float(an_v.x), float(an_v.y), float(an_v.z)))

        for f in sel:
            _, (tw, th) = resolve_mesh_face_texture_and_size(obj, f.material_index, context.scene)
            for l in f.loops:
                wp = mw @ l.vert.co
                qp = (float(wp.x) * sc, float(wp.y) * sc, float(wp.z) * sc)
                s_px, t_px = proj.eval_texel(qp)
                l[uv_layer].uv = (s_px / float(tw), 1.0 - (t_px / float(th)))
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        self.report({"INFO"}, f"Aligned UVs on {len(sel)} face(s) to active face")
        return {"FINISHED"}


class MMT_OT_uv_aim_flow(Operator):
    """Aim +U downward (waterfalls) or along active edge so Kingpin/Q2 SURF_FLOWING scrolls in the right direction"""

    bl_idname = "mapmodeltools.uv_aim_flow"
    bl_label = "Aim Flow (+U) Down"
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(
        name="Flow Direction",
        items=[("DOWN", "Downward (-Z Waterfall)", ""), ("EDGE", "Along Active Edge", "")],
        default="DOWN",
    )

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH" or obj.mode != "EDIT":
            return {"CANCELLED"}
        me = obj.data
        bm = bmesh.from_edit_mesh(me)
        uv_layer = bm.loops.layers.uv.verify()
        sel = [f for f in bm.faces if f.select]
        if not sel:
            return {"CANCELLED"}
        mw = obj.matrix_world
        n_mat = mw.to_3x3().inverted_safe().transposed()
        sc = get_scene_scale(context.scene)

        edge_dir: Optional[Vector] = None
        if self.mode == "EDGE":
            act_e = next((el for el in reversed(bm.select_history) if isinstance(el, bmesh.types.BMEdge)), None)
            if act_e is not None:
                p0 = mw @ act_e.verts[0].co
                p1 = mw @ act_e.verts[1].co
                d = p1 - p0
                if d.length > 1e-5:
                    edge_dir = d.normalized()

        for f in sel:
            wn_v = (n_mat @ f.normal).normalized()
            desired = edge_dir if edge_dir is not None else Vector((0.0, 0.0, -1.0))
            u_vec = desired - wn_v * desired.dot(wn_v)
            if u_vec.length < 1e-4:
                t_ax, b_ax = plane_basis((float(wn_v.x), float(wn_v.y), float(wn_v.z)))
                u_vec = Vector(t_ax)
                v_vec = Vector(b_ax)
            else:
                u_vec.normalize()
                v_vec = wn_v.cross(u_vec).normalized()
            _, (tw, th) = resolve_mesh_face_texture_and_size(obj, f.material_index, context.scene)
            for l in f.loops:
                wp = (mw @ l.vert.co) * sc
                s_px = wp.dot(u_vec)
                t_px = wp.dot(v_vec)
                l[uv_layer].uv = (s_px / float(tw), 1.0 - (t_px / float(th)))
        bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# 4. Entity Picker, Spawner, Spawnflags, KV Editor & Target Wiring Operators
# ---------------------------------------------------------------------------

class MMT_OT_pick_entity_class(Operator):
    """Search and assign any Kingpin / Quake 2 / FGD entity classname to the active object"""

    bl_idname = "mapmodeltools.pick_entity_class"
    bl_label = "Pick Entity Class"
    bl_property = "classname_choice"
    bl_options = {"REGISTER", "UNDO"}

    kind_filter: StringProperty(default="ALL")  # SOLID | POINT | ALL
    classname_choice: EnumProperty(name="Entity Class", items=_enum_entity_classes)

    def invoke(self, context, event):
        obj = context.active_object
        if obj is not None:
            self.kind_filter = "SOLID" if obj.type == "MESH" else "POINT"
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        obj = context.active_object
        cls = (self.classname_choice or "").strip()
        if obj is None or not cls:
            return {"CANCELLED"}
        set_obj_classname(obj, cls)
        defs = default_spawn_properties(cls, game=get_scene_game(context.scene), extra_fgd_path=get_scene_extra_fgd(context.scene))
        cur_kv = get_obj_kv_dict(obj)
        for k, v in defs.items():
            if k not in cur_kv:
                set_obj_kv(obj, k, v)
        apply_entity_viewport_style(obj, cls, context.scene)
        request_overlay_rebuild(context.scene)
        self.report({"INFO"}, f"Set '{obj.name}' classname -> '{cls}'")
        return {"FINISHED"}


class MMT_OT_spawn_entity(Operator):
    """Spawn a Kingpin / Quake 2 point entity at the 3D Cursor with safe defaults & TrenchBroom bounds"""

    bl_idname = "mapmodeltools.spawn_entity"
    bl_label = "Add Kingpin / Q2 Entity"
    bl_property = "classname_choice"
    bl_options = {"REGISTER", "UNDO"}

    kind_filter: StringProperty(default="POINT")
    classname: StringProperty(default="")  # Set directly by Shift+A menu items; blank opens searchable popup!
    classname_choice: EnumProperty(name="Point Entity", items=_enum_entity_classes)

    def invoke(self, context, event):
        if self.classname.strip():
            return self.execute(context)
        self.kind_filter = "POINT"
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        cls = (self.classname or self.classname_choice or "").strip()
        if not cls:
            return {"CANCELLED"}
        scene = context.scene
        game = get_scene_game(scene)
        fgd_p = get_scene_extra_fgd(scene)
        edef = get_entity_def(cls, game=game, extra_fgd_path=fgd_p)
        defs = default_spawn_properties(cls, game=game, extra_fgd_path=fgd_p)

        if cls.lower() in ("light", "junior"):
            ldata = bpy.data.lights.new(name=cls, type="POINT")
            ldata.energy = 200.0
            obj = bpy.data.objects.new(name=cls, object_data=ldata)
        else:
            obj = bpy.data.objects.new(name=cls, object_data=None)

        obj.location = scene.cursor.location.copy()
        set_obj_classname(obj, cls)
        populate_obj_kv_from_dict(obj, defs)
        apply_entity_viewport_style(obj, cls, scene)
        context.collection.objects.link(obj)

        for o in context.selected_objects:
            o.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        request_overlay_rebuild(scene)
        self.report({"INFO"}, f"Spawned '{cls}' ({edef.category if edef else 'Custom'}) at 3D cursor")
        return {"FINISHED"}


class MMT_OT_toggle_spawnflag(Operator):
    """Toggle a single spawnflag bit on the active object without disturbing other bits"""

    bl_idname = "mapmodeltools.toggle_spawnflag"
    bl_label = "Toggle Spawnflag"
    bl_options = {"REGISTER", "UNDO"}

    bit_i32: IntProperty(default=1)
    tip: StringProperty(default="")

    @classmethod
    def description(cls, context, properties):
        return properties.tip or "Toggle entity spawnflag bit"

    def execute(self, context):
        obj = context.active_object
        if obj is None:
            return {"CANCELLED"}
        cur = get_obj_spawnflags(obj)
        set_obj_spawnflags(obj, cur ^ to_u32(self.bit_i32))
        return {"FINISHED"}


class MMT_OT_toggle_kv_flag(Operator):
    """Toggle a bitmask flag inside a named key (e.g. aiflags or count) on the active entity"""

    bl_idname = "mapmodeltools.toggle_kv_flag"
    bl_label = "Toggle Key Flag"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(default="aiflags")
    bit_i32: IntProperty(default=1)
    tip: StringProperty(default="")

    @classmethod
    def description(cls, context, properties):
        return properties.tip or "Toggle flag bit inside entity key"

    def execute(self, context):
        obj = context.active_object
        if obj is None or not self.key:
            return {"CANCELLED"}
        raw = get_obj_kv_value(obj, self.key, "0")
        try:
            cur = to_u32(int(float(raw or "0")))
        except ValueError:
            cur = 0
        nxt = cur ^ to_u32(self.bit_i32)
        set_obj_kv(obj, self.key, str(nxt) if nxt else "")
        return {"FINISHED"}


class MMT_OT_edit_kv_dialog(Operator):
    """Edit a typed entity property (string, number, choice, or RGB color picker)"""

    bl_idname = "mapmodeltools.edit_kv_dialog"
    bl_label = "Edit Property"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(default="")
    prop_type: StringProperty(default="string")
    value: StringProperty(name="Value", default="")
    color_val: FloatVectorProperty(name="Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(1.0, 1.0, 1.0))
    use_255_color: BoolProperty(name="Format 0..255", default=False)
    clear_key: BoolProperty(name="Remove Key", default=False)

    def invoke(self, context, event):
        obj = context.active_object
        if obj is not None and self.key:
            cur = get_obj_kv_value(obj, self.key, "")
            self.value = cur
            if self.prop_type == "color" and cur:
                self.color_val = parse_rgb_triplet(cur)
        self.clear_key = False
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.label(text=f"Key: {self.key}")
        if self.prop_type == "color":
            layout.prop(self, "color_val")
            layout.prop(self, "use_255_color")
        else:
            layout.prop(self, "value")
        layout.prop(self, "clear_key")

    def execute(self, context):
        obj = context.active_object
        if obj is None or not self.key:
            return {"CANCELLED"}
        if self.clear_key:
            set_obj_kv(obj, self.key, "")
        elif self.prop_type == "color":
            set_obj_kv(obj, self.key, format_rgb_triplet(self.color_val, as_255=self.use_255_color))
        else:
            set_obj_kv(obj, self.key, self.value.strip())
        request_overlay_rebuild(context.scene)
        return {"FINISHED"}


class MMT_OT_set_kv_direct(Operator):
    """Set a property key directly to a chosen dropdown value"""

    bl_idname = "mapmodeltools.set_kv_direct"
    bl_label = "Set Property Value"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(default="")
    value: StringProperty(default="")

    def execute(self, context):
        obj = context.active_object
        if obj is None or not self.key:
            return {"CANCELLED"}
        set_obj_kv(obj, self.key, self.value)
        request_overlay_rebuild(context.scene)
        return {"FINISHED"}


class MMT_OT_add_kv(Operator):
    """Add a new custom key-value entry to the active object"""

    bl_idname = "mapmodeltools.add_kv"
    bl_label = "Add Key-Value"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(name="Key", default="targetname")
    value: StringProperty(name="Value", default="")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.active_object
        if obj is None or not self.key.strip():
            return {"CANCELLED"}
        set_obj_kv(obj, self.key.strip(), self.value.strip())
        request_overlay_rebuild(context.scene)
        return {"FINISHED"}


class MMT_OT_remove_kv(Operator):
    """Remove the selected custom key-value row from the active object"""

    bl_idname = "mapmodeltools.remove_kv"
    bl_label = "Remove Key-Value"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None:
            return {"CANCELLED"}
        ocfg = obj.mmt_obj
        idx = ocfg.kv_index
        if 0 <= idx < len(ocfg.kv_items):
            ocfg.kv_items.remove(idx)
            ocfg.kv_index = max(0, idx - 1)
            request_overlay_rebuild(context.scene)
        return {"FINISHED"}


class MMT_OT_add_ws_kv(Operator):
    """Add a custom worldspawn key-value entry"""

    bl_idname = "mapmodeltools.add_ws_kv"
    bl_label = "Add Worldspawn Key"
    bl_options = {"REGISTER", "UNDO"}

    key: StringProperty(name="Key", default="")
    value: StringProperty(name="Value", default="")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        k = self.key.strip()
        if not k:
            return {"CANCELLED"}
        scfg = context.scene.mmt_settings
        for it in scfg.worldspawn_kv_items:
            if it.key == k:
                it.value = self.value.strip()
                return {"FINISHED"}
        ni = scfg.worldspawn_kv_items.add()
        ni.key = k
        ni.value = self.value.strip()
        return {"FINISHED"}


class MMT_OT_remove_ws_kv(Operator):
    """Remove the selected custom worldspawn key-value row"""

    bl_idname = "mapmodeltools.remove_ws_kv"
    bl_label = "Remove Worldspawn Key"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scfg = context.scene.mmt_settings
        idx = scfg.worldspawn_kv_index
        if 0 <= idx < len(scfg.worldspawn_kv_items):
            scfg.worldspawn_kv_items.remove(idx)
            scfg.worldspawn_kv_index = max(0, idx - 1)
        return {"FINISHED"}


class MMT_OT_link_target(Operator):
    """Wire selected source entity(s) -> active target entity via target / targetname"""

    bl_idname = "mapmodeltools.link_target"
    bl_label = "Link Target -> Targetname"
    bl_options = {"REGISTER", "UNDO"}

    link_key: EnumProperty(
        name="Link Key",
        items=[
            ("target", "target (Standard)", ""),
            ("killtarget", "killtarget (Delete)", ""),
            ("pathtarget", "pathtarget (Path/Elevator)", ""),
            ("combattarget", "combattarget (AI Patrol)", ""),
            ("guard_target", "guard_target (AI Guard)", ""),
        ],
        default="target",
    )

    def execute(self, context):
        tgt = context.active_object
        srcs = [o for o in context.selected_objects if o != tgt]
        if tgt is None or not srcs:
            self.report({"WARNING"}, "Select Source object(s), then Shift-select Target object (active).")
            return {"CANCELLED"}
        tname = get_obj_kv_value(tgt, "targetname", "").strip()
        if not tname:
            # Generate clean lowercase targetname from target's name
            import re

            base = re.sub(r"[^a-z0-9_]+", "_", tgt.name.lower()).strip("_") or "ent"
            existing = {get_obj_kv_value(o, "targetname", "") for o in context.scene.objects}
            cand = base
            n = 1
            while cand in existing:
                cand = f"{base}_{n}"
                n += 1
            tname = cand
            set_obj_kv(tgt, "targetname", tname)
        for s in srcs:
            set_obj_kv(s, self.link_key, tname)
        request_overlay_rebuild(context.scene)
        self.report({"INFO"}, f"Linked {len(srcs)} object(s) ({self.link_key}='{tname}') -> '{tgt.name}'")
        return {"FINISHED"}


class MMT_OT_sync_direction_from_object(Operator):
    """Write exact angle, props_steam_machine direction vector, or spotlight mangle from object rotation"""

    bl_idname = "mapmodeltools.sync_direction_from_object"
    bl_label = "Sync Direction From Object"
    bl_options = {"REGISTER", "UNDO"}

    preset_dir: StringProperty(default="")  # "" (from obj) | "UP" (-1) | "DOWN" (-2)

    def execute(self, context):
        obj = context.active_object
        if obj is None:
            return {"CANCELLED"}
        cls_low = get_obj_classname(obj).lower()
        if cls_low == "props_steam_machine":
            if self.preset_dir == "UP":
                set_obj_kv(obj, "angles", "0 0 1")
            elif self.preset_dir == "DOWN":
                set_obj_kv(obj, "angles", "0 0 -1")
            else:
                v = (obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, 1.0))).normalized()
                set_obj_kv(obj, "angles", f"{v.x:.3f} {v.y:.3f} {v.z:.3f}")
        elif cls_low == "light":
            if self.preset_dir == "DOWN":
                set_obj_kv(obj, "mangle", "0 -90 0")
            elif self.preset_dir == "UP":
                set_obj_kv(obj, "mangle", "0 90 0")
            else:
                fwd = (obj.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
                yaw = math.degrees(math.atan2(fwd.y, fwd.x))
                pitch = math.degrees(math.asin(max(-1.0, min(1.0, fwd.z))))
                set_obj_kv(obj, "mangle", f"{yaw:.1f} {pitch:.1f} 0")
        else:
            if self.preset_dir == "UP":
                set_obj_kv(obj, "angle", "-1")
            elif self.preset_dir == "DOWN":
                set_obj_kv(obj, "angle", "-2")
            else:
                yaw = int(round(math.degrees(obj.matrix_world.to_euler().z))) % 360
                set_obj_kv(obj, "angle", str(yaw))
        request_overlay_rebuild(context.scene)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# 5. One-Click Level-Authoring Brush, Clip, Scale & Visibility Helpers
# ---------------------------------------------------------------------------

class MMT_OT_add_origin_brush(Operator):
    """Create a 16u CONTENTS_ORIGIN pivot cube at the active object's origin and parent it to the rotating entity"""

    bl_idname = "mapmodeltools.add_origin_brush"
    bl_label = "Add Origin Brush at Pivot"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        parent = context.active_object
        scene = context.scene
        loc = parent.matrix_world.translation.copy() if parent is not None else scene.cursor.location.copy()
        sz = quake_to_blend(16.0, scene)

        me = bpy.data.meshes.new("OriginBrush")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=sz)
        bm.to_mesh(me)
        bm.free()

        resolver = get_scene_resolver(scene)
        preset = KINGPIN_MATERIAL_PRESETS["ORIGIN"]
        mat = get_or_create_game_material(preset.texture_override, resolver, contents=preset.contents, surface=preset.surface, value=0)
        me.materials.append(mat)

        obj = bpy.data.objects.new(f"{parent.name}_origin" if parent else "origin_brush", me)
        obj.location = loc
        obj.display_type = "WIRE"
        obj.color = (0.95, 0.55, 0.1, 0.9)
        obj.mmt_obj.decompose_mode = "CONVEX"
        context.collection.objects.link(obj)

        if parent is not None:
            obj.parent = parent
            obj.matrix_parent_inverse = parent.matrix_world.inverted()
            # Ensure parent is a rotating brush entity if still worldspawn
            if get_obj_classname(parent) == "worldspawn":
                set_obj_classname(parent, "func_door_rotating")
        request_overlay_rebuild(scene)
        self.report({"INFO"}, f"Added CONTENTS_ORIGIN pivot brush '{obj.name}'")
        return {"FINISHED"}


class MMT_OT_create_playerclip_hull(Operator):
    """Create a tight convex-hull PLAYERCLIP companion object around the active mesh"""

    bl_idname = "mapmodeltools.create_playerclip_hull"
    bl_label = "Add PlayerClip Hull"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"WARNING"}, "Select a mesh object first.")
            return {"CANCELLED"}
        clip_copy = obj.copy()
        clip_copy.data = obj.data.copy()
        clip_copy.name = f"{obj.name}_playerclip"
        clip_copy.display_type = "WIRE"
        clip_copy.mmt_obj.brush_role = "PLAYERCLIP"
        clip_copy.mmt_obj.decompose_mode = "HULL"
        context.collection.objects.link(clip_copy)
        self.report({"INFO"}, f"Created PlayerClip hull helper '{clip_copy.name}'")
        return {"FINISHED"}


class MMT_OT_create_glide_skirt(Operator):
    """Create a Kingpin anti-snag tapered PLAYERCLIP glide skirt (22u vertical -> 60-deg bevel below top) around a jumpable prop"""

    bl_idname = "mapmodeltools.create_glide_skirt"
    bl_label = "Add Anti-Snag Glide Skirt"
    bl_options = {"REGISTER", "UNDO"}

    skirt_vert_u: FloatProperty(name="Vertical Height (u)", default=22.0, min=8.0, max=40.0)
    top_clearance_u: FloatProperty(name="Top Jump Clearance (u)", default=10.0, min=2.0, max=32.0)
    pad_u: FloatProperty(name="Horizontal Pad (u)", default=2.0, min=0.0, max=16.0)

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != "MESH":
            self.report({"WARNING"}, "Select a jumpable mesh prop first.")
            return {"CANCELLED"}
        scene = context.scene
        pts = [obj.matrix_world @ Vector(co) for co in obj.bound_box]
        xs = [p.x for p in pts]
        ys = [p.y for p in pts]
        zs = [p.z for p in pts]
        pad = quake_to_blend(self.pad_u, scene)
        x0, x1 = min(xs) - pad, max(xs) + pad
        y0, y1 = min(ys) - pad, max(ys) + pad
        z0, z_top = min(zs), max(zs)
        h_total = z_top - z0
        z_vert = min(z0 + quake_to_blend(self.skirt_vert_u, scene), z_top - quake_to_blend(4.0, scene))
        z_cap = max(z_vert + quake_to_blend(4.0, scene), z_top - quake_to_blend(self.top_clearance_u, scene))
        if h_total <= quake_to_blend(12.0, scene):
            z_vert = z0 + h_total * 0.5
            z_cap = z0 + h_total * 0.85
        # 60-degree inward taper: dx = dz / tan(60 deg)
        inset = min((z_cap - z_vert) / math.tan(math.radians(60.0)), (x1 - x0) * 0.35, (y1 - y0) * 0.35)

        me = bpy.data.meshes.new(f"{obj.name}_glide_skirt")
        bm = bmesh.new()
        b0 = [bm.verts.new((x0, y0, z0)), bm.verts.new((x1, y0, z0)), bm.verts.new((x1, y1, z0)), bm.verts.new((x0, y1, z0))]
        b1 = [bm.verts.new((x0, y0, z_vert)), bm.verts.new((x1, y0, z_vert)), bm.verts.new((x1, y1, z_vert)), bm.verts.new((x0, y1, z_vert))]
        b2 = [
            bm.verts.new((x0 + inset, y0 + inset, z_cap)),
            bm.verts.new((x1 - inset, y0 + inset, z_cap)),
            bm.verts.new((x1 - inset, y1 - inset, z_cap)),
            bm.verts.new((x0 + inset, y1 - inset, z_cap)),
        ]
        bm.faces.new(list(reversed(b0)))
        bm.faces.new(b2)
        for i in range(4):
            j = (i + 1) % 4
            bm.faces.new([b0[i], b0[j], b1[j], b1[i]])
            bm.faces.new([b1[i], b1[j], b2[j], b2[i]])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()

        resolver = get_scene_resolver(scene)
        preset = KINGPIN_MATERIAL_PRESETS["PLAYERCLIP"]
        mat = get_or_create_game_material(preset.texture_override, resolver, contents=preset.contents, surface=preset.surface, value=0)
        me.materials.append(mat)

        skirt = bpy.data.objects.new(f"{obj.name}_glide_skirt", me)
        skirt.display_type = "WIRE"
        skirt.mmt_obj.brush_role = "PLAYERCLIP"
        skirt.mmt_obj.decompose_mode = "CONVEX"
        context.collection.objects.link(skirt)
        self.report({"INFO"}, f"Created anti-snag glide skirt '{skirt.name}'")
        return {"FINISHED"}


class MMT_OT_make_hint_skip(Operator):
    """In Edit Mode: set selected faces HINT and unselected SKIP. In Object Mode: spawn a Hint/Skip brush at cursor"""

    bl_idname = "mapmodeltools.make_hint_skip"
    bl_label = "Make Hint / Skip Brush"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        resolver = get_scene_resolver(scene)
        p_hint = KINGPIN_MATERIAL_PRESETS["HINT"]
        p_skip = KINGPIN_MATERIAL_PRESETS["SKIP"]
        m_hint = get_or_create_game_material(p_hint.texture_override, resolver, contents=p_hint.contents, surface=p_hint.surface, value=0)
        m_skip = get_or_create_game_material(p_skip.texture_override, resolver, contents=p_skip.contents, surface=p_skip.surface, value=0)

        obj = context.active_object
        if obj is not None and obj.type == "MESH" and obj.mode == "EDIT":
            me = obj.data
            hi = next((i for i, m in enumerate(me.materials) if m == m_hint), None)
            if hi is None:
                me.materials.append(m_hint)
                hi = len(me.materials) - 1
            si = next((i for i, m in enumerate(me.materials) if m == m_skip), None)
            if si is None:
                me.materials.append(m_skip)
                si = len(me.materials) - 1
            bm = bmesh.from_edit_mesh(me)
            ov_l = bm.faces.layers.int.get(ATTR_FACE_OVERRIDE)
            h_cnt = 0
            for f in bm.faces:
                if f.select:
                    f.material_index = hi
                    h_cnt += 1
                else:
                    f.material_index = si
                if ov_l is not None:
                    f[ov_l] = 0
            bmesh.update_edit_mesh(me, loop_triangles=False, destructive=False)
            obj.mmt_obj.is_structural = True
            self.report({"INFO"}, f"Set {h_cnt} HINT face(s) and {len(bm.faces) - h_cnt} SKIP face(s)")
            return {"FINISHED"}

        # Object Mode: spawn a thin structural Hint/Skip slab at cursor
        sz = quake_to_blend(128.0, scene)
        th = quake_to_blend(8.0, scene)
        me = bpy.data.meshes.new("HintSkipBrush")
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co = Vector((v.co.x * sz, v.co.y * th, v.co.z * sz))
        bm.to_mesh(me)
        bm.free()
        me.materials.append(m_skip)
        me.materials.append(m_hint)
        for poly in me.polygons:
            poly.material_index = 1 if abs(poly.normal.y) > 0.9 and poly.normal.y > 0 else 0
        new_obj = bpy.data.objects.new("HintSkipBrush", me)
        new_obj.location = scene.cursor.location.copy()
        new_obj.display_type = "WIRE"
        new_obj.mmt_obj.is_structural = True
        set_obj_classname(new_obj, "worldspawn")
        context.collection.objects.link(new_obj)
        self.report({"INFO"}, "Spawned structural Hint/Skip brush (+Y face = HINT, others = SKIP)")
        return {"FINISHED"}


class MMT_OT_make_areaportal(Operator):
    """Create a func_areaportal brush entity (auto-linking any selected func_door* to its targetname)"""

    bl_idname = "mapmodeltools.make_areaportal"
    bl_label = "Make AreaPortal"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        resolver = get_scene_resolver(scene)
        p_ap = KINGPIN_MATERIAL_PRESETS["AREAPORTAL"]
        mat = get_or_create_game_material(p_ap.texture_override, resolver, contents=p_ap.contents, surface=p_ap.surface, value=0)

        doors = [o for o in context.selected_objects if o.type == "MESH" and get_obj_classname(o).lower().startswith("func_door")]
        act = context.active_object

        if act is not None and act.type == "MESH" and act not in doors:
            ap_obj = act
            ap_obj.data.materials.clear()
            ap_obj.data.materials.append(mat)
        else:
            sz = quake_to_blend(64.0, scene)
            th = quake_to_blend(8.0, scene)
            me = bpy.data.meshes.new("func_areaportal")
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            for v in bm.verts:
                v.co = Vector((v.co.x * sz, v.co.y * th, v.co.z * quake_to_blend(96.0, scene)))
            bm.to_mesh(me)
            bm.free()
            me.materials.append(mat)
            ap_obj = bpy.data.objects.new("func_areaportal", me)
            ap_obj.location = doors[0].matrix_world.translation.copy() if doors else scene.cursor.location.copy()
            context.collection.objects.link(ap_obj)

        ap_obj.display_type = "WIRE"
        set_obj_classname(ap_obj, "func_areaportal")
        apply_entity_viewport_style(ap_obj, "func_areaportal", scene)

        if doors:
            tname = get_obj_kv_value(ap_obj, "targetname", "").strip()
            if not tname:
                tname = f"ap_{ap_obj.name.lower().replace(' ', '_')}"
                set_obj_kv(ap_obj, "targetname", tname)
            for d in doors:
                set_obj_kv(d, "target", tname)
            request_overlay_rebuild(scene)
            self.report({"INFO"}, f"Created func_areaportal '{tname}' linked to {len(doors)} door(s) (must touch structural walls!)")
        else:
            self.report({"INFO"}, "Created func_areaportal (seal opening with structural brushes & link from door.target)")
        return {"FINISHED"}


class MMT_OT_make_trigger_volume(Operator):
    """Spawn or convert active mesh into a Kingpin / Q2 trigger volume"""

    bl_idname = "mapmodeltools.make_trigger_volume"
    bl_label = "Make Trigger Volume"
    bl_options = {"REGISTER", "UNDO"}

    trigger_class: EnumProperty(
        name="Trigger Class",
        items=[
            ("trigger_multiple", "trigger_multiple", "Repeatable touch trigger"),
            ("trigger_once", "trigger_once", "Single-use touch trigger"),
            ("trigger_push", "trigger_push", "Jump pad / push current"),
            ("trigger_hurt", "trigger_hurt", "Damage / hazard volume"),
            ("trigger_bomb", "trigger_bomb (Crash)", "Crash Squad bomb plant zone"),
            ("ai_territory", "ai_territory (KP SP)", "Hostile gang territory"),
        ],
        default="trigger_multiple",
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        scene = context.scene
        resolver = get_scene_resolver(scene)
        p_tr = KINGPIN_MATERIAL_PRESETS["TRIGGER"]
        mat = get_or_create_game_material(p_tr.texture_override, resolver, contents=p_tr.contents, surface=p_tr.surface, value=0)
        act = context.active_object

        if act is not None and act.type == "MESH" and act.select_get():
            obj = act
            obj.data.materials.clear()
            obj.data.materials.append(mat)
        else:
            sz = quake_to_blend(64.0, scene)
            me = bpy.data.meshes.new(self.trigger_class)
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=sz)
            bm.to_mesh(me)
            bm.free()
            me.materials.append(mat)
            obj = bpy.data.objects.new(self.trigger_class, me)
            obj.location = scene.cursor.location.copy()
            context.collection.objects.link(obj)

        obj.display_type = "WIRE"
        set_obj_classname(obj, self.trigger_class)
        defs = default_spawn_properties(self.trigger_class, game=get_scene_game(scene), extra_fgd_path=get_scene_extra_fgd(scene))
        for k, v in defs.items():
            if not get_obj_kv_value(obj, k):
                set_obj_kv(obj, k, v)
        apply_entity_viewport_style(obj, self.trigger_class, scene)
        request_overlay_rebuild(scene)
        self.report({"INFO"}, f"Configured '{obj.name}' as {self.trigger_class}")
        return {"FINISHED"}


class MMT_OT_spawn_player_scale_ref(Operator):
    """Spawn a non-exported player scale guide (Kingpin 32x32x72 w/ 18u step & 36u eye, or Quake 2 32x32x56)"""

    bl_idname = "mapmodeltools.spawn_player_scale_ref"
    bl_label = "Spawn Player Scale Guide"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        scene = context.scene
        is_kp = get_scene_game(scene) == "kingpin"
        w = quake_to_blend(32.0, scene)
        h = quake_to_blend(72.0 if is_kp else 56.0, scene)
        step_z = quake_to_blend(18.0, scene)
        eye_z = quake_to_blend(60.0 if is_kp else 46.0, scene)  # 24u origin-above-feet + 36u (KP) / 22u (Q2) viewheight

        me = bpy.data.meshes.new("PlayerScaleRef")
        bm = bmesh.new()
        hw = w * 0.5
        # Build stacked segments marking 0 -> 18u step -> eye height -> head height
        rings = []
        for z in (0.0, step_z, eye_z, h):
            rings.append([
                bm.verts.new((-hw, -hw, z)),
                bm.verts.new(( hw, -hw, z)),
                bm.verts.new(( hw,  hw, z)),
                bm.verts.new((-hw,  hw, z)),
            ])
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
        for ri in range(len(rings) - 1):
            r0, r1 = rings[ri], rings[ri + 1]
            for k in range(4):
                k2 = (k + 1) % 4
                bm.faces.new([r0[k], r0[k2], r1[k2], r1[k]])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()

        lbl = "Kingpin_PlayerRef_32x32x72" if is_kp else "Quake2_PlayerRef_32x32x56"
        obj = bpy.data.objects.new(lbl, me)
        obj.location = scene.cursor.location.copy()
        obj.display_type = "WIRE"
        obj.color = (0.15, 0.95, 0.35, 0.9)
        obj.mmt_obj.export_enabled = False
        context.collection.objects.link(obj)
        self.report({"INFO"}, f"Spawned non-exported scale guide '{lbl}' (rings at 18u step & eye level)")
        return {"FINISHED"}


class MMT_OT_setup_quake_grid(Operator):
    """Configure Blender viewport grid, clip distance, Walk Nav height, and UV Lock for Quake/Kingpin mapping"""

    bl_idname = "mapmodeltools.setup_quake_grid"
    bl_label = "Setup Quake Grid & Viewport"
    bl_options = {"REGISTER", "UNDO"}

    preset: EnumProperty(
        name="Scale Mode",
        items=[
            ("QUAKE_1_1", "1:1 Quake Units (16u Grid)", "1 Blender unit = 1 Quake unit, clip_end = 16384"),
            ("METRIC_32", "Metric 32u/m (0.5m = 16u Grid)", "32 Quake units = 1 Blender meter, clip_end = 500"),
        ],
        default="METRIC_32",
    )
    grid_units: EnumProperty(
        name="Grid Snap Increment",
        items=[("1", "1u", ""), ("2", "2u", ""), ("4", "4u", ""), ("8", "8u", ""), ("16", "16u", ""), ("32", "32u", ""), ("64", "64u", "")],
        default="16",
    )

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        scene = context.scene
        scfg = scene.mmt_settings
        g_u = float(self.grid_units)
        if self.preset == "QUAKE_1_1":
            scfg.scale = 1.0
            grid_sz = g_u
            clip_start, clip_end = 2.0, 16384.0
        else:
            scfg.scale = 32.0
            grid_sz = g_u / 32.0
            clip_start, clip_end = 0.05, 512.0

        scfg.grid_snap = g_u
        ts = scene.tool_settings
        if hasattr(ts, "use_transform_correct_face_attributes"):
            ts.use_transform_correct_face_attributes = True
        if hasattr(ts, "use_transform_correct_keep_connected"):
            ts.use_transform_correct_keep_connected = True

        # Configure all 3D Views cleanly
        if context.screen:
            for area in context.screen.areas:
                if area.type == "VIEW_3D":
                    for sp in area.spaces:
                        if sp.type == "VIEW_3D":
                            sp.clip_start = clip_start
                            sp.clip_end = clip_end
                            sp.overlay.grid_scale = grid_sz
                            sp.overlay.grid_subdivisions = 4

        # Tune Blender Walk Navigation eye height & jump height to match Kingpin/Q2
        try:
            wn = context.preferences.inputs.walk_navigation
            is_kp = get_scene_game(scene) == "kingpin"
            wn.view_height = quake_to_blend(60.0 if is_kp else 46.0, scene)
            wn.jump_height = quake_to_blend(44.0, scene)
        except Exception:
            pass

        request_overlay_rebuild(scene)
        self.report({"INFO"}, f"Configured {self.preset} ({g_u:g}u grid, clip_end={clip_end:g}, UV Lock ON)")
        return {"FINISHED"}


class MMT_OT_apply_visibility_filters(Operator):
    """Toggle TrenchBroom-style viewport visibility for Clip, Triggers, Hint/Skip, Sky, or Point Entities"""

    bl_idname = "mapmodeltools.apply_visibility_filters"
    bl_label = "Toggle Visibility Filter"

    filter_kind: StringProperty(default="CLIP")  # CLIP | TRIGGERS | HINT | SKY | ENTITIES

    def execute(self, context):
        scene = context.scene
        scfg = scene.mmt_settings
        attr_map = {
            "CLIP": "filter_hide_clip",
            "TRIGGERS": "filter_hide_triggers",
            "HINT": "filter_hide_hint",
            "SKY": "filter_hide_sky",
            "ENTITIES": "filter_hide_entities",
        }
        attr = attr_map.get(self.filter_kind)
        if not attr:
            return {"CANCELLED"}
        hide_val = not bool(getattr(scfg, attr))
        setattr(scfg, attr, hide_val)

        affected = 0
        for obj in scene.objects:
            match = False
            if self.filter_kind == "ENTITIES" and obj.type in ("EMPTY", "LIGHT"):
                match = True
            elif obj.type == "MESH":
                cls_low = get_obj_classname(obj).lower()
                mats = list(obj.data.materials or ())
                c_all = 0
                s_all = 0
                for m in mats:
                    if m and hasattr(m, "mmt_mat"):
                        c_all |= m.mmt_mat.contents_mask()
                        s_all |= m.mmt_mat.surface_mask()
                if self.filter_kind == "CLIP" and (
                    obj.mmt_obj.brush_role == "PLAYERCLIP"
                    or bool(c_all & (CONTENTS_PLAYERCLIP | CONTENTS_MONSTERCLIP))
                ):
                    match = True
                elif self.filter_kind == "TRIGGERS" and (cls_low.startswith(("trigger_", "ai_")) or cls_low in ("func_areaportal", "func_killbox")):
                    match = True
                elif self.filter_kind == "HINT" and bool(s_all & (SURF_HINT | SURF_SKIP)):
                    match = True
                elif self.filter_kind == "SKY" and bool(s_all & SURF_SKY):
                    match = True
            if match:
                obj.hide_viewport = hide_val
                affected += 1
        request_overlay_rebuild(scene)
        self.report({"INFO"}, f"{'Hidden' if hide_val else 'Shown'} {affected} {self.filter_kind.lower()} object(s)")
        return {"FINISHED"}


class MMT_OT_validate_scene(Operator):
    """Run Kingpin / Quake 2 pre-flight map validation across the live Blender scene"""

    bl_idname = "mapmodeltools.validate_scene"
    bl_label = "Validate Scene"

    def execute(self, context):
        scene = context.scene
        scfg = scene.mmt_settings
        ws_kv, brush_ents, point_ents = extract_validation_snapshot(context)
        rep = validate_entities_and_brushes(
            worldspawn_kv=ws_kv,
            brush_entities=brush_ents,
            point_entities=point_ents,
            game=get_scene_game(scene),
            extra_fgd_path=get_scene_extra_fgd(scene),
        )
        scfg.validation_items.clear()
        for iss in rep.issues:
            ni = scfg.validation_items.add()
            ni.severity = iss.severity
            ni.code = iss.code
            ni.message = iss.message
            ni.object_name = iss.object_name
        scfg.validation_index = 0
        scfg.validation_summary = rep.summary()
        self.report({"INFO" if rep.ok else "WARNING"}, rep.summary())
        return {"FINISHED"}


class MMT_OT_select_validation_object(Operator):
    """Select the Blender object associated with the chosen validation issue"""

    bl_idname = "mapmodeltools.select_validation_object"
    bl_label = "Select Issue Object"

    object_name: StringProperty(default="")

    def execute(self, context):
        name = self.object_name.strip()
        if not name:
            return {"CANCELLED"}
        obj = context.scene.objects.get(name)
        if obj is None:
            # Try matching by targetname
            for o in context.scene.objects:
                if get_obj_kv_value(o, "targetname", "") == name:
                    obj = o
                    break
        if obj is None:
            self.report({"WARNING"}, f"Object '{name}' not found in scene.")
            return {"CANCELLED"}
        if context.active_object and context.active_object.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in context.selected_objects:
            o.select_set(False)
        obj.hide_viewport = False
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


CLASSES = (
    MMT_OT_export_map,
    MMT_OT_export_bsp,
    MMT_OT_import_map,
    MMT_OT_stamp_prefab,
    MMT_OT_import_bsp,
    MMT_OT_load_leak_pointfile,
    MMT_OT_patch_bsp_entities,
    MMT_OT_apply_material_preset,
    MMT_OT_toggle_mat_flag,
    MMT_OT_toggle_face_flag,
    MMT_OT_set_face_value,
    MMT_OT_apply_face_preset,
    MMT_OT_clear_face_override,
    MMT_OT_assign_game_texture,
    MMT_OT_toggle_uv_lock,
    MMT_OT_uv_world_box,
    MMT_OT_uv_fit,
    MMT_OT_uv_transform,
    MMT_OT_uv_align_active,
    MMT_OT_uv_aim_flow,
    MMT_OT_pick_entity_class,
    MMT_OT_spawn_entity,
    MMT_OT_toggle_spawnflag,
    MMT_OT_toggle_kv_flag,
    MMT_OT_edit_kv_dialog,
    MMT_OT_set_kv_direct,
    MMT_OT_add_kv,
    MMT_OT_remove_kv,
    MMT_OT_add_ws_kv,
    MMT_OT_remove_ws_kv,
    MMT_OT_link_target,
    MMT_OT_sync_direction_from_object,
    MMT_OT_add_origin_brush,
    MMT_OT_create_playerclip_hull,
    MMT_OT_create_glide_skirt,
    MMT_OT_make_hint_skip,
    MMT_OT_make_areaportal,
    MMT_OT_make_trigger_volume,
    MMT_OT_spawn_player_scale_ref,
    MMT_OT_setup_quake_grid,
    MMT_OT_apply_visibility_filters,
    MMT_OT_validate_scene,
    MMT_OT_select_validation_object,
)


def _menu_export(self, context):
    self.layout.operator(MMT_OT_export_map.bl_idname, text="Kingpin / Quake 2 (.map)")
    self.layout.operator(MMT_OT_export_bsp.bl_idname, text="Kingpin / Quake 2 (.bsp)")


def _menu_import(self, context):
    self.layout.operator(MMT_OT_import_map.bl_idname, text="Kingpin / Quake 2 (.map)")
    self.layout.operator(MMT_OT_import_bsp.bl_idname, text="Kingpin / Quake 2 (.bsp)")


def register_operators() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_export.append(_menu_export)
    bpy.types.TOPBAR_MT_file_import.append(_menu_import)


def unregister_operators() -> None:
    bpy.types.TOPBAR_MT_file_export.remove(_menu_export)
    bpy.types.TOPBAR_MT_file_import.remove(_menu_import)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    _ENUM_CACHE.clear()
