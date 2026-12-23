"""Blender Import/Export Operators and helper tools for Kingpin / Quake 2 (.map & .bsp)."""
from __future__ import annotations

from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..compiler import CompileSettings, compile_map_to_bsp
from ..exporter import write_map_file
from ..flags import KINGPIN_MATERIAL_PRESETS
from .scene_extract import extract_blender_scene
from .scene_import import import_bsp_into_blender, import_map_into_blender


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
    wrap_skybox: BoolProperty(name="Wrap Sealed Skybox", default=True)
    add_default_spawn: BoolProperty(name="Add Default Spawn", default=True)

    def invoke(self, context, event):
        scfg = getattr(context.scene, "mmt_settings", None)
        if scfg is not None:
            self.game = scfg.game
            self.map_format = scfg.map_format
            self.bsp_format = scfg.bsp_format
            self.compile_quality = scfg.compile_quality
            self.scale = scfg.scale
            self.grid_snap = scfg.grid_snap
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
            self.report({"ERROR"}, comp.summary())
            return {"CANCELLED"}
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
        self.report(
            {"INFO"},
            f"Imported {stats['brushes']} brushes ({stats['faces']} faces), {stats['entities']} entities, {stats['materials']} materials",
        )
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
        self.report(
            {"INFO"},
            f"Imported {stats['meshes']} BSP models ({stats['faces']} faces), {stats['entities']} entities, {stats['materials']} materials",
        )
        return {"FINISHED"}


class MMT_OT_apply_material_preset(Operator):
    """Apply the selected Kingpin / Quake 2 material flag preset to the active material"""

    bl_idname = "mapmodeltools.apply_material_preset"
    bl_label = "Apply Preset"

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
        self.report({"INFO"}, f"Applied preset '{preset.label}' to {mat.name}")
        return {"FINISHED"}


class MMT_OT_create_playerclip_hull(Operator):
    """Create a tight convex-hull PLAYERCLIP companion object around the active mesh"""

    bl_idname = "mapmodeltools.create_playerclip_hull"
    bl_label = "Add PlayerClip Hull"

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


CLASSES = (
    MMT_OT_export_map,
    MMT_OT_export_bsp,
    MMT_OT_import_map,
    MMT_OT_import_bsp,
    MMT_OT_apply_material_preset,
    MMT_OT_create_playerclip_hull,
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
