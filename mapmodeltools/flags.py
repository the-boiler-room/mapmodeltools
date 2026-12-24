"""Kingpin: Life of Crime & Quake 2 complete TrenchBroom content/surface flag bitmasks, presets, and safety guards."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Tuple

# ---------------------------------------------------------------------------
# Content Flags (first trailing integer on each Valve-220 / Standard brush face)
# Complete parity with TrenchBroom Kingpin & Quake 2 GameConfig.cfg
# ---------------------------------------------------------------------------
CONTENTS_SOLID = 0x00000001
CONTENTS_WINDOW = 0x00000002          # Non-sealing, light-passing solid (eliminates harsh lamp shadows!)
CONTENTS_AUX = 0x00000004             # Non-solid 2-sided compiler preset
CONTENTS_LAVA = 0x00000008
CONTENTS_SLIME = 0x00000010
CONTENTS_WATER = 0x00000020
CONTENTS_MIST = 0x00000040            # Non-solid 1-sided (waterfalls, hidden floor caps, visual fog)
CONTENTS_FENCE = 0x00000080           # Solid movement, bullets pass through, 2-sided
CONTENTS_PROJECTILECLIP = 0x00004000  # Valid in Q2; BROKEN IN KINGPIN (causes HOM / acts solid)
CONTENTS_AREAPORTAL = 0x00008000      # Portal blocker (culls vis, sound & fx across sealed openings)
CONTENTS_PLAYERCLIP = 0x00010000
CONTENTS_MONSTERCLIP = 0x00020000
CONTENTS_CURRENT_0 = 0x00040000       # Pushes +X (East, 0 deg)
CONTENTS_CURRENT_90 = 0x00080000      # Pushes +Y (North, 90 deg)
CONTENTS_CURRENT_180 = 0x00100000     # Pushes -X (West, 180 deg)
CONTENTS_CURRENT_270 = 0x00200000     # Pushes -Y (South, 270 deg)
CONTENTS_CURRENT_UP = 0x00400000      # Pushes +Z (Up)
CONTENTS_CURRENT_DOWN = 0x00800000    # Pushes -Z (Down)
CONTENTS_ORIGIN = 0x01000000          # Rotation pivot brush for func_door_rotating / func_rotating
CONTENTS_MONSTER = 0x02000000         # Engine runtime flag (unused in mapping)
CONTENTS_CORPSE = 0x04000000          # Engine runtime flag (unused in mapping)
CONTENTS_DETAIL = 0x08000000          # Non-sealing detail brush (prevents vis bloat)
CONTENTS_TRANSLUCENT = 0x10000000     # Passes light through brush without opaque shadow blocking
CONTENTS_LADDER = 0x20000000          # MUST pair with CONTENTS_PLAYERCLIP / SOLID / MIST in Kingpin!

# ---------------------------------------------------------------------------
# Surface Flags (second trailing integer on each Valve-220 / Standard brush face)
# Complete parity with TrenchBroom Kingpin & Quake 2 GameConfig.cfg
# ---------------------------------------------------------------------------
SURF_LIGHT = 0x00000001
SURF_SLICK = 0x00000002
SURF_SKY = 0x00000004
SURF_WARP = 0x00000008
SURF_TRANS33 = 0x00000010
SURF_TRANS66 = 0x00000020
SURF_FLOWING = 0x00000040
SURF_NODRAW = 0x00000080
SURF_HINT = 0x00000100
SURF_SKIP = 0x00000200
SURF_SPECULAR = 0x00000400
SURF_DIFFUSE = 0x00000800
SURF_ALPHA = 0x00001000
SURF_MIRROR = 0x00002000
SURF_WNDW33 = 0x00004000
SURF_WNDW66 = 0x00008000
SURF_TRANSLIGHT = 0x00010000          # MH Patch 11+ & KPX lit alpha/trans/window surfaces
SURF_WATER = 0x00080000
SURF_CONCRETE = 0x00100000
SURF_FABRIC = 0x00200000
SURF_GRAVEL = 0x00400000
SURF_METAL = 0x00800000
SURF_METAL_L = 0x01000000
SURF_SNOW_TIN = 0x02000000            # CRITICAL LEAK TRAP in ericw-tools 2.0 alpha 8+ on structural brushes!
SURF_TILE = 0x04000000
SURF_WOOD = 0x08000000
SURF_REFLECT_FAKE = 0x10000000
SURF_REFLECT_LIGHT = 0x20000000

CONTENT_FLAG_ITEMS: List[Tuple[str, str, int, str]] = [
    ("solid", "Solid", CONTENTS_SOLID, "Explicit solid content bit (default for normal brushes)"),
    ("detail", "Detail", CONTENTS_DETAIL, "Non-sealing detail brush (prevents vis bloat)"),
    ("window", "Window", CONTENTS_WINDOW, "Non-sealing light-passing solid (avoids harsh shadows on light fixtures)"),
    ("translucent", "Translucent", CONTENTS_TRANSLUCENT, "Allows light to pass through without casting opaque shadows"),
    ("playerclip", "PlayerClip", CONTENTS_PLAYERCLIP, "Blocks player movement only (projectiles pass)"),
    ("monsterclip", "MonsterClip", CONTENTS_MONSTERCLIP, "Blocks NPCs/monsters only"),
    ("projectileclip", "ProjectileClip (Q2)", CONTENTS_PROJECTILECLIP, "Blocks projectiles in Q2 (auto-stripped in Kingpin to prevent HOM)"),
    ("areaportal", "AreaPortal", CONTENTS_AREAPORTAL, "Portal cull brush (blocks vis, sound & fx across openings)"),
    ("water", "Water", CONTENTS_WATER, "Swimmable water volume"),
    ("mist", "Mist", CONTENTS_MIST, "Non-solid 1-sided volume (waterfalls, hidden floor caps, visual fog)"),
    ("aux", "Aux (2-Sided Non-Solid)", CONTENTS_AUX, "Non-solid 2-sided compiler preset"),
    ("fence", "Fence", CONTENTS_FENCE, "Solid movement, bullets pass through, 2-sided"),
    ("lava", "Lava", CONTENTS_LAVA, "Damaging lava volume"),
    ("slime", "Slime", CONTENTS_SLIME, "Damaging acid/slime volume"),
    ("origin", "Origin", CONTENTS_ORIGIN, "Rotation pivot brush for rotating entities"),
    ("ladder", "Ladder", CONTENTS_LADDER, "Climbable ladder (auto-paired with PlayerClip for Kingpin)"),
    ("current_0", "Current 0 (East +X)", CONTENTS_CURRENT_0, "Liquid/conveyor current pushing +X (0 deg)"),
    ("current_90", "Current 90 (North +Y)", CONTENTS_CURRENT_90, "Liquid/conveyor current pushing +Y (90 deg)"),
    ("current_180", "Current 180 (West -X)", CONTENTS_CURRENT_180, "Liquid/conveyor current pushing -X (180 deg)"),
    ("current_270", "Current 270 (South -Y)", CONTENTS_CURRENT_270, "Liquid/conveyor current pushing -Y (270 deg)"),
    ("current_up", "Current Up (+Z)", CONTENTS_CURRENT_UP, "Liquid current pushing upward (+Z)"),
    ("current_dn", "Current Down (-Z)", CONTENTS_CURRENT_DOWN, "Liquid current pushing downward (-Z)"),
]

SURFACE_FLAG_ITEMS: List[Tuple[str, str, int, str]] = [
    ("light", "Light", SURF_LIGHT, "Surface emits radiosity light using light value"),
    ("slick", "Slick", SURF_SLICK, "Low-friction slippery surface"),
    ("sky", "Sky", SURF_SKY, "Renders skybox (seals map when structural)"),
    ("warp", "Warp", SURF_WARP, "Turbulent liquid warp animation"),
    ("flowing", "Flowing", SURF_FLOWING, "Scrolls warped liquid along +U axis"),
    ("trans33", "Trans 33%", SURF_TRANS33, "33% opacity translucent face"),
    ("trans66", "Trans 66%", SURF_TRANS66, "66% opacity translucent face"),
    ("alpha", "Alpha (RGBA)", SURF_ALPHA, "32-bit RGBA TGA cutout/alpha blend"),
    ("wndw33", "Window Refl 33%", SURF_WNDW33, "33% parallax winrefl.tga glass overlay"),
    ("wndw66", "Window Refl 66%", SURF_WNDW66, "66% parallax winrefl.tga glass overlay"),
    ("translight", "Trans Light (MH11+/KPX)", SURF_TRANSLIGHT, "Apply world lightmap to alpha/trans/window faces"),
    ("nodraw", "NoDraw", SURF_NODRAW, "Omitted by renderer"),
    ("hint", "Hint", SURF_HINT, "Forces vis portal split plane"),
    ("skip", "Skip", SURF_SKIP, "Stripped at compile time (pair with Hint)"),
    ("specular", "Specular", SURF_SPECULAR, "Reflects lightflare entities"),
    ("diffuse", "Diffuse", SURF_DIFFUSE, "Legacy Kingpin diffuse surface flag"),
    ("mirror", "Mirror", SURF_MIRROR, "Legacy Kingpin mirror surface flag"),
    ("reflect_fake", "Reflect Fake", SURF_REFLECT_FAKE, "Kingpin fake reflection surface flag"),
    ("reflect_light", "Reflect Light", SURF_REFLECT_LIGHT, "Kingpin light reflection surface flag"),
    ("concrete", "Step: Concrete", SURF_CONCRETE, "Pavement/concrete footstep & impact audio"),
    ("metal", "Step: Metal", SURF_METAL, "Heavy metal footstep & impact audio"),
    ("metal_l", "Step: Metal Light", SURF_METAL_L, "Light metal footstep & impact audio"),
    ("tin", "Step: Tin (Detail Only!)", SURF_SNOW_TIN, "Tin audio — WARNING: auto-stripped on structural brushes (ericw leak trap)"),
    ("wood", "Step: Wood", SURF_WOOD, "Wood footstep & impact audio"),
    ("tile", "Step: Tile", SURF_TILE, "Marble/tile footstep & impact audio"),
    ("gravel", "Step: Gravel", SURF_GRAVEL, "Gravel footstep & impact audio"),
    ("fabric", "Step: Fabric", SURF_FABRIC, "Carpet/rug footstep & impact audio"),
    ("water_step", "Step: Water", SURF_WATER, "Water splash footstep & impact audio"),
]


@dataclass(frozen=True)
class MaterialPreset:
    key: str
    label: str
    description: str
    contents: int
    surface: int
    value: int = 0
    texture_override: str = ""


KINGPIN_MATERIAL_PRESETS: Dict[str, MaterialPreset] = {
    "SOLID_DETAIL": MaterialPreset(
        "SOLID_DETAIL",
        "Standard Detail Brush",
        "Default non-sealing architectural detail brush (fast vis)",
        CONTENTS_DETAIL,
        0,
    ),
    "STRUCTURAL": MaterialPreset(
        "STRUCTURAL",
        "Structural Sealing Brush",
        "Hull-sealing solid world brush (blocks vis & seals against void)",
        0,
        0,
    ),
    "LIGHT_FIXTURE": MaterialPreset(
        "LIGHT_FIXTURE",
        "Light Fixture (No Sharp Shadows)",
        "Sets CONTENTS_WINDOW so wall sconces/lamps don't cast harsh shadow lines behind the housing",
        CONTENTS_WINDOW | CONTENTS_DETAIL,
        SURF_LIGHT,
        200,
    ),
    "GLASS_LIT": MaterialPreset(
        "GLASS_LIT",
        "Lit Glass Window (MH11+/KPX)",
        "Translucent reflective glass (WINDOW + TRANSLUCENT + DETAIL) that passes sunlight and receives world lightmaps",
        CONTENTS_WINDOW | CONTENTS_TRANSLUCENT | CONTENTS_DETAIL,
        SURF_WNDW33 | SURF_TRANSLIGHT,
    ),
    "ALPHA_LIT": MaterialPreset(
        "ALPHA_LIT",
        "Lit Alpha Grate / Cutout",
        "32-bit RGBA alpha cutout with world lighting (MH11+/KPX)",
        CONTENTS_DETAIL,
        SURF_ALPHA | SURF_TRANSLIGHT,
    ),
    "WATER_WARP": MaterialPreset(
        "WATER_WARP",
        "Swimmable Warped Water",
        "Swimmable liquid volume with turbulent warp + translucent light pass",
        CONTENTS_WATER | CONTENTS_TRANSLUCENT,
        SURF_WARP | SURF_TRANS66 | SURF_WATER,
    ),
    "WATERFALL_MIST": MaterialPreset(
        "WATERFALL_MIST",
        "Non-Swimmable Waterfall (Mist)",
        "Flowing warped mist surface players cannot swim up (CONTENTS_MIST)",
        CONTENTS_MIST | CONTENTS_DETAIL,
        SURF_WARP | SURF_FLOWING | SURF_TRANS66 | SURF_WATER,
    ),
    "FENCE_GRATE": MaterialPreset(
        "FENCE_GRATE",
        "Shoot-Through Fence / Grate",
        "Solid to movement while bullets pass through (CONTENTS_FENCE + lit alpha)",
        CONTENTS_FENCE | CONTENTS_DETAIL,
        SURF_ALPHA | SURF_TRANSLIGHT | SURF_METAL_L,
    ),
    "PLAYERCLIP": MaterialPreset(
        "PLAYERCLIP",
        "PlayerClip (Anti-Snag)",
        "Invisible player collision brush (projectiles & bullets pass)",
        CONTENTS_PLAYERCLIP,
        SURF_NODRAW,
        0,
        "common/0_clip",
    ),
    "MONSTERCLIP": MaterialPreset(
        "MONSTERCLIP",
        "MonsterClip (AI Barrier)",
        "Blocks AI/NPC pathing while players and bullets pass freely",
        CONTENTS_MONSTERCLIP,
        SURF_NODRAW,
        0,
        "common/0_clip",
    ),
    "LADDER": MaterialPreset(
        "LADDER",
        "Climbable Ladder Volume",
        "Kingpin-safe ladder (CONTENTS_LADDER paired with CONTENTS_PLAYERCLIP)",
        CONTENTS_LADDER | CONTENTS_PLAYERCLIP,
        SURF_NODRAW,
        0,
        "common/0_clip",
    ),
    "TRIGGER": MaterialPreset(
        "TRIGGER",
        "Trigger Volume",
        "Invisible trigger brush face for trigger_* entities",
        0,
        SURF_NODRAW,
        0,
        "common/0_trigger",
    ),
    "ORIGIN": MaterialPreset(
        "ORIGIN",
        "Rotation Origin Pivot",
        "Marks rotation pivot center for func_door_rotating / func_rotating",
        CONTENTS_ORIGIN,
        SURF_NODRAW,
        0,
        "common/0_origin",
    ),
    "AREAPORTAL": MaterialPreset(
        "AREAPORTAL",
        "AreaPortal Blocker",
        "Seals vis, audio & effects across a doorway or sub-floor pit",
        CONTENTS_AREAPORTAL,
        SURF_NODRAW,
        0,
        "common/0_areaportal",
    ),
    "HINT": MaterialPreset(
        "HINT",
        "VIS Hint Plane",
        "Forces a clean BSP/vis portal split plane (pair other faces with Skip)",
        0,
        SURF_HINT | SURF_NODRAW,
        0,
        "common/0_hint",
    ),
    "SKIP": MaterialPreset(
        "SKIP",
        "Compiler Skip Face",
        "Stripped completely at compile time (used on non-hint faces of Hint brushes)",
        0,
        SURF_SKIP | SURF_NODRAW,
        0,
        "common/0_skip",
    ),
    "SKY": MaterialPreset(
        "SKY",
        "Structural Skybox",
        "Sealing skybox brush face",
        0,
        SURF_SKY,
        0,
        "common/0_sky",
    ),
    "NODRAW": MaterialPreset(
        "NODRAW",
        "Hidden / NoDraw",
        "Non-rendered hidden face",
        CONTENTS_DETAIL,
        SURF_NODRAW,
        0,
        "common/0_nodraw",
    ),
}

_SAFE_TEX_RE = re.compile(r"[^a-z0-9_/]+")


def to_i32(val: int) -> int:
    """Pack an unsigned 32-bit flag bitmask safely into Blender's signed int32 storage."""
    u = int(val) & 0xFFFFFFFF
    return u - 0x100000000 if (u & 0x80000000) else u


def to_u32(val: int) -> int:
    """Unpack Blender's signed int32 storage back to an unsigned 32-bit flag bitmask."""
    return int(val) & 0xFFFFFFFF


def sanitize_texture_name(name: str, default: str = "common/0_default") -> str:
    """Normalize a texture path to Kingpin's strict lowercase/no-space/no-hyphen convention."""
    raw = (name or "").strip().replace("\\", "/")
    if not raw:
        return default
    for ext in (".tga", ".png", ".jpg", ".jpeg", ".wal", ".pcx", ".bmp", ".dds", ".webp"):
        if raw.lower().endswith(ext):
            raw = raw[: -len(ext)]
            break
    raw = re.sub(r"\.\d{3}$", "", raw)
    low = raw.lower().lstrip("/")
    for prefix in ("main/textures/", "textures/"):
        if low.startswith(prefix):
            low = low[len(prefix) :]
            break
    low = low.replace("-", "_").replace(" ", "_").replace(".", "_")
    low = _SAFE_TEX_RE.sub("_", low)
    low = re.sub(r"/{2,}", "/", low).strip("/")
    low = re.sub(r"_{2,}", "_", low)
    if not low:
        return default
    if len(low) > 56:
        parts = low.split("/")
        if len(parts) >= 2:
            low = f"{parts[-2][:24]}/{parts[-1][:30]}"
        else:
            low = low[:56]
    return low


def sanitize_kingpin_flags(
    contents: int,
    surface: int,
    *,
    is_structural: bool = False,
    game: str = "kingpin",
) -> Tuple[int, int, List[str]]:
    """Apply Kingpin engine safety guards and return (contents, surface, warnings)."""
    c = int(contents)
    s = int(surface)
    warns: List[str] = []

    if game == "kingpin":
        # Guard 1: Broken CONTENTS_PROJECTILECLIP (0x4000) causes HOM in Kingpin
        if c & CONTENTS_PROJECTILECLIP:
            c &= ~CONTENTS_PROJECTILECLIP
            warns.append("Stripped CONTENTS_PROJECTILECLIP (0x4000): broken in Kingpin (causes HOM).")

        # Guard 2: Bare CONTENTS_LADDER fails collision traces without PLAYERCLIP / SOLID / MIST
        if (c & CONTENTS_LADDER) and not (c & (CONTENTS_PLAYERCLIP | CONTENTS_SOLID | CONTENTS_MIST)):
            c |= CONTENTS_PLAYERCLIP
            warns.append("Auto-paired CONTENTS_LADDER with CONTENTS_PLAYERCLIP (required by Kingpin).")

        # Guard 3: SURF_SNOW_TIN (0x02000000) on structural brushes causes leaks in ericw-tools 2.0 alpha 8+
        if is_structural and (s & SURF_SNOW_TIN):
            s &= ~SURF_SNOW_TIN
            warns.append(
                "Stripped SURF_SNOW/tin (0x02000000) from structural brush: collides with Q2R SURF_ALPHATEST "
                "and breaks hull sealing in ericw-tools 2.0."
            )

    return c, s, warns
