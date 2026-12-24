"""Blender PropertyGroups for Scene (worldspawn/build/filters), Object (unified entity/brush), and Material flags."""
from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    StringProperty,
)
from bpy.types import PropertyGroup

from ..flags import (
    CONTENTS_DETAIL,
    CONTENTS_FENCE,
    CONTENTS_LADDER,
    CONTENTS_LAVA,
    CONTENTS_MIST,
    CONTENTS_MONSTERCLIP,
    CONTENTS_ORIGIN,
    CONTENTS_PLAYERCLIP,
    CONTENTS_SLIME,
    CONTENTS_TRANSLUCENT,
    CONTENTS_WATER,
    CONTENTS_WINDOW,
    KINGPIN_MATERIAL_PRESETS,
    SURF_ALPHA,
    SURF_CONCRETE,
    SURF_FABRIC,
    SURF_FLOWING,
    SURF_GRAVEL,
    SURF_HINT,
    SURF_LIGHT,
    SURF_METAL,
    SURF_METAL_L,
    SURF_NODRAW,
    SURF_SKIP,
    SURF_SKY,
    SURF_SLICK,
    SURF_SPECULAR,
    SURF_TILE,
    SURF_TRANS33,
    SURF_TRANS66,
    SURF_TRANSLIGHT,
    SURF_WARP,
    SURF_WATER,
    SURF_WNDW33,
    SURF_WNDW66,
    SURF_WOOD,
    to_i32,
    to_u32,
)
from .utils import LEGACY_ROLE_TO_CLASS, format_rgb_triplet, parse_rgb_triplet


class MMTKeyValueItem(PropertyGroup):
    key: StringProperty(name="Key", default="")
    value: StringProperty(name="Value", default="")


class MMTValidationIssueItem(PropertyGroup):
    severity: StringProperty(name="Severity", default="WARNING")
    code: StringProperty(name="Code", default="")
    message: StringProperty(name="Message", default="")
    object_name: StringProperty(name="Object", default="")


def _on_overlay_change(self, context) -> None:
    from .overlays import request_overlay_rebuild

    request_overlay_rebuild(context.scene)
    for area in (context.screen.areas if context.screen else ()):
        if area.type == "VIEW_3D":
            area.tag_redraw()


def _on_minlight_color_pick(self, context) -> None:
    self.minlight_color = format_rgb_triplet(self.minlight_color_picker, as_255=False)


def _on_sunlight_color_pick(self, context) -> None:
    self.sunlight_color = format_rgb_triplet(self.sunlight_color_picker, as_255=False)


def _on_fog_color_pick(self, context) -> None:
    self.fogval = format_rgb_triplet(self.fog_color_picker, as_255=False)


class MMTSceneSettings(PropertyGroup):
    game: EnumProperty(
        name="Target Engine",
        items=[
            ("kingpin", "Kingpin: Life of Crime", "Kingpin Valve-220/Standard flags, safety guards & KPX/MH11 support"),
            ("quake2", "Quake 2 / Q2 Engine", "Quake 2, Q2Pro, Q2Remastered, and other Q2-engine games"),
        ],
        default="kingpin",
        update=_on_overlay_change,
    )
    map_format: EnumProperty(
        name="Map Format",
        items=[
            ("valve220", "Quake 2 (Valve 220)", "TrenchBroom & ericw-tools 2.0 native Valve-220 (exact arbitrary UV projection)"),
            ("standard", "Quake 2 (Standard)", "Classic Quake 2 / QuArK / KPRadiant / QERadiant standard face format"),
        ],
        default="valve220",
    )
    bsp_format: EnumProperty(
        name="BSP Format",
        items=[
            ("ibsp", "Vanilla IBSP v38", "Compatible with stock Kingpin 1.21, MH Patch, Quake 2 & KPX"),
            ("qbsp", "Extended QBSP v38 (KPX)", "Extended 32-bit limits via ericw-tools -qbism (KPX / Q2Pro)"),
        ],
        default="ibsp",
    )
    compile_quality: EnumProperty(
        name="BSP Compile",
        items=[
            ("fast", "Fast Playtest (vis -fast + light)", "Quick test compile with fast vis and base radiosity"),
            ("extra4", "High Quality (full vis + light -extra4)", "Full vis and antialiased -extra4 radiosity"),
            ("qbsp_only", "QBSP Geometry Only", "Fast geometry-only compile (no vis or light)"),
        ],
        default="fast",
    )
    gamedir: StringProperty(
        name="Game / Textures Dir",
        description="Kingpin/Q2 game root, main/, baseq2/, or textures/ folder (reads loose files + pak*.pak archives)",
        subtype="DIR_PATH",
        default="",
    )
    ericw_tools_dir: StringProperty(
        name="ericw-tools Dir",
        description="Optional folder containing qbsp, vis, light & bsputil (auto-detected from PATH if blank)",
        subtype="DIR_PATH",
        default="",
    )
    game_exe: StringProperty(
        name="Game Executable",
        description="Optional kingpin_kpx.exe / kingpin.exe / quake2.exe for 1-click Compile & Test",
        subtype="FILE_PATH",
        default="",
    )
    extra_fgd_path: StringProperty(
        name="Custom .fgd",
        description="Optional TrenchBroom .fgd file (e.g. kingpin.fgd, Quake2.fgd, or mod .fgd) merged into entity definitions",
        subtype="FILE_PATH",
        default="",
        update=_on_overlay_change,
    )
    last_compiled_bsp: StringProperty(
        name="Last Compiled BSP",
        description="Path to most recently compiled .bsp (used by fast bsputil entity-only patching)",
        subtype="FILE_PATH",
        default="",
    )
    scale: FloatProperty(
        name="Units per Meter",
        description="Quake units per Blender meter (32 for metric modeling; 1.0 if modeling directly in 1:1 Quake units)",
        default=32.0,
        min=0.01,
        max=1024.0,
        update=_on_overlay_change,
    )
    grid_snap: FloatProperty(
        name="Grid Snap (u)",
        description="Snap exported vertices to Quake grid increment (0 = no snap; 1, 0.5, or 0.25 recommended)",
        default=0.0,
        min=0.0,
        max=64.0,
    )
    default_texture: StringProperty(
        name="Fallback Texture",
        description="Lowercase texture path when an object has no material",
        default="common/0_default",
    )

    # --- Worldspawn General ---
    sky: StringProperty(name="sky", description="worldspawn 'sky' skybox set (sr, pv, st, ty, rc, cp, hl, or custom)", default="sr")
    map_message: StringProperty(name="message", description="worldspawn 'message' (use \\n for two-line title)", default="")
    gravity: StringProperty(name="gravity", description="World gravity in units/s^2 (blank = 800)", default="")
    sounds: StringProperty(name="sounds", description="CD music track number (blank = omit)", default="")
    episode: StringProperty(name="episode", description="Kingpin episode number (SP)", default="")
    nextmap: StringProperty(name="nextmap", description="Quake 2 DM next map name", default="")
    skyrotate: StringProperty(name="skyrotate", description="Quake 2 rotating sky speed deg/s", default="")
    skyaxis: StringProperty(name="skyaxis", description="Quake 2 sky rotation axis 'x y z'", default="")

    # --- Worldspawn Lighting (ericw-tools 2.0) ---
    minlight: StringProperty(name="_minlight", description="0..1 in Q2/Kingpin mode (e.g. 0.08; >1 washes out map)", default="")
    minlight_color: StringProperty(name="_minlight_color", description="RGB (e.g. '0.75 0.82 1.0' or '190 210 255')", default="")
    minlight_color_picker: FloatVectorProperty(name="Pick", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.8, 0.85, 1.0), update=_on_minlight_color_pick)
    minlight_dirt: StringProperty(name="_minlight_dirt", description="'1' applies AO to _minlight", default="")
    sunlight: StringProperty(name="_sunlight", description="Primary directional sun brightness", default="")
    sunlight_color: StringProperty(name="_sunlight_color", description="Primary sun RGB color", default="")
    sunlight_color_picker: FloatVectorProperty(name="Pick", subtype="COLOR", size=3, min=0.0, max=1.0, default=(1.0, 0.95, 0.85), update=_on_sunlight_color_pick)
    sun_mangle: StringProperty(name="_sun_mangle", description="Primary sun 'yaw pitch roll' (e.g. '45 -60 0')", default="")
    sunlight_penumbra: StringProperty(name="_sunlight_penumbra", description="Soft sun shadow penumbra degrees", default="")
    sun2: StringProperty(name="_sun2", description="Secondary sun brightness", default="")
    sun2_color: StringProperty(name="_sun2_color", description="Secondary sun RGB", default="")
    sun2_mangle: StringProperty(name="_sun2_mangle", description="Secondary sun 'yaw pitch roll'", default="")
    sunlight2: StringProperty(name="_sunlight2", description="Upper hemisphere sky dome fill", default="")
    sunlight2_color: StringProperty(name="_sunlight2_color", description="Upper dome RGB", default="")
    sunlight3: StringProperty(name="_sunlight3", description="Lower hemisphere bounce fill", default="")
    sunlight3_color: StringProperty(name="_sunlight3_color", description="Lower dome RGB", default="")
    dirt: StringProperty(name="_dirt", description="Ambient occlusion ('1' recommended)", default="1")
    dirtscale: StringProperty(name="_dirtscale", description="AO strength multiplier (default 1.0)", default="")
    dirtdepth: StringProperty(name="_dirtdepth", description="AO trace depth in units (default 128)", default="")
    dirtgain: StringProperty(name="_dirtgain", description="AO contrast exponent (default 1.0)", default="")
    bounce: StringProperty(name="_bounce", description="Radiosity bounce ('1' on, '0' off)", default="")
    bouncescale: StringProperty(name="_bouncescale", description="Bounce brightness multiplier", default="")
    bouncecolorscale: StringProperty(name="_bouncecolorscale", description="Bounce color saturation (0..1)", default="")
    bouncestyled: StringProperty(name="_bouncestyled", description="'0' recommended for Kingpin FPS", default="0")
    anglescale: StringProperty(name="_anglescale", description="Surface incidence angle shading (0..1)", default="")
    gamma: StringProperty(name="_gamma", description="Lightmap gamma (default 1.0)", default="")

    # --- Worldspawn Fog ---
    fogdensity: StringProperty(name="fogdensity", description="Kingpin OpenGL fog density (e.g. 0.00025)", default="")
    fogval: StringProperty(name="fogval", description="Kingpin OpenGL fog RGB (e.g. '0.30 0.30 0.35')", default="")
    fog_color_picker: FloatVectorProperty(name="Pick", subtype="COLOR", size=3, min=0.0, max=1.0, default=(0.25, 0.28, 0.34), update=_on_fog_color_pick)
    fogdensity2: StringProperty(name="fogdensity2", description="Legacy 3dfx fog density", default="")
    fogval2: StringProperty(name="fogval2", description="Legacy 3dfx fog RGB", default="")

    # Arbitrary extra worldspawn keys (lossless round-trip & TrenchBroom parity)
    worldspawn_kv_items: CollectionProperty(type=MMTKeyValueItem)
    worldspawn_kv_index: IntProperty(default=0)

    # Export Helpers
    wrap_skybox: BoolProperty(name="Wrap Sealed Skybox", default=False)
    skybox_pad: FloatProperty(name="Skybox Padding (u)", default=256.0, min=64.0, max=4096.0)
    add_default_spawn: BoolProperty(name="Add Default Spawn", default=False)
    export_lights: BoolProperty(name="Export Blender Lights", default=True)
    export_empties: BoolProperty(name="Export Entity Empties", default=True)

    # Viewport Overlays & Visibility Filters (TrenchBroom parity)
    overlay_enabled: BoolProperty(name="Show Overlays", default=True, update=_on_overlay_change)
    overlay_target_links: BoolProperty(name="Target Arrows", default=True, update=_on_overlay_change)
    overlay_entity_bounds: BoolProperty(name="Entity Bounds", default=True, update=_on_overlay_change)
    filter_hide_clip: BoolProperty(name="Hide Clip", default=False)
    filter_hide_triggers: BoolProperty(name="Hide Triggers", default=False)
    filter_hide_hint: BoolProperty(name="Hide Hint/Skip", default=False)
    filter_hide_sky: BoolProperty(name="Hide Sky", default=False)
    filter_hide_entities: BoolProperty(name="Hide Entities", default=False)

    # UI fold state
    ui_show_paths: BoolProperty(name="Engine, Format & Paths", default=True)
    ui_show_ws_general: BoolProperty(name="General", default=True)
    ui_show_ws_sun: BoolProperty(name="Sun & Sky", default=False)
    ui_show_ws_ambient: BoolProperty(name="Ambient, Dirt & Bounce", default=False)
    ui_show_ws_fog: BoolProperty(name="Fog", default=False)
    ui_show_ws_custom: BoolProperty(name="Custom Worldspawn Keys", default=False)
    ui_show_helpers: BoolProperty(name="Export Helpers", default=False)
    ui_show_compiler_props: BoolProperty(name="ericw-tools 2.0 Compiler Keys", default=False)
    ui_show_entity_kv: BoolProperty(name="Raw Key-Values", default=False)
    ui_show_mat_contents: BoolProperty(name="Content Flags", default=True)
    ui_show_mat_surface: BoolProperty(name="Surface Flags", default=True)
    ui_show_mat_steps: BoolProperty(name="Footstep Audio Flags", default=False)
    ui_show_mat_currents: BoolProperty(name="Liquid Currents", default=False)

    # Edit Mode quick controls
    uv_nudge_step: IntProperty(name="Nudge (px)", default=8, min=1, max=256)
    face_preset: EnumProperty(
        name="Face Preset",
        items=[(k, p.label, p.description) for k, p in KINGPIN_MATERIAL_PRESETS.items()],
        default="NODRAW",
    )

    # Live Validation results
    validation_items: CollectionProperty(type=MMTValidationIssueItem)
    validation_index: IntProperty(default=0)
    validation_summary: StringProperty(default="")


def _on_legacy_brush_role_update(self, context) -> None:
    role = self.brush_role
    if role == "STRUCTURAL":
        self.classname = "worldspawn"
        self.is_structural = True
    elif role == "DETAIL":
        self.classname = "worldspawn"
        self.is_structural = False
    elif role == "PLAYERCLIP":
        self.classname = "worldspawn"
        self.is_structural = False
    elif role == "CUSTOM":
        if self.custom_classname.strip():
            self.classname = self.custom_classname.strip()
    elif role in LEGACY_ROLE_TO_CLASS:
        self.classname = LEGACY_ROLE_TO_CLASS[role]


def _on_legacy_custom_cls_update(self, context) -> None:
    if self.custom_classname.strip():
        self.classname = self.custom_classname.strip()


class MMTObjectSettings(PropertyGroup):
    export_enabled: BoolProperty(name="Include in Export", default=True)

    # Unified TrenchBroom Entity model (shared across MESH, EMPTY, LIGHT!)
    classname: StringProperty(
        name="Classname",
        description="Kingpin / Quake 2 entity classname (e.g. worldspawn, func_detail, func_door_rotating, info_player_start, light)",
        default="",
        update=_on_overlay_change,
    )
    is_structural: BoolProperty(
        name="Structural (Sealing)",
        description="Seal map hull and split VIS portals (uncheck for fast-VIS detail brushwork)",
        default=False,
    )
    spawnflags: IntProperty(
        name="Spawnflags",
        description="Entity spawnflags bitmask (managed via schema checkboxes)",
        default=0,
    )
    kv_items: CollectionProperty(type=MMTKeyValueItem)
    kv_index: IntProperty(default=0)

    # Mesh brush conversion controls
    decompose_mode: EnumProperty(
        name="Brush Mode",
        items=[
            ("AUTO", "Auto (Smart)", "Convex solids -> 1 brush; concave solids -> BSP plane split; open shells -> thicken"),
            ("CONVEX", "Single Convex / Hull", "Export each island as 1 convex brush (or convex hull)"),
            ("DECOMPOSE", "Force Concave BSP Split", "Always split concave solids into airtight convex brushes"),
            ("THICKEN", "Thicken Open Shell", "Extrude faces inward by Shell Thickness into solid brushes"),
            ("TERRAIN", "Terrain Prisms", "Extrude upward faces down to flat base plane (zero terrain leaks)"),
            ("HULL", "Convex Hull (Clip)", "Wrap entire object in 1 tight convex hull brush (ideal for PLAYERCLIP)"),
        ],
        default="AUTO",
    )
    phong_mode: EnumProperty(
        name="Phong Smoothing",
        items=[
            ("AUTO", "Auto (Smooth Faces)", "Enable _phong 1 when faces are smooth-shaded (protects against flat Auto Smooth modifiers)"),
            ("ON", "Always Smooth (_phong 1)", "Force ericw-tools _phong 1 smoothing on this object"),
            ("OFF", "Always Flat (_phong 0)", "Force flat faceted shading regardless of Blender smooth flags"),
        ],
        default="AUTO",
    )
    shell_thickness: FloatProperty(name="Shell Thickness (u)", default=8.0, min=1.0, max=256.0)
    terrain_base_pad: FloatProperty(name="Terrain Base Depth (u)", default=32.0, min=4.0, max=512.0)
    phong_angle: FloatProperty(name="Phong Angle", default=65.0, min=0.0, max=179.0)
    phong_group: IntProperty(name="Phong Group (0=Auto)", default=0, min=0, max=65535)
    use_uvs: BoolProperty(name="Use Blender UV Map", default=True)
    uv_fallback_scale: FloatProperty(name="Box UV Scale", default=1.0, min=0.01, max=64.0)

    # Legacy v0.1.0 properties (preserved for 100% backwards compatibility with existing .blend files & scripts!)
    brush_role: EnumProperty(
        name="Role / Entity",
        items=[
            ("DETAIL", "World Detail (Default)", "worldspawn with CONTENTS_DETAIL"),
            ("STRUCTURAL", "World Structural (Sealing)", "Sealing structural worldspawn brush"),
            ("PLAYERCLIP", "PlayerClip Volume", "Invisible player collision brush (common/0_clip + CONTENTS_PLAYERCLIP)"),
            ("FUNC_DETAIL", "func_detail", "ericw-tools func_detail entity"),
            ("FUNC_DETAIL_ILLUSIONARY", "func_detail_illusionary", "Non-solid visual detail entity"),
            ("FUNC_WALL", "func_wall", "Solid inline BSP brush entity"),
            ("FUNC_DOOR", "func_door", "Sliding door brush entity"),
            ("FUNC_DOOR_ROTATING", "func_door_rotating", "Hinged rotating door (add a child origin brush!)"),
            ("FUNC_ROTATING", "func_rotating", "Continuously rotating brush entity"),
            ("TRIGGER_PUSH", "trigger_push", "Jump pad / current push trigger volume"),
            ("TRIGGER_HURT", "trigger_hurt", "Damage trigger volume"),
            ("CUSTOM", "Custom Classname", "Use the Classname field"),
        ],
        default="DETAIL",
        update=_on_legacy_brush_role_update,
    )
    custom_classname: StringProperty(name="Custom Classname", default="", update=_on_legacy_custom_cls_update)
    custom_kv_json: StringProperty(name="Legacy Extra KVs", default="")
    obj_minlight: StringProperty(name="_minlight", default="")
    obj_minlight_color: StringProperty(name="_minlight_color", default="")
    obj_shadow: StringProperty(name="_shadow", default="")


class MMTMaterialSettings(PropertyGroup):
    texture_override: StringProperty(
        name="Texture Path",
        description="Explicit lowercase texture path (e.g. bricks/b_sr_m1). Blank derives from Image Texture or material name.",
        default="",
    )
    preset: EnumProperty(
        name="Quick Preset",
        items=[(k, p.label, p.description) for k, p in KINGPIN_MATERIAL_PRESETS.items()],
        default="SOLID_DETAIL",
    )
    light_value: IntProperty(name="Surface Light Value", default=0, min=0, max=20000)

    # Unified 32-bit flag storage (supports ALL 32 TrenchBroom content & surface bits cleanly!)
    contents_bits: IntProperty(name="Content Flags Mask", default=to_i32(CONTENTS_DETAIL))
    surface_bits: IntProperty(name="Surface Flags Mask", default=0)
    flags_v2_init: BoolProperty(name="Flags V2 Initialized", default=True)

    # Legacy v0.1.0 BoolProperty fallbacks (read only if an old v0.1.0 .blend opens before flags_v2_init)
    c_detail: BoolProperty(default=True, options={"HIDDEN"})
    c_window: BoolProperty(default=False, options={"HIDDEN"})
    c_translucent: BoolProperty(default=False, options={"HIDDEN"})
    c_playerclip: BoolProperty(default=False, options={"HIDDEN"})
    c_monsterclip: BoolProperty(default=False, options={"HIDDEN"})
    c_water: BoolProperty(default=False, options={"HIDDEN"})
    c_mist: BoolProperty(default=False, options={"HIDDEN"})
    c_fence: BoolProperty(default=False, options={"HIDDEN"})
    c_lava: BoolProperty(default=False, options={"HIDDEN"})
    c_slime: BoolProperty(default=False, options={"HIDDEN"})
    c_origin: BoolProperty(default=False, options={"HIDDEN"})
    c_ladder: BoolProperty(default=False, options={"HIDDEN"})
    s_light: BoolProperty(default=False, options={"HIDDEN"})
    s_slick: BoolProperty(default=False, options={"HIDDEN"})
    s_sky: BoolProperty(default=False, options={"HIDDEN"})
    s_warp: BoolProperty(default=False, options={"HIDDEN"})
    s_flowing: BoolProperty(default=False, options={"HIDDEN"})
    s_trans33: BoolProperty(default=False, options={"HIDDEN"})
    s_trans66: BoolProperty(default=False, options={"HIDDEN"})
    s_alpha: BoolProperty(default=False, options={"HIDDEN"})
    s_wndw33: BoolProperty(default=False, options={"HIDDEN"})
    s_wndw66: BoolProperty(default=False, options={"HIDDEN"})
    s_translight: BoolProperty(default=False, options={"HIDDEN"})
    s_nodraw: BoolProperty(default=False, options={"HIDDEN"})
    s_hint: BoolProperty(default=False, options={"HIDDEN"})
    s_skip: BoolProperty(default=False, options={"HIDDEN"})
    s_specular: BoolProperty(default=False, options={"HIDDEN"})
    s_concrete: BoolProperty(default=False, options={"HIDDEN"})
    s_metal: BoolProperty(default=False, options={"HIDDEN"})
    s_metal_l: BoolProperty(default=False, options={"HIDDEN"})
    s_wood: BoolProperty(default=False, options={"HIDDEN"})
    s_tile: BoolProperty(default=False, options={"HIDDEN"})
    s_gravel: BoolProperty(default=False, options={"HIDDEN"})
    s_fabric: BoolProperty(default=False, options={"HIDDEN"})
    s_water_step: BoolProperty(default=False, options={"HIDDEN"})

    def contents_mask(self) -> int:
        if "contents_bits" in self or self.flags_v2_init:
            # Check if a legacy v0.1.0 scene mutated c_* without touching contents_bits
            if "contents_bits" not in self and any(k.startswith("c_") for k in self.keys()):
                return self._legacy_contents_mask()
            return to_u32(self.contents_bits)
        return self._legacy_contents_mask()

    def surface_mask(self) -> int:
        if "surface_bits" in self or self.flags_v2_init:
            if "surface_bits" not in self and any(k.startswith("s_") for k in self.keys()):
                return self._legacy_surface_mask()
            return to_u32(self.surface_bits)
        return self._legacy_surface_mask()

    def _legacy_contents_mask(self) -> int:
        m = 0
        for attr, bit in (
            ("c_detail", CONTENTS_DETAIL),
            ("c_window", CONTENTS_WINDOW),
            ("c_translucent", CONTENTS_TRANSLUCENT),
            ("c_playerclip", CONTENTS_PLAYERCLIP),
            ("c_monsterclip", CONTENTS_MONSTERCLIP),
            ("c_water", CONTENTS_WATER),
            ("c_mist", CONTENTS_MIST),
            ("c_fence", CONTENTS_FENCE),
            ("c_lava", CONTENTS_LAVA),
            ("c_slime", CONTENTS_SLIME),
            ("c_origin", CONTENTS_ORIGIN),
            ("c_ladder", CONTENTS_LADDER),
        ):
            if getattr(self, attr, False):
                m |= bit
        return m

    def _legacy_surface_mask(self) -> int:
        m = 0
        for attr, bit in (
            ("s_light", SURF_LIGHT),
            ("s_slick", SURF_SLICK),
            ("s_sky", SURF_SKY),
            ("s_warp", SURF_WARP),
            ("s_flowing", SURF_FLOWING),
            ("s_trans33", SURF_TRANS33),
            ("s_trans66", SURF_TRANS66),
            ("s_alpha", SURF_ALPHA),
            ("s_wndw33", SURF_WNDW33),
            ("s_wndw66", SURF_WNDW66),
            ("s_translight", SURF_TRANSLIGHT),
            ("s_nodraw", SURF_NODRAW),
            ("s_hint", SURF_HINT),
            ("s_skip", SURF_SKIP),
            ("s_specular", SURF_SPECULAR),
            ("s_concrete", SURF_CONCRETE),
            ("s_metal", SURF_METAL),
            ("s_metal_l", SURF_METAL_L),
            ("s_wood", SURF_WOOD),
            ("s_tile", SURF_TILE),
            ("s_gravel", SURF_GRAVEL),
            ("s_fabric", SURF_FABRIC),
            ("s_water_step", SURF_WATER),
        ):
            if getattr(self, attr, False):
                m |= bit
        return m

    def apply_masks(self, contents: int, surface: int, value: int = 0) -> None:
        self.light_value = max(0, int(value))
        self.contents_bits = to_i32(contents)
        self.surface_bits = to_i32(surface)
        self.flags_v2_init = True


CLASSES = (
    MMTKeyValueItem,
    MMTValidationIssueItem,
    MMTSceneSettings,
    MMTObjectSettings,
    MMTMaterialSettings,
)


def register_props() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.mmt_settings = bpy.props.PointerProperty(type=MMTSceneSettings)
    bpy.types.Object.mmt_obj = bpy.props.PointerProperty(type=MMTObjectSettings)
    bpy.types.Material.mmt_mat = bpy.props.PointerProperty(type=MMTMaterialSettings)


def unregister_props() -> None:
    for owner, attr in (
        (bpy.types.Material, "mmt_mat"),
        (bpy.types.Object, "mmt_obj"),
        (bpy.types.Scene, "mmt_settings"),
    ):
        if hasattr(owner, attr):
            delattr(owner, attr)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
