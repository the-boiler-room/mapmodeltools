"""Clean Blender 3D View Sidebar ('MapModelTools') and Material Properties panels."""
from __future__ import annotations

import bpy
from bpy.types import Panel

from .operators import (
    MMT_OT_apply_material_preset,
    MMT_OT_create_playerclip_hull,
    MMT_OT_export_bsp,
    MMT_OT_export_map,
    MMT_OT_import_bsp,
    MMT_OT_import_map,
)


class MMT_PT_scene_panel(Panel):
    bl_label = "MapModelTools (Kingpin / Q2)"
    bl_idname = "MMT_PT_scene_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    def draw(self, context):
        layout = self.layout
        scfg = context.scene.mmt_settings

        row = layout.row(align=True)
        row.operator(MMT_OT_import_map.bl_idname, text="Import .map", icon="IMPORT")
        row.operator(MMT_OT_import_bsp.bl_idname, text="Import .bsp", icon="IMPORT")

        row2 = layout.row(align=True)
        row2.operator(MMT_OT_export_map.bl_idname, text="Export .map", icon="EXPORT")
        row2.operator(MMT_OT_export_bsp.bl_idname, text="Export .bsp", icon="EXPORT")

        box = layout.box()
        box.label(text="Engine, Format & Paths", icon="SETTINGS")
        box.prop(scfg, "game")
        box.prop(scfg, "map_format")
        box.prop(scfg, "bsp_format")
        box.prop(scfg, "compile_quality")
        box.prop(scfg, "gamedir")
        box.prop(scfg, "ericw_tools_dir")
        box.prop(scfg, "scale")
        box.prop(scfg, "grid_snap")
        box.prop(scfg, "default_texture")

        wbox = layout.box()
        wbox.label(text="Worldspawn Lighting & Sky", icon="WORLD")
        wbox.prop(scfg, "sky")
        wbox.prop(scfg, "map_message")
        wbox.prop(scfg, "minlight")
        wbox.prop(scfg, "minlight_color")
        wbox.prop(scfg, "sunlight")
        wbox.prop(scfg, "sunlight_color")
        wbox.prop(scfg, "sun_mangle")
        wbox.prop(scfg, "sunlight2")
        wbox.prop(scfg, "dirt")
        wbox.prop(scfg, "bouncestyled")
        wbox.prop(scfg, "fogdensity")
        wbox.prop(scfg, "fogval")

        hbox = layout.box()
        hbox.label(text="Export Helpers", icon="MOD_SOLIDIFY")
        hbox.prop(scfg, "wrap_skybox")
        if scfg.wrap_skybox:
            hbox.prop(scfg, "skybox_pad")
        hbox.prop(scfg, "add_default_spawn")
        hbox.prop(scfg, "export_lights")
        hbox.prop(scfg, "export_empties")


class MMT_PT_object_panel(Panel):
    bl_label = "Active Object Brush Settings"
    bl_idname = "MMT_PT_object_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    @classmethod
    def poll(cls, context):
        return context.active_object is not None

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        ocfg = obj.mmt_obj

        layout.prop(ocfg, "export_enabled")
        if not ocfg.export_enabled:
            return

        if obj.type == "MESH":
            layout.prop(ocfg, "brush_role")
            if ocfg.brush_role == "CUSTOM":
                layout.prop(ocfg, "custom_classname")
            layout.prop(ocfg, "decompose_mode")
            if ocfg.decompose_mode in ("AUTO", "THICKEN"):
                layout.prop(ocfg, "shell_thickness")
            if ocfg.decompose_mode == "TERRAIN":
                layout.prop(ocfg, "terrain_base_pad")
            layout.prop(ocfg, "phong_angle")
            layout.prop(ocfg, "phong_group")
            layout.prop(ocfg, "use_uvs")
            layout.prop(ocfg, "uv_fallback_scale")
            layout.prop(ocfg, "obj_minlight")
            layout.prop(ocfg, "obj_minlight_color")
            layout.prop(ocfg, "obj_shadow")
            layout.prop(ocfg, "custom_kv_json")
            layout.operator(MMT_OT_create_playerclip_hull.bl_idname, icon="MOD_WIREFRAME")
        elif obj.type == "EMPTY":
            layout.prop(ocfg, "custom_classname", text="Entity Classname")
            layout.prop(ocfg, "custom_kv_json")


class MMT_PT_material_panel(Panel):
    bl_label = "MapModelTools: Kingpin / Q2 Flags"
    bl_idname = "MMT_PT_material_panel"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"

    @classmethod
    def poll(cls, context):
        return context.material is not None

    def draw(self, context):
        layout = self.layout
        mmt = context.material.mmt_mat

        layout.prop(mmt, "texture_override")
        row = layout.row(align=True)
        row.prop(mmt, "preset", text="")
        row.operator(MMT_OT_apply_material_preset.bl_idname, text="Apply")

        layout.prop(mmt, "light_value")

        cbox = layout.box()
        cbox.label(text="Content Flags")
        grid = cbox.grid_flow(columns=2, align=True)
        for attr in ("c_detail", "c_window", "c_translucent", "c_playerclip", "c_monsterclip", "c_water", "c_mist", "c_fence", "c_lava", "c_slime", "c_origin", "c_ladder"):
            grid.prop(mmt, attr)

        sbox = layout.box()
        sbox.label(text="Surface Flags")
        sgrid = sbox.grid_flow(columns=2, align=True)
        for attr in (
            "s_light", "s_slick", "s_sky", "s_warp", "s_flowing",
            "s_trans33", "s_trans66", "s_alpha", "s_wndw33", "s_wndw66", "s_translight",
            "s_nodraw", "s_hint", "s_skip", "s_specular",
            "s_concrete", "s_metal", "s_metal_l", "s_wood", "s_tile", "s_gravel", "s_fabric", "s_water_step",
        ):
            sgrid.prop(mmt, attr)


CLASSES = (MMT_PT_scene_panel, MMT_PT_object_panel, MMT_PT_material_panel)


def register_panels() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister_panels() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
