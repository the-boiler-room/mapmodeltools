"""Blender PropertyGroups for Scene (worldspawn lighting/export), Object, and Material Kingpin/Q2 settings."""
from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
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
)


class MMTSceneSettings(PropertyGroup):
    game: EnumProperty(
        name="Target Engine",
        items=[
            ("kingpin", "Kingpin: Life of Crime", "Kingpin Valve-220/Standard flags, safety guards & KPX/MH11 support"),
            ("quake2", "Quake 2 / Q2 Engine", "Quake 2, Q2Pro, Q2Remastered, and other Q2-engine games"),
        ],
        default="kingpin",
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
        description="Kingpin/Q2 game root, main/, baseq2/, or textures/ folder (also reads pak*.pak archives!)",
        subtype="DIR_PATH",
        default="",
    )
    ericw_tools_dir: StringProperty(
        name="ericw-tools Dir",
        description="Optional folder containing qbsp, vis, and light executables (auto-detected from PATH if blank)",
        subtype="DIR_PATH",
        default="",
    )
    scale: FloatProperty(
        name="Units per Meter",
        description="Quake units per Blender meter (32 or 64 for metric modeling; 1.0 if modeling directly in Quake units)",
        default=32.0,
        min=0.01,
        max=1024.0,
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

    # Worldspawn lighting & atmosphere keys (transferred cleanly on import <-> export!)
    sky: StringProperty(
        name="sky",
        description="worldspawn 'sky' key (e.g. sr, pv, st, ty, rc, cp, hl, or custom skybox)",
        default="sr",
    )
    map_message: StringProperty(
        name="message",
        description="worldspawn 'message' (use \\n for two-line title, e.g. My Level\\nAuthor)",
        default="",
    )
    minlight: StringProperty(
        name="_minlight",
        description="worldspawn '_minlight' (0..1 in Q2/Kingpin mode, e.g. 0.08; blank = omit)",
        default="",
    )
    minlight_color: StringProperty(
        name="_minlight_color",
        description="worldspawn '_minlight_color' RGB (e.g. '190 210 255' or '0.75 0.82 1.0'; blank = omit)",
        default="",
    )
    sunlight: StringProperty(
        name="_sunlight",
        description="worldspawn '_sunlight' directional intensity (blank = omit unless Blender Sun light exists)",
        default="",
    )
    sunlight_color: StringProperty(
        name="_sunlight_color",
        description="worldspawn '_sunlight_color' RGB (blank = omit)",
        default="",
    )
    sun_mangle: StringProperty(
        name="_sun_mangle",
        description="worldspawn '_sun_mangle' yaw pitch roll (e.g. '45 -60 0'; blank = omit)",
        default="",
    )
    sunlight2: StringProperty(
        name="_sunlight2",
        description="worldspawn '_sunlight2' upper dome fill (blank = omit)",
        default="",
    )
    sunlight2_color: StringProperty(
        name="_sunlight2_color",
        description="worldspawn '_sunlight2_color' RGB (blank = omit)",
        default="",
    )
    dirt: StringProperty(
        name="_dirt",
        description="worldspawn '_dirt' ambient occlusion toggle ('1' or '0'; blank = default)",
        default="1",
    )
    bouncestyled: StringProperty(
        name="_bouncestyled",
        description="worldspawn '_bouncestyled' ('0' recommended for Kingpin FPS)",
        default="0",
    )
    fogdensity: StringProperty(
        name="fogdensity",
        description="Kingpin OpenGL world fog density (e.g. 0.00025; blank = omit)",
        default="",
    )
    fogval: StringProperty(
        name="fogval",
        description="Kingpin OpenGL world fog RGB (e.g. '0.30 0.30 0.35'; blank = omit)",
        default="",
    )

    wrap_skybox: BoolProperty(
        name="Wrap Sealed Skybox",
        description="Enclose exported geometry in 6 structural SURF_SKY slabs so qbsp -leaktest succeeds immediately",
        default=False,
    )
    skybox_pad: FloatProperty(
        name="Skybox Padding (u)",
        default=256.0,
        min=64.0,
        max=4096.0,
    )
    add_default_spawn: BoolProperty(
        name="Add Default Spawn",
        description="Add info_player_start & info_player_deathmatch if no spawn empties exist in the scene",
        default=False,
    )
    export_lights: BoolProperty(
        name="Export Blender Lights",
        description="Convert Blender Point/Spot/Sun lights into Kingpin/Q2 light entities & worldspawn _sunlight",
        default=True,
    )
    export_empties: BoolProperty(
        name="Export Entity Empties",
        description="Convert Blender Empties into Kingpin/Q2 point entities",
        default=True,
    )


class MMTObjectSettings(PropertyGroup):
    export_enabled: BoolProperty(name="Include in Export", default=True)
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
    brush_role: EnumProperty(
        name="Role / Entity",
        items=[
            ("DETAIL", "World Detail (Default)", "worldspawn with CONTENTS_DETAIL (fast vis, recommended for architecture)"),
            ("STRUCTURAL", "World Structural (Sealing)", "Sealing structural worldspawn brush (use for outer hulls/walls)"),
            ("PLAYERCLIP", "PlayerClip Volume", "Invisible player collision brush (common/0_clip + CONTENTS_PLAYERCLIP)"),
            ("FUNC_DETAIL", "func_detail", "ericw-tools func_detail entity"),
            ("FUNC_DETAIL_ILLUSIONARY", "func_detail_illusionary", "Non-solid visual detail entity"),
            ("FUNC_WALL", "func_wall", "Solid inline BSP brush entity"),
            ("FUNC_DOOR", "func_door", "Sliding door brush entity"),
            ("FUNC_DOOR_ROTATING", "func_door_rotating", "Hinged rotating door (add an origin brush!)"),
            ("FUNC_ROTATING", "func_rotating", "Continuously rotating brush entity"),
            ("TRIGGER_PUSH", "trigger_push", "Jump pad / current push trigger volume"),
            ("TRIGGER_HURT", "trigger_hurt", "Damage trigger volume"),
            ("CUSTOM", "Custom Classname", "Use the Custom Classname field below"),
        ],
        default="DETAIL",
    )
    custom_classname: StringProperty(
        name="Custom Classname",
        description="Explicit Kingpin/Q2 entity classname (for mesh brush entities or Empty point entities)",
        default="",
    )
    custom_kv_json: StringProperty(
        name="Extra KeyValues",
        description="Semicolon-separated key=value pairs (e.g. targetname=door1; speed=120; _minlight=0.15)",
        default="",
    )
    obj_minlight: StringProperty(
        name="_minlight",
        description="Per-entity/group '_minlight' override (e.g. 0.15; blank = inherit world)",
        default="",
    )
    obj_minlight_color: StringProperty(
        name="_minlight_color",
        description="Per-entity/group '_minlight_color' RGB override (blank = inherit)",
        default="",
    )
    obj_shadow: StringProperty(
        name="_shadow",
        description="ericw-tools '_shadow' override ('-1' = no cast shadow, '1' = cast; blank = default)",
        default="",
    )
    shell_thickness: FloatProperty(name="Shell Thickness (u)", default=8.0, min=1.0, max=256.0)
    terrain_base_pad: FloatProperty(name="Terrain Base Depth (u)", default=32.0, min=4.0, max=512.0)
    phong_angle: FloatProperty(name="Phong Angle", default=65.0, min=0.0, max=179.0)
    phong_group: IntProperty(name="Phong Group (0=Auto)", default=0, min=0, max=65535)
    use_uvs: BoolProperty(name="Use Blender UV Map", default=True)
    uv_fallback_scale: FloatProperty(name="Box UV Scale", default=1.0, min=0.01, max=64.0)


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

    # Content flags
    c_detail: BoolProperty(name="Detail", default=True)
    c_window: BoolProperty(name="Window (No Sharp Shadow)", default=False, description="Light-passing non-sealing solid — eliminates harsh shadows on light fixture housings")
    c_translucent: BoolProperty(name="Translucent", default=False)
    c_playerclip: BoolProperty(name="PlayerClip", default=False)
    c_monsterclip: BoolProperty(name="MonsterClip", default=False)
    c_water: BoolProperty(name="Water", default=False)
    c_mist: BoolProperty(name="Mist", default=False)
    c_fence: BoolProperty(name="Fence", default=False)
    c_lava: BoolProperty(name="Lava", default=False)
    c_slime: BoolProperty(name="Slime", default=False)
    c_origin: BoolProperty(name="Origin", default=False)
    c_ladder: BoolProperty(name="Ladder", default=False)

    # Surface flags
    s_light: BoolProperty(name="Light", default=False)
    s_slick: BoolProperty(name="Slick", default=False)
    s_sky: BoolProperty(name="Sky", default=False)
    s_warp: BoolProperty(name="Warp", default=False)
    s_flowing: BoolProperty(name="Flowing", default=False)
    s_trans33: BoolProperty(name="Trans 33%", default=False)
    s_trans66: BoolProperty(name="Trans 66%", default=False)
    s_alpha: BoolProperty(name="Alpha (RGBA)", default=False)
    s_wndw33: BoolProperty(name="Window Refl 33%", default=False)
    s_wndw66: BoolProperty(name="Window Refl 66%", default=False)
    s_translight: BoolProperty(name="Trans Light (MH11+/KPX)", default=False)
    s_nodraw: BoolProperty(name="NoDraw", default=False)
    s_hint: BoolProperty(name="Hint", default=False)
    s_skip: BoolProperty(name="Skip", default=False)
    s_specular: BoolProperty(name="Specular", default=False)
    s_concrete: BoolProperty(name="Concrete", default=False)
    s_metal: BoolProperty(name="Metal", default=False)
    s_metal_l: BoolProperty(name="Metal Light", default=False)
    s_wood: BoolProperty(name="Wood", default=False)
    s_tile: BoolProperty(name="Tile", default=False)
    s_gravel: BoolProperty(name="Gravel", default=False)
    s_fabric: BoolProperty(name="Fabric", default=False)
    s_water_step: BoolProperty(name="Water Step", default=False)

    def contents_mask(self) -> int:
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

    def surface_mask(self) -> int:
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
            setattr(self, attr, bool(contents & bit))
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
            setattr(self, attr, bool(surface & bit))


CLASSES = (MMTSceneSettings, MMTObjectSettings, MMTMaterialSettings)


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
