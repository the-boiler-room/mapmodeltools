"""TrenchBroom-parity Blender 3D View Sidebar ('MapModelTools'), Add Menu, and Material Flags panels."""
from __future__ import annotations

import bmesh
import bpy
from bpy.types import Menu, Panel, UIList

from ..entity_defs import (
    APPEAR_FLAGS,
    ERICW_BRUSH_COMPILER_PROPS,
    ERICW_LIGHT_PROPS,
    get_entity_def,
    list_entities_by_category,
)
from ..flags import (
    CONTENT_FLAG_ITEMS,
    SURFACE_FLAG_ITEMS,
    to_i32,
    to_u32,
)
from .operators import (
    MMT_OT_add_kv,
    MMT_OT_add_origin_brush,
    MMT_OT_add_ws_kv,
    MMT_OT_apply_face_preset,
    MMT_OT_apply_material_preset,
    MMT_OT_apply_visibility_filters,
    MMT_OT_assign_game_texture,
    MMT_OT_clear_face_override,
    MMT_OT_create_glide_skirt,
    MMT_OT_create_playerclip_hull,
    MMT_OT_edit_kv_dialog,
    MMT_OT_export_bsp,
    MMT_OT_export_map,
    MMT_OT_import_bsp,
    MMT_OT_import_map,
    MMT_OT_link_target,
    MMT_OT_load_leak_pointfile,
    MMT_OT_make_areaportal,
    MMT_OT_make_hint_skip,
    MMT_OT_make_trigger_volume,
    MMT_OT_patch_bsp_entities,
    MMT_OT_pick_entity_class,
    MMT_OT_remove_kv,
    MMT_OT_remove_ws_kv,
    MMT_OT_select_validation_object,
    MMT_OT_set_face_value,
    MMT_OT_set_kv_direct,
    MMT_OT_setup_quake_grid,
    MMT_OT_spawn_entity,
    MMT_OT_spawn_player_scale_ref,
    MMT_OT_stamp_prefab,
    MMT_OT_sync_direction_from_object,
    MMT_OT_toggle_face_flag,
    MMT_OT_toggle_kv_flag,
    MMT_OT_toggle_mat_flag,
    MMT_OT_toggle_spawnflag,
    MMT_OT_toggle_uv_lock,
    MMT_OT_uv_aim_flow,
    MMT_OT_uv_align_active,
    MMT_OT_uv_fit,
    MMT_OT_uv_transform,
    MMT_OT_uv_world_box,
    MMT_OT_validate_scene,
)
from .utils import (
    get_obj_classname,
    get_obj_kv_dict,
    get_obj_spawnflags,
    get_parent_entity_root,
    get_scene_extra_fgd,
    get_scene_game,
    read_bmesh_face_flags,
)

# Categorized flag groups for crisp, zero-clutter TrenchBroom flag grids
_CORE_CONTENT_KEYS = {"solid", "detail", "window", "translucent", "playerclip", "monsterclip", "projectileclip", "areaportal", "water", "mist", "aux", "fence", "lava", "slime", "origin", "ladder"}
_CURRENT_CONTENT_KEYS = {"current_0", "current_90", "current_180", "current_270", "current_up", "current_dn"}
_CORE_SURFACE_KEYS = {"light", "slick", "sky", "warp", "flowing", "trans33", "trans66", "alpha", "wndw33", "wndw66", "translight", "nodraw", "hint", "skip", "specular", "diffuse", "mirror", "reflect_fake", "reflect_light"}
_STEP_SURFACE_KEYS = {"concrete", "metal", "metal_l", "tin", "wood", "tile", "gravel", "fabric", "water_step"}


def _draw_fold_header(layout, data, prop_name: str, label: str, icon: str = "NONE"):
    expanded = bool(getattr(data, prop_name))
    row = layout.row(align=True)
    row.prop(data, prop_name, text=label, icon="TRIA_DOWN" if expanded else "TRIA_RIGHT", emboss=False)
    if icon != "NONE":
        row.label(text="", icon=icon)
    return expanded


def _draw_flag_grid(
    layout,
    items,
    allowed_keys,
    mask: int,
    op_idname: str,
    flag_kind: str,
    columns: int = 2,
) -> None:
    grid = layout.grid_flow(columns=columns, align=True)
    for key, label, bit, tip in items:
        if key not in allowed_keys:
            continue
        is_on = bool(mask & bit)
        op = grid.operator(op_idname, text=label, depress=is_on)
        op.flag_kind = flag_kind
        op.bit_i32 = to_i32(bit)
        op.tip = tip


class MMT_UL_kv_list(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "key", text="", emboss=False)
        row.prop(item, "value", text="", emboss=True)


class MMT_UL_validation_list(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        ic = "ERROR" if item.severity == "ERROR" else ("INFO" if item.severity == "INFO" else "SOLO_ON")
        row = layout.row(align=True)
        row.label(text=item.message, icon=ic)
        if item.object_name:
            op = row.operator(MMT_OT_select_validation_object.bl_idname, text="", icon="RESTRICT_SELECT_OFF")
            op.object_name = item.object_name


# ---------------------------------------------------------------------------
# Panel 1: Scene, Worldspawn & Visibility Filters
# ---------------------------------------------------------------------------

class MMT_PT_scene_panel(Panel):
    bl_label = "MapModelTools (Kingpin / Q2)"
    bl_idname = "MMT_PT_scene_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    def draw(self, context):
        layout = self.layout
        scfg = context.scene.mmt_settings

        # Quick I/O & Build Row
        row = layout.row(align=True)
        row.operator(MMT_OT_import_map.bl_idname, text="Import .map", icon="IMPORT")
        row.operator(MMT_OT_import_bsp.bl_idname, text="Import .bsp", icon="IMPORT")

        row2 = layout.row(align=True)
        row2.operator(MMT_OT_export_map.bl_idname, text="Export .map", icon="EXPORT")
        row2.operator(MMT_OT_export_bsp.bl_idname, text="Build .bsp", icon="PLAY")

        row3 = layout.row(align=True)
        op_launch = row3.operator(MMT_OT_export_bsp.bl_idname, text="Compile & Play", icon="CONSOLE")
        op_launch.launch_game = True
        row3.operator(MMT_OT_patch_bsp_entities.bl_idname, text="Patch Ents", icon="FILE_REFRESH")

        # Viewport Overlays & TrenchBroom Visibility Filters
        fbox = layout.box()
        orow = fbox.row(align=True)
        orow.prop(scfg, "overlay_enabled", text="Overlays", toggle=True, icon="OVERLAY")
        if scfg.overlay_enabled:
            orow.prop(scfg, "overlay_target_links", text="Links", toggle=True)
            orow.prop(scfg, "overlay_entity_bounds", text="Bounds", toggle=True)
        vrow = fbox.row(align=True)
        for fk, lbl, prop_n in (
            ("CLIP", "Clip", "filter_hide_clip"),
            ("TRIGGERS", "Trig", "filter_hide_triggers"),
            ("HINT", "Hint", "filter_hide_hint"),
            ("SKY", "Sky", "filter_hide_sky"),
            ("ENTITIES", "Ents", "filter_hide_entities"),
        ):
            op = vrow.operator(MMT_OT_apply_visibility_filters.bl_idname, text=lbl, depress=not bool(getattr(scfg, prop_n)))
            op.filter_kind = fk

        # Paths & Engine Settings
        pbox = layout.box()
        if _draw_fold_header(pbox, scfg, "ui_show_paths", "Engine, Paths & Grid", "SETTINGS"):
            pbox.prop(scfg, "game")
            pbox.prop(scfg, "map_format")
            pbox.prop(scfg, "bsp_format")
            pbox.prop(scfg, "compile_quality")
            pbox.prop(scfg, "gamedir")
            pbox.prop(scfg, "ericw_tools_dir")
            pbox.prop(scfg, "game_exe")
            pbox.prop(scfg, "extra_fgd_path")
            pbox.prop(scfg, "last_compiled_bsp")
            srow = pbox.row(align=True)
            srow.prop(scfg, "scale")
            srow.prop(scfg, "grid_snap")
            pbox.prop(scfg, "default_texture")
            pbox.operator(MMT_OT_setup_quake_grid.bl_idname, icon="GRID")

        # Worldspawn Inspector (collapsible sub-sections)
        wbox = layout.box()
        wbox.label(text="Worldspawn Properties", icon="WORLD")
        if _draw_fold_header(wbox, scfg, "ui_show_ws_general", "General & Sky"):
            wbox.prop(scfg, "sky")
            wbox.prop(scfg, "map_message")
            wbox.prop(scfg, "gravity")
            wbox.prop(scfg, "sounds")
            if scfg.game == "kingpin":
                wbox.prop(scfg, "episode")
            else:
                wbox.prop(scfg, "nextmap")
                wbox.prop(scfg, "skyrotate")
                wbox.prop(scfg, "skyaxis")

        if _draw_fold_header(wbox, scfg, "ui_show_ws_sun", "Sun & Skylights (ericw-tools)"):
            wbox.prop(scfg, "sunlight")
            r = wbox.row(align=True)
            r.prop(scfg, "sunlight_color")
            r.prop(scfg, "sunlight_color_picker", text="")
            wbox.prop(scfg, "sun_mangle")
            wbox.prop(scfg, "sunlight_penumbra")
            wbox.prop(scfg, "sun2")
            wbox.prop(scfg, "sun2_color")
            wbox.prop(scfg, "sun2_mangle")
            wbox.prop(scfg, "sunlight2")
            wbox.prop(scfg, "sunlight2_color")
            wbox.prop(scfg, "sunlight3")
            wbox.prop(scfg, "sunlight3_color")

        if _draw_fold_header(wbox, scfg, "ui_show_ws_ambient", "Ambient, Dirt & Radiosity"):
            wbox.prop(scfg, "minlight")
            r = wbox.row(align=True)
            r.prop(scfg, "minlight_color")
            r.prop(scfg, "minlight_color_picker", text="")
            wbox.prop(scfg, "minlight_dirt")
            wbox.prop(scfg, "dirt")
            wbox.prop(scfg, "dirtscale")
            wbox.prop(scfg, "dirtdepth")
            wbox.prop(scfg, "dirtgain")
            wbox.prop(scfg, "bounce")
            wbox.prop(scfg, "bouncescale")
            wbox.prop(scfg, "bouncecolorscale")
            wbox.prop(scfg, "bouncestyled")
            wbox.prop(scfg, "anglescale")
            wbox.prop(scfg, "gamma")

        if _draw_fold_header(wbox, scfg, "ui_show_ws_fog", "World Fog"):
            wbox.prop(scfg, "fogdensity")
            r = wbox.row(align=True)
            r.prop(scfg, "fogval")
            r.prop(scfg, "fog_color_picker", text="")
            wbox.prop(scfg, "fogdensity2")
            wbox.prop(scfg, "fogval2")

        if _draw_fold_header(wbox, scfg, "ui_show_ws_custom", f"Custom Worldspawn Keys ({len(scfg.worldspawn_kv_items)})"):
            row_l = wbox.row()
            row_l.template_list("MMT_UL_kv_list", "ws_kv", scfg, "worldspawn_kv_items", scfg, "worldspawn_kv_index", rows=3)
            col_b = row_l.column(align=True)
            col_b.operator(MMT_OT_add_ws_kv.bl_idname, text="", icon="ADD")
            col_b.operator(MMT_OT_remove_ws_kv.bl_idname, text="", icon="REMOVE")

        hbox = layout.box()
        if _draw_fold_header(hbox, scfg, "ui_show_helpers", "Export Helpers", "MOD_SOLIDIFY"):
            hbox.prop(scfg, "wrap_skybox")
            if scfg.wrap_skybox:
                hbox.prop(scfg, "skybox_pad")
            hbox.prop(scfg, "add_default_spawn")
            hbox.prop(scfg, "export_lights")
            hbox.prop(scfg, "export_empties")


# ---------------------------------------------------------------------------
# Panel 2: Unified Entity & Brush Inspector (MESH, EMPTY & LIGHT!)
# ---------------------------------------------------------------------------

class MMT_PT_entity_panel(Panel):
    bl_label = "Entity & Brush Inspector"
    bl_idname = "MMT_PT_entity_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type in ("MESH", "EMPTY", "LIGHT")

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        ocfg = obj.mmt_obj
        scfg = context.scene.mmt_settings

        layout.prop(ocfg, "export_enabled")
        if not ocfg.export_enabled:
            return

        # Show parent-child brush entity membership clearly
        p_root = get_parent_entity_root(obj)
        if p_root is not None and p_root != obj:
            info = layout.box()
            info.label(text=f"Child of '{p_root.name}' ({get_obj_classname(p_root)})", icon="LINKED")

        cls_name = get_obj_classname(obj) or ("worldspawn" if obj.type == "MESH" else "info_player_start")
        edef = get_entity_def(cls_name, game=get_scene_game(context.scene), extra_fgd_path=get_scene_extra_fgd(context.scene))

        # Classname header + Searchable TrenchBroom Picker
        crow = layout.row(align=True)
        crow.prop(ocfg, "classname", text="Class")
        crow.operator(MMT_OT_pick_entity_class.bl_idname, text="", icon="VIEWZOOM")
        if edef is not None and edef.description:
            dbox = layout.box()
            dbox.scale_y = 0.85
            dbox.label(text=edef.description[:90], icon="INFO")

        # Brush geometry controls (MESH only)
        if obj.type == "MESH":
            bbox = layout.box()
            if cls_name in ("worldspawn", "func_group"):
                bbox.prop(ocfg, "is_structural")
            bbox.prop(ocfg, "decompose_mode")
            if ocfg.decompose_mode in ("AUTO", "THICKEN"):
                bbox.prop(ocfg, "shell_thickness")
            if ocfg.decompose_mode == "TERRAIN":
                bbox.prop(ocfg, "terrain_base_pad")
            prow = bbox.row(align=True)
            prow.prop(ocfg, "phong_mode", text="Phong")
            if ocfg.phong_mode != "OFF":
                prow.prop(ocfg, "phong_angle", text="Ang")
            bbox.prop(ocfg, "phong_group")
            urow = bbox.row(align=True)
            urow.prop(ocfg, "use_uvs")
            urow.prop(ocfg, "uv_fallback_scale")

        # Direction / Facing sync helpers for directional entities
        if obj.type in ("EMPTY", "LIGHT") or cls_name in ("func_door", "func_button", "trigger_push", "ai_territory"):
            drow = layout.row(align=True)
            drow.operator(MMT_OT_sync_direction_from_object.bl_idname, text="Use Obj Dir", icon="ORIENTATION_LOCAL").preset_dir = ""
            drow.operator(MMT_OT_sync_direction_from_object.bl_idname, text="Up").preset_dir = "UP"
            drow.operator(MMT_OT_sync_direction_from_object.bl_idname, text="Down").preset_dir = "DOWN"

        # Spawnflags Checkboxes (schema-specific + standard Appearflags row!)
        if cls_name != "worldspawn":
            sf_mask = get_obj_spawnflags(obj)
            sf_box = layout.box()
            sf_box.label(text=f"Spawnflags ({sf_mask})", icon="CHECKBOX_HLT")
            appear_bits = {f.bit for f in APPEAR_FLAGS}
            specific = [f for f in (edef.spawnflags if edef else []) if f.bit not in appear_bits]
            if specific:
                sgrid = sf_box.grid_flow(columns=2, align=True)
                for fb in specific:
                    op = sgrid.operator(MMT_OT_toggle_spawnflag.bl_idname, text=fb.label, depress=bool(sf_mask & fb.bit))
                    op.bit_i32 = to_i32(fb.bit)
                    op.tip = fb.description or f"Spawnflag bit {fb.bit}"
            arow = sf_box.row(align=True)
            for fb, short in ((APPEAR_FLAGS[0], "!Easy"), (APPEAR_FLAGS[1], "!Norm"), (APPEAR_FLAGS[2], "!Hard"), (APPEAR_FLAGS[3], "!DM")):
                op = arow.operator(MMT_OT_toggle_spawnflag.bl_idname, text=short, depress=bool(sf_mask & fb.bit))
                op.bit_i32 = to_i32(fb.bit)
                op.tip = fb.description

        # Schema-Guided Typed Properties Drawer
        kv_map = get_obj_kv_dict(obj)
        schema_props = list(edef.properties.values()) if (edef and cls_name != "worldspawn") else (list(ERICW_LIGHT_PROPS) if obj.type == "LIGHT" else [])
        if schema_props:
            sbox = layout.box()
            sbox.label(text="Entity Properties", icon="PROPERTIES")
            for pdef in schema_props[:20]:
                cur_val = kv_map.get(pdef.name, "")
                if pdef.prop_type == "flags" and pdef.flags:
                    try:
                        f_mask = to_u32(int(float(cur_val or "0")))
                    except ValueError:
                        f_mask = 0
                    sbox.label(text=f"{pdef.label} ({f_mask}):")
                    fgrid = sbox.grid_flow(columns=2, align=True)
                    for fb in pdef.flags[:16]:
                        op = fgrid.operator(MMT_OT_toggle_kv_flag.bl_idname, text=fb.label, depress=bool(f_mask & fb.bit))
                        op.key = pdef.name
                        op.bit_i32 = to_i32(fb.bit)
                        op.tip = fb.description or f"{pdef.name} bit {fb.bit}"
                elif pdef.prop_type == "choices" and pdef.choices and len(pdef.choices) <= 5:
                    row = sbox.row(align=True)
                    row.label(text=pdef.label)
                    for ch in pdef.choices:
                        op = row.operator(MMT_OT_set_kv_direct.bl_idname, text=ch.value or "Def", depress=(cur_val == ch.value))
                        op.key = pdef.name
                        op.value = ch.value
                else:
                    row = sbox.row(align=True)
                    disp = cur_val if cur_val != "" else (f"({pdef.default})" if pdef.default else "—")
                    op = row.operator(MMT_OT_edit_kv_dialog.bl_idname, text=f"{pdef.label}: {disp}", icon="COLOR" if pdef.prop_type == "color" else "NONE")
                    op.key = pdef.name
                    op.prop_type = pdef.prop_type

        # Collapsible ericw-tools 2.0 Compiler & Lighting Properties (on any MESH brush entity/group)
        if obj.type == "MESH":
            cbox = layout.box()
            if _draw_fold_header(cbox, scfg, "ui_show_compiler_props", "ericw-tools 2.0 Compiler Keys", "SHADERFX"):
                for pdef in ERICW_BRUSH_COMPILER_PROPS:
                    cur_val = kv_map.get(pdef.name, "")
                    row = cbox.row(align=True)
                    disp = cur_val if cur_val != "" else "—"
                    op = row.operator(MMT_OT_edit_kv_dialog.bl_idname, text=f"{pdef.name}: {disp}", icon="COLOR" if pdef.prop_type == "color" else "NONE")
                    op.key = pdef.name
                    op.prop_type = pdef.prop_type

        # Arbitrary TrenchBroom Key-Values list (+ / -)
        kbox = layout.box()
        if _draw_fold_header(kbox, scfg, "ui_show_entity_kv", f"All Key-Values ({len(ocfg.kv_items)})", "TEXT"):
            row_l = kbox.row()
            row_l.template_list("MMT_UL_kv_list", "obj_kv", ocfg, "kv_items", ocfg, "kv_index", rows=4)
            col_b = row_l.column(align=True)
            col_b.operator(MMT_OT_add_kv.bl_idname, text="", icon="ADD")
            col_b.operator(MMT_OT_remove_kv.bl_idname, text="", icon="REMOVE")


# ---------------------------------------------------------------------------
# Panel 3: TrenchBroom Edit-Mode Face & UV Inspector
# ---------------------------------------------------------------------------

class MMT_PT_face_panel(Panel):
    bl_label = "Face & UV Inspector (Edit Mode)"
    bl_idname = "MMT_PT_face_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and obj.type == "MESH" and obj.mode == "EDIT"

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        scfg = context.scene.mmt_settings
        bm = bmesh.from_edit_mesh(obj.data)
        sel = [f for f in bm.faces if f.select]
        ref = bm.faces.active if (bm.faces.active and bm.faces.active.select) else (sel[0] if sel else None)

        # Texture Assignment & UV Lock
        tbox = layout.box()
        trow = tbox.row(align=True)
        trow.operator(MMT_OT_assign_game_texture.bl_idname, text="Browse Textures", icon="TEXTURE")
        uv_lock = bool(getattr(context.scene.tool_settings, "use_transform_correct_face_attributes", False))
        trow.operator(MMT_OT_toggle_uv_lock.bl_idname, text="UV Lock", icon="LOCKED" if uv_lock else "UNLOCKED", depress=uv_lock)

        # TrenchBroom UV Alignment Tools
        ubox = layout.box()
        ubox.label(text="UV Alignment", icon="UV")
        r1 = ubox.row(align=True)
        r1.operator(MMT_OT_uv_world_box.bl_idname, text="World Box")
        r1.operator(MMT_OT_uv_align_active.bl_idname, text="Align Active")
        r2 = ubox.row(align=True)
        r2.operator(MMT_OT_uv_fit.bl_idname, text="Fit 1x1").axis = "BOTH"
        r2.operator(MMT_OT_uv_fit.bl_idname, text="Fit U").axis = "U"
        r2.operator(MMT_OT_uv_fit.bl_idname, text="Fit V").axis = "V"
        r3 = ubox.row(align=True)
        r3.operator(MMT_OT_uv_transform.bl_idname, text="-90°").action = "ROT_N90"
        r3.operator(MMT_OT_uv_transform.bl_idname, text="+90°").action = "ROT90"
        r3.operator(MMT_OT_uv_transform.bl_idname, text="Flip U").action = "FLIP_U"
        r3.operator(MMT_OT_uv_transform.bl_idname, text="Flip V").action = "FLIP_V"
        r4 = ubox.row(align=True)
        r4.operator(MMT_OT_uv_transform.bl_idname, text="0.5x").action = "SCALE_HALF"
        r4.operator(MMT_OT_uv_transform.bl_idname, text="2x").action = "SCALE_DOUBLE"
        r4.operator(MMT_OT_uv_aim_flow.bl_idname, text="Flow Down").mode = "DOWN"
        r4.operator(MMT_OT_uv_aim_flow.bl_idname, text="Flow Edge").mode = "EDGE"
        r5 = ubox.row(align=True)
        r5.prop(scfg, "uv_nudge_step", text="px")
        step = float(scfg.uv_nudge_step)
        for lbl, act, amt in (("U-", "NUDGE_U", -step), ("U+", "NUDGE_U", step), ("V-", "NUDGE_V", -step), ("V+", "NUDGE_V", step)):
            op = r5.operator(MMT_OT_uv_transform.bl_idname, text=lbl)
            op.action = act
            op.amount = amt

        if ref is None:
            layout.label(text="Select a face to inspect flags", icon="INFO")
            return

        has_ov, fc, fs, fv = read_bmesh_face_flags(obj, bm, ref)
        mats = obj.data.materials
        mat_name = mats[ref.material_index].name if (mats and 0 <= ref.material_index < len(mats) and mats[ref.material_index]) else "(none)"

        fbox = layout.box()
        fbox.label(text=f"Selected: {len(sel)} face(s) | Mat: {mat_name}", icon="FACESEL")
        srow = fbox.row(align=True)
        srow.label(text="Per-Face Override" if has_ov else "Inheriting Material")
        if has_ov:
            srow.operator(MMT_OT_clear_face_override.bl_idname, text="Reset", icon="LOOP_BACK")

        prow = fbox.row(align=True)
        prow.prop(scfg, "face_preset", text="")
        prow.operator(MMT_OT_apply_face_preset.bl_idname, text="Apply").preset_key = ""

        vrow = fbox.row(align=True)
        vrow.operator(MMT_OT_set_face_value.bl_idname, text=f"Face Light Value: {fv}", icon="LIGHT")

        # Brush Content Flags + Currents
        cbox = layout.box()
        if _draw_fold_header(cbox, scfg, "ui_show_mat_contents", "Brush Contents (Per-Brush in qbsp)"):
            _draw_flag_grid(cbox, CONTENT_FLAG_ITEMS, _CORE_CONTENT_KEYS, fc, MMT_OT_toggle_face_flag.bl_idname, "CONTENT")
        if _draw_fold_header(cbox, scfg, "ui_show_mat_currents", "Liquid Currents"):
            _draw_flag_grid(cbox, CONTENT_FLAG_ITEMS, _CURRENT_CONTENT_KEYS, fc, MMT_OT_toggle_face_flag.bl_idname, "CONTENT")

        # Per-Face Surface Flags + Footsteps
        sfbox = layout.box()
        if _draw_fold_header(sfbox, scfg, "ui_show_mat_surface", "Surface Flags"):
            _draw_flag_grid(sfbox, SURFACE_FLAG_ITEMS, _CORE_SURFACE_KEYS, fs, MMT_OT_toggle_face_flag.bl_idname, "SURFACE")
        if _draw_fold_header(sfbox, scfg, "ui_show_mat_steps", "Footstep Audio Flags"):
            _draw_flag_grid(sfbox, SURFACE_FLAG_ITEMS, _STEP_SURFACE_KEYS, fs, MMT_OT_toggle_face_flag.bl_idname, "SURFACE")


# ---------------------------------------------------------------------------
# Panel 4: Level Authoring Tools, Spawner & Live Validator
# ---------------------------------------------------------------------------

class MMT_PT_tools_panel(Panel):
    bl_label = "Level Tools & Validator"
    bl_idname = "MMT_PT_tools_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MapModelTools"

    def draw(self, context):
        layout = self.layout
        scfg = context.scene.mmt_settings

        # Entity Spawner & Wiring
        ebox = layout.box()
        ebox.label(text="Entities & Wiring", icon="EMPTY_AXIS")
        r1 = ebox.row(align=True)
        r1.operator(MMT_OT_spawn_entity.bl_idname, text="Add Entity...", icon="ADD").classname = ""
        r1.operator(MMT_OT_link_target.bl_idname, text="Link Target", icon="LINKED")
        r2 = ebox.row(align=True)
        r2.operator(MMT_OT_spawn_player_scale_ref.bl_idname, text="Scale Guide", icon="OUTLINER_OB_ARMATURE")
        r2.operator(MMT_OT_stamp_prefab.bl_idname, text="Stamp Prefab", icon="APPEND_BLEND")

        # Brush Volume Helpers
        bbox = layout.box()
        bbox.label(text="Brush & Clip Helpers", icon="CUBE")
        g = bbox.grid_flow(columns=2, align=True)
        g.operator(MMT_OT_add_origin_brush.bl_idname, text="Origin Pivot", icon="PIVOT_ORIGIN")
        g.operator(MMT_OT_create_playerclip_hull.bl_idname, text="Clip Hull", icon="MOD_WIREFRAME")
        g.operator(MMT_OT_create_glide_skirt.bl_idname, text="Glide Skirt", icon="MOD_BEVEL")
        g.operator(MMT_OT_make_hint_skip.bl_idname, text="Hint / Skip", icon="SNAP_GRID")
        g.operator(MMT_OT_make_areaportal.bl_idname, text="AreaPortal", icon="MOD_MASK")
        g.operator(MMT_OT_make_trigger_volume.bl_idname, text="Trigger Vol", icon="META_CUBE")

        # Pre-flight Validator & Leak Pointfile Loader
        vbox = layout.box()
        vrow = vbox.row(align=True)
        vrow.operator(MMT_OT_validate_scene.bl_idname, text="Validate Scene", icon="CHECKMARK")
        vrow.operator(MMT_OT_load_leak_pointfile.bl_idname, text="Load .pts Leak", icon="CURVE_PATH")
        if scfg.validation_summary:
            vbox.label(text=scfg.validation_summary)
        if len(scfg.validation_items) > 0:
            vbox.template_list("MMT_UL_validation_list", "val_list", scfg, "validation_items", scfg, "validation_index", rows=4)


# ---------------------------------------------------------------------------
# Panel 5: Material Properties Panel (All 32 Content + 32 Surface Flags!)
# ---------------------------------------------------------------------------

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
        scfg = context.scene.mmt_settings

        trow = layout.row(align=True)
        trow.prop(mmt, "texture_override")
        trow.operator(MMT_OT_assign_game_texture.bl_idname, text="", icon="TEXTURE")

        row = layout.row(align=True)
        row.prop(mmt, "preset", text="")
        row.operator(MMT_OT_apply_material_preset.bl_idname, text="Apply")

        layout.prop(mmt, "light_value")

        c_mask = mmt.contents_mask()
        s_mask = mmt.surface_mask()

        cbox = layout.box()
        if _draw_fold_header(cbox, scfg, "ui_show_mat_contents", f"Content Flags (0x{c_mask:X})"):
            _draw_flag_grid(cbox, CONTENT_FLAG_ITEMS, _CORE_CONTENT_KEYS, c_mask, MMT_OT_toggle_mat_flag.bl_idname, "CONTENT")
        if _draw_fold_header(cbox, scfg, "ui_show_mat_currents", "Liquid Currents"):
            _draw_flag_grid(cbox, CONTENT_FLAG_ITEMS, _CURRENT_CONTENT_KEYS, c_mask, MMT_OT_toggle_mat_flag.bl_idname, "CONTENT")

        sbox = layout.box()
        if _draw_fold_header(sbox, scfg, "ui_show_mat_surface", f"Surface Flags (0x{s_mask:X})"):
            _draw_flag_grid(sbox, SURFACE_FLAG_ITEMS, _CORE_SURFACE_KEYS, s_mask, MMT_OT_toggle_mat_flag.bl_idname, "SURFACE")
        if _draw_fold_header(sbox, scfg, "ui_show_mat_steps", "Footstep Audio Flags"):
            _draw_flag_grid(sbox, SURFACE_FLAG_ITEMS, _STEP_SURFACE_KEYS, s_mask, MMT_OT_toggle_mat_flag.bl_idname, "SURFACE")


# ---------------------------------------------------------------------------
# Shift+A -> Kingpin / Q2 Entity Categorized Add Menu
# ---------------------------------------------------------------------------

class MMT_MT_add_entity_menu(Menu):
    bl_idname = "MMT_MT_add_entity_menu"
    bl_label = "Kingpin / Q2 Entity"

    def draw(self, context):
        layout = self.layout
        layout.operator(MMT_OT_spawn_entity.bl_idname, text="Search All Entities...", icon="VIEWZOOM").classname = ""
        layout.separator()
        scene = context.scene
        cats = list_entities_by_category(kind="point", game=get_scene_game(scene), extra_fgd_path=get_scene_extra_fgd(scene))
        # Quick common picks directly accessible in Shift+A
        quick_order = [
            "info_player_start", "info_player_deathmatch", "info_gang_start", "info_crash_start",
            "dm_safebag", "dm_cashspawn", "light", "lightflare", "junior",
            "info_null", "target_speaker", "props_steam_machine", "func_timer", "trigger_relay",
            "path_corner", "target_explosion", "weapon_shotgun", "weapon_tommygun", "weapon_heavymachinegun",
            "item_armor_jacket_heavy", "item_health_lg",
        ]
        all_pts = {e.classname for clist in cats.values() for e in clist}
        for cname in quick_order:
            if cname in all_pts:
                layout.operator(MMT_OT_spawn_entity.bl_idname, text=cname).classname = cname


def _draw_add_menu_entry(self, context):
    self.layout.separator()
    self.layout.menu(MMT_MT_add_entity_menu.bl_idname, icon="EMPTY_AXIS")


CLASSES = (
    MMT_UL_kv_list,
    MMT_UL_validation_list,
    MMT_PT_scene_panel,
    MMT_PT_entity_panel,
    MMT_PT_face_panel,
    MMT_PT_tools_panel,
    MMT_PT_material_panel,
    MMT_MT_add_entity_menu,
)


def register_panels() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.VIEW3D_MT_add.append(_draw_add_menu_entry)


def unregister_panels() -> None:
    bpy.types.VIEW3D_MT_add.remove(_draw_add_menu_entry)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
