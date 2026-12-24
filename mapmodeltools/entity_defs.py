"""Built-in Kingpin: Life of Crime, Quake 2, Crash/Bagman & ericw-tools 2.0 entity & property schemas.

Original technical specification authored from public engine, SDK, and ericw-tools 2.0 documentation.
Supports optional runtime merging with any user-supplied TrenchBroom .fgd file via `fgd.parse_fgd_file`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .fgd import ChoiceItem, EntityClassDef, FlagBit, PropertyDef, parse_fgd_file

# ---------------------------------------------------------------------------
# Standard shared property & flag building blocks
# ---------------------------------------------------------------------------

APPEAR_FLAGS: Tuple[FlagBit, ...] = (
    FlagBit(256, "Not in Easy", False, "Omit entity on Easy skill"),
    FlagBit(512, "Not in Normal", False, "Omit entity on Normal skill"),
    FlagBit(1024, "Not in Hard", False, "Omit entity on Hard skill"),
    FlagBit(2048, "Not in Deathmatch", False, "Omit entity in Deathmatch / multiplayer"),
    FlagBit(4096, "Not in Coop", False, "Omit entity in Co-op (Kingpin)"),
)

_MORAL_CHOICES = [
    ChoiceItem("0", "0 - Random"),
    ChoiceItem("1", "1 - Coward"),
    ChoiceItem("2", "2 - Happy"),
    ChoiceItem("3", "3 - Normal"),
    ChoiceItem("4", "4 - Aggressive"),
    ChoiceItem("5", "5 - Berserk"),
    ChoiceItem("6", "6 - Heroic"),
    ChoiceItem("7", "7 - Psychotic"),
]

_CAST_GROUP_CHOICES = [
    ChoiceItem("0", "0 - Neutral"),
    ChoiceItem("1", "1 - Friendly"),
    ChoiceItem("2", "2 - Enemy"),
]

_LIGHT_DELAY_CHOICES = [
    ChoiceItem("0", "0 - Linear (default)"),
    ChoiceItem("1", "1 - Inverse (1/x)"),
    ChoiceItem("2", "2 - Inverse Square (1/x^2)"),
    ChoiceItem("3", "3 - Constant (no attenuation)"),
    ChoiceItem("4", "4 - Local Minlight"),
    ChoiceItem("5", "5 - Softer 1/x^2 (Q3-style)"),
]

_LIGHT_STYLE_CHOICES = [
    ChoiceItem("0", "0 - Normal"),
    ChoiceItem("1", "1 - Flicker A"),
    ChoiceItem("2", "2 - Slow Strong Pulse"),
    ChoiceItem("3", "3 - Candle A"),
    ChoiceItem("4", "4 - Fast Strobe"),
    ChoiceItem("5", "5 - Gentle Pulse"),
    ChoiceItem("6", "6 - Flicker B"),
    ChoiceItem("7", "7 - Candle B"),
    ChoiceItem("8", "8 - Candle C"),
    ChoiceItem("9", "9 - Slow Strobe"),
    ChoiceItem("10", "10 - Fluorescent Flicker"),
    ChoiceItem("11", "11 - Slow Pulse (No Black)"),
]

_ATTENUATION_CHOICES = [
    ChoiceItem("-1", "-1 - Global (everywhere)"),
    ChoiceItem("1", "1 - Normal"),
    ChoiceItem("2", "2 - Idle (medium radius)"),
    ChoiceItem("3", "3 - Static (short radius)"),
]

_DOOR_SOUNDS_CHOICES = [
    ChoiceItem("0", "0 - Default / Audible"),
    ChoiceItem("1", "1 - Silent"),
    ChoiceItem("2", "2 - Heavy Metal"),
    ChoiceItem("3", "3 - Light Metal / Wood"),
    ChoiceItem("4", "4 - Squeak / Industrial"),
]

_STEAM_SOUNDS_CHOICES = [
    ChoiceItem("0", "0 - Default"),
    ChoiceItem("1", "1 - Steam / Sparks"),
    ChoiceItem("2", "2 - Blue Water"),
    ChoiceItem("3", "3 - Brown Water"),
    ChoiceItem("4", "4 - Slime"),
    ChoiceItem("5", "5 - Lava"),
    ChoiceItem("6", "6 - Blood"),
    ChoiceItem("8", "8 - Smoke (TE_SFXSMOKE2)"),
]

_CAST_AIFLAGS: List[FlagBit] = [
    FlagBit(1, "No Walk Face"),
    FlagBit(4, "No Talk"),
    FlagBit(8, "Goal Run"),
    FlagBit(16, "Face Attack"),
    FlagBit(64, "Melee Only"),
    FlagBit(128, "Grenade Guy"),
    FlagBit(256, "Duck Attack"),
    FlagBit(512, "Ignore Enemy on Goal"),
    FlagBit(4096, "Take Cover Ignore Health"),
    FlagBit(32768, "Immortal"),
    FlagBit(262144, "Hold Position"),
    FlagBit(2097152, "Fast Walk"),
    FlagBit(4194304, "Use PlayerClip Hull"),
    FlagBit(8388608, "No Take Cover"),
    FlagBit(33554432, "Keep Talking"),
    FlagBit(268435456, "Run Like Hell"),
]

# ---------------------------------------------------------------------------
# ericw-tools 2.0 compiler properties (available on ALL brush entities & groups!)
# ---------------------------------------------------------------------------

ERICW_BRUSH_COMPILER_PROPS: Tuple[PropertyDef, ...] = (
    PropertyDef("_phong", "choices", "Phong Smooth", "", "Enable smooth vertex normal interpolation across brush seams", [ChoiceItem("", "Auto (from mesh)"), ChoiceItem("0", "0 - Flat"), ChoiceItem("1", "1 - Smooth")]),
    PropertyDef("_phong_angle", "float", "Phong Angle", "65", "Max dihedral angle (degrees) smoothed between adjacent faces"),
    PropertyDef("_phong_angle_concave", "float", "Phong Concave Angle", "", "Optional separate smoothing angle for concave seams"),
    PropertyDef("_phong_group", "integer", "Phong Group ID", "", "Restrict smoothing to brushes sharing this numeric group"),
    PropertyDef("_minlight", "float", "Minlight (0..1)", "", "Minimum light override on this brush group/entity (0..1 in Q2/KP)"),
    PropertyDef("_minlight_color", "color", "Minlight Color", "", "RGB color for _minlight (e.g. '1.0 0.85 0.6' or '255 215 150')"),
    PropertyDef("_minlight_exclude", "string", "Minlight Exclude Tex", "", "Texture name excluded from _minlight (great for lamp housings)"),
    PropertyDef("_autominlight", "choices", "Auto Minlight", "", "Sample nearby lightmap to lift dark moving brush entities", [ChoiceItem("", "Default"), ChoiceItem("0", "0 - Off"), ChoiceItem("1", "1 - On")]),
    PropertyDef("_shadow", "choices", "Cast Shadow", "", "Control shadow casting from detail / mover brush entities", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - Cast Shadow"), ChoiceItem("-1", "-1 - Never Cast Shadow")]),
    PropertyDef("_shadowself", "choices", "Self Shadow Only", "", "Brush casts shadows only onto itself", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_shadowworldonly", "choices", "Shadow World Only", "", "Cast shadows onto worldspawn only, ignoring other bmodels", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_dirt", "choices", "Ambient Occlusion", "", "Per-entity ambient occlusion override", [ChoiceItem("", "Inherit World"), ChoiceItem("1", "1 - Force On"), ChoiceItem("-1", "-1 - Disable")]),
    PropertyDef("_bounce", "choices", "Radiosity Bounce", "", "Control whether this entity emits bounced light", [ChoiceItem("", "Inherit World"), ChoiceItem("1", "1 - On"), ChoiceItem("-1", "-1 - Disable")]),
    PropertyDef("_light_alpha", "choices", "Alpha Mask Shadows", "", "Trace shadows through 32-bit RGBA alpha cutout pixels (grates/fences)", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - Trace Alpha"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_light_twosided", "choices", "Two-Sided Lighting", "", "Light both sides of thin sheets / foliage", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_lightignore", "choices", "Ignore Direct Lights", "", "Receive only _minlight / ambient, ignoring direct lights", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - Ignore")]),
    PropertyDef("_lightcolorscale", "float", "Light Color Scale", "", "Multiplier on light received by this entity (0..2)"),
    PropertyDef("_chop_order", "integer", "CSG Chop Order", "", "Order in which func_group brushes clip touching world faces"),
    PropertyDef("_mirrorinside", "choices", "Mirror Inside", "", "Duplicate inward faces (useful on func_detail_illusionary foliage)", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On")]),
    PropertyDef("_noclipfaces", "choices", "No Clip Faces", "", "Prevent brushes inside this entity from clipping each other", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On")]),
    PropertyDef("_light_channel_mask", "integer", "Light Channel Mask", "", "Bitmask of lighting channels that illuminate this entity"),
    PropertyDef("_shadow_channel_mask", "integer", "Shadow Channel Mask", "", "Bitmask of lighting channels this entity casts shadows in"),
    PropertyDef("_object_channel_mask", "integer", "Object Channel Mask", "", "Bitmask controlling bmodel shadow interaction channels"),
)

# ---------------------------------------------------------------------------
# ericw-tools 2.0 + Kingpin/Q2 point light properties
# ---------------------------------------------------------------------------

ERICW_LIGHT_PROPS: Tuple[PropertyDef, ...] = (
    PropertyDef("light", "float", "Brightness", "300", "Light intensity / radius"),
    PropertyDef("_color", "color", "Color (RGB)", "1.0 1.0 1.0", "Light RGB color (0..1 or 0..255)"),
    PropertyDef("wait", "float", "Attenuation Scale", "1.0", "Distance multiplier (<1 reaches further, >1 tighter falloff)"),
    PropertyDef("delay", "choices", "Falloff Formula", "0", "Attenuation curve (0=Linear, 2=1/x^2, 5=Soft 1/x^2)", _LIGHT_DELAY_CHOICES),
    PropertyDef("style", "choices", "Light Style", "0", "Built-in animated flicker/pulse style (0-11, or >=32 if targetnamed)", _LIGHT_STYLE_CHOICES),
    PropertyDef("targetname", "target_source", "Targetname", "", "Switchable light ID (toggled by triggers/buttons)"),
    PropertyDef("target", "target_destination", "Spotlight Target", "", "Target info_null to aim a directional spotlight"),
    PropertyDef("mangle", "string", "Spotlight Mangle", "", "Spotlight direction 'yaw pitch roll' (e.g. '0 -90 0' straight down)"),
    PropertyDef("angle", "float", "Cone Angle", "", "Outer spotlight cone diameter in degrees (default 40)"),
    PropertyDef("_softangle", "float", "Inner Soft Cone", "", "Inner full-bright spotlight cone diameter for soft penumbra"),
    PropertyDef("_falloff", "float", "Cutoff Distance", "", "Hard maximum distance in Quake units (0 = unlimited)"),
    PropertyDef("_anglescale", "float", "Angle Scale", "", "How strongly surface incidence angle dims this light (0..1)"),
    PropertyDef("_dirt", "choices", "Ambient Occlusion", "", "Override world _dirt for this light", [ChoiceItem("", "Inherit"), ChoiceItem("1", "1 - On"), ChoiceItem("-1", "-1 - Off")]),
    PropertyDef("_deviance", "float", "Area Light Radius", "", "Jitter radius for soft area-light penumbra shadows"),
    PropertyDef("_samples", "integer", "Area Light Samples", "", "Sample count when _deviance > 0 (e.g. 16)"),
    PropertyDef("_sun", "choices", "Entity Sun Mode", "", "Turn this light into a directional sun", [ChoiceItem("", "Point/Spot"), ChoiceItem("1", "1 - Directional Sun")]),
    PropertyDef("_sunlight2", "choices", "Upper Dome Fill", "", "Use this light as an upper hemisphere sky dome", [ChoiceItem("", "Off"), ChoiceItem("1", "1 - Upper Dome")]),
    PropertyDef("_sunlight3", "choices", "Lower Dome Fill", "", "Use this light as a lower hemisphere bounce dome", [ChoiceItem("", "Off"), ChoiceItem("1", "1 - Lower Dome")]),
    PropertyDef("_suntexture", "string", "Sun Sky Texture", "", "Restrict entity sun/dome to faces with this sky texture"),
    PropertyDef("_surface", "string", "Surface Light Tex", "", "Make this light act as a template for faces using this texture"),
    PropertyDef("_surface_offset", "float", "Surface Offset", "", "Normal offset when emitting from _surface faces"),
    PropertyDef("_project_texture", "string", "Projected Texture", "", "Gobo/cookie texture projected by this spotlight"),
    PropertyDef("_project_mangle", "string", "Project Mangle", "", "Projection yaw pitch roll for _project_texture"),
    PropertyDef("_project_fov", "float", "Project FOV", "", "Field of view in degrees for _project_texture"),
)

# ---------------------------------------------------------------------------
# Worldspawn schema keys (all Kingpin, Quake 2 & ericw-tools 2.0 world keys)
# ---------------------------------------------------------------------------

WORLDSPAWN_EXTRA_KEYS: Tuple[PropertyDef, ...] = (
    PropertyDef("gravity", "integer", "Gravity", "800", "World gravity in units/s^2 (default 800)"),
    PropertyDef("sounds", "integer", "CD Track", "", "Background music track number"),
    PropertyDef("episode", "string", "Episode (KP)", "", "Kingpin singleplayer episode identifier"),
    PropertyDef("nextmap", "string", "Next Map (Q2)", "", "Next DM map rotation target (Quake 2)"),
    PropertyDef("skyrotate", "float", "Sky Rotate (Q2)", "", "Skybox rotation speed deg/s (Quake 2 only; ignored in Kingpin)"),
    PropertyDef("skyaxis", "string", "Sky Axis (Q2)", "", "Skybox rotation vector 'x y z' (Quake 2 only)"),
    PropertyDef("_sunlight_penumbra", "float", "Sun Penumbra", "", "Soft angular spread of primary directional sun in degrees"),
    PropertyDef("_sun2", "float", "Sun #2 Strength", "", "Secondary directional sun intensity"),
    PropertyDef("_sun2_color", "color", "Sun #2 Color", "", "Secondary directional sun RGB color"),
    PropertyDef("_sun2_mangle", "string", "Sun #2 Mangle", "", "Secondary sun 'yaw pitch roll'"),
    PropertyDef("_sunlight3", "float", "Lower Dome Fill", "", "Lower hemisphere ambient bounce fill"),
    PropertyDef("_sunlight3_color", "color", "Lower Dome Color", "", "Lower hemisphere dome RGB color"),
    PropertyDef("_minlight_dirt", "choices", "Minlight Dirt", "", "Apply ambient occlusion to _minlight", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_dirtmode", "choices", "Dirt Mode", "", "0 = ordered rays, 1 = randomized rays", [ChoiceItem("", "Default"), ChoiceItem("0", "0 - Ordered"), ChoiceItem("1", "1 - Random")]),
    PropertyDef("_dirtdepth", "float", "Dirt Depth", "", "Occlusion trace length in Quake units (default 128)"),
    PropertyDef("_dirtscale", "float", "Dirt Scale", "", "Ambient occlusion strength multiplier (default 1.0)"),
    PropertyDef("_dirtgain", "float", "Dirt Gain", "", "Ambient occlusion contrast curve exponent (default 1.0)"),
    PropertyDef("_dirtangle", "float", "Dirt Angle", "", "Cone half-angle for AO rays (default 88)"),
    PropertyDef("_bounce", "choices", "Radiosity Bounce", "", "Enable bounced radiosity lighting", [ChoiceItem("", "Default"), ChoiceItem("1", "1 - On"), ChoiceItem("0", "0 - Off")]),
    PropertyDef("_bouncescale", "float", "Bounce Scale", "", "Intensity multiplier for bounced radiosity"),
    PropertyDef("_bouncecolorscale", "float", "Bounce Color Scale", "", "How strongly texture color tints bounce light (0..1)"),
    PropertyDef("_anglescale", "float", "Global Angle Scale", "", "Surface incidence shading factor (0..1)"),
    PropertyDef("_gamma", "float", "Lightmap Gamma", "", "Lightmap output gamma curve (default 1.0)"),
    PropertyDef("_range", "float", "Global Light Range", "", "Global attenuation multiplier across all point lights"),
    PropertyDef("fogdensity2", "float", "Fog Density (3dfx)", "", "Legacy 3dfx fog density (Kingpin)"),
    PropertyDef("fogval2", "color", "Fog Color (3dfx)", "", "Legacy 3dfx fog RGB (Kingpin)"),
)


def _p(name: str, ptype: str = "string", label: str = "", default: str = "", desc: str = "",
       choices: Optional[Sequence[ChoiceItem]] = None, flags: Optional[Sequence[FlagBit]] = None) -> PropertyDef:
    return PropertyDef(
        name=name,
        prop_type=ptype,
        label=label or name,
        default=default,
        description=desc,
        choices=list(choices or ()),
        flags=list(flags or ()),
    )


def _make_ent(
    classname: str,
    kind: str,
    category: str,
    description: str,
    *,
    props: Sequence[PropertyDef] = (),
    spawnflags: Sequence[FlagBit] = (),
    bounds: Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = None,
    color: Tuple[float, float, float] = (0.6, 0.6, 0.6),
    include_appear: bool = True,
    include_angle: bool = False,
    include_target: bool = False,
    include_targetname: bool = False,
    include_killtarget: bool = False,
) -> EntityClassDef:
    pmap: Dict[str, PropertyDef] = {}
    if include_targetname:
        pmap["targetname"] = _p("targetname", "target_source", "Targetname", "", "Unique ID triggered by other entities")
    if include_target:
        pmap["target"] = _p("target", "target_destination", "Target", "", "Targetname of entity(s) to activate")
    if include_killtarget:
        pmap["killtarget"] = _p("killtarget", "target_destination", "Killtarget", "", "Targetname of entity to remove on activation")
    if include_angle:
        pmap["angle"] = _p("angle", "angle", "Angle", "", "Yaw facing in degrees (0=E, 90=N, 180=W, 270=S, -1=Up, -2=Down)")
    for pr in props:
        pmap[pr.name] = pr

    sf_map: Dict[int, FlagBit] = {}
    for f in spawnflags:
        sf_map[f.bit] = f
    if include_appear:
        for f in APPEAR_FLAGS:
            sf_map.setdefault(f.bit, f)

    return EntityClassDef(
        classname=classname,
        kind=kind,
        category=category,
        description=description,
        bounds=bounds,
        color=color,
        properties=pmap,
        spawnflags=sorted(sf_map.values(), key=lambda x: x.bit),
    )


def _build_common_solid_defs() -> Dict[str, EntityClassDef]:
    ents: List[EntityClassDef] = [
        _make_ent("worldspawn", "solid", "World & Detail", "Primary structural map geometry and global scene settings", include_appear=False),
        _make_ent("func_group", "solid", "World & Detail", "Editor/compiler brush group merged into worldspawn (structural unless CONTENTS_DETAIL is set!)", include_appear=False),
        _make_ent("func_detail", "solid", "World & Detail", "Solid detail geometry excluded from VIS portal splitting (recommended for curves & trim)", include_appear=False),
        _make_ent("func_detail_wall", "solid", "World & Detail", "Solid detail geometry that clips hidden faces behind it without splitting touching world faces", include_appear=False),
        _make_ent("func_detail_fence", "solid", "World & Detail", "Solid detail geometry that neither splits nor clips touching world faces (ideal for grates)", include_appear=False),
        _make_ent("func_detail_illusionary", "solid", "World & Detail", "Non-solid visual detail geometry (ideal for foliage, beams & overlays)", include_appear=False),
        _make_ent(
            "func_wall", "solid", "Doors & Movers", "Inline BSP solid brush entity (can be toggled or trigger-spawned)",
            color=(0.0, 0.5, 0.8),
            include_targetname=True,
            spawnflags=[
                FlagBit(1, "Trigger Spawn"),
                FlagBit(2, "Toggle"),
                FlagBit(4, "Start On"),
                FlagBit(8, "Animated"),
                FlagBit(16, "Animated Fast"),
                FlagBit(32, "Surf Light / Lit Alpha (KP 1.21)"),
            ],
        ),
        _make_ent(
            "func_door", "solid", "Doors & Movers", "Linear sliding door (set angle 0..359 or -1 Up / -2 Down)",
            color=(0.0, 0.5, 0.8),
            include_angle=True, include_target=True, include_targetname=True, include_killtarget=True,
            props=[
                _p("speed", "float", "Speed", "100", "Movement speed in units/sec"),
                _p("wait", "float", "Wait Before Close", "3", "Seconds before closing (-1 = stay open)"),
                _p("lip", "float", "Lip", "8", "Units left protruding when open"),
                _p("dmg", "integer", "Block Damage", "2", "Damage dealt when blocked"),
                _p("health", "integer", "Shootable Health", "", "If >0, door opens when shot"),
                _p("team", "string", "Team", "", "Link multiple doors to open/close together"),
                _p("message", "string", "Message", "", "Message printed when triggered while locked"),
                _p("sounds", "choices", "Sounds", "0", "Door movement audio preset", _DOOR_SOUNDS_CHOICES),
            ],
            spawnflags=[
                FlagBit(1, "Start Open"),
                FlagBit(4, "Crusher"),
                FlagBit(8, "No Monsters"),
                FlagBit(16, "Animated"),
                FlagBit(32, "Toggle"),
                FlagBit(64, "Animated Fast"),
            ],
        ),
        _make_ent(
            "func_door_rotating", "solid", "Doors & Movers", "Hinged rotating door or handwheel valve (requires a child CONTENTS_ORIGIN brush!)",
            color=(0.0, 0.55, 0.85),
            include_target=True, include_targetname=True, include_killtarget=True,
            props=[
                _p("distance", "float", "Rotation Degrees", "90", "Degrees to swing open"),
                _p("speed", "float", "Speed", "100", "Angular rotation speed (deg/sec)"),
                _p("wait", "float", "Wait Before Close", "3", "Seconds before closing (-1 = stay open)"),
                _p("dmg", "integer", "Block Damage", "2", "Damage dealt when blocked"),
                _p("health", "integer", "Shootable Health", "", "If >0, opens when shot"),
                _p("team", "string", "Team", "", "Link double doors to swing together"),
                _p("message", "string", "Message", "", "Locked message"),
                _p("sounds", "choices", "Sounds", "0", "Door audio preset", _DOOR_SOUNDS_CHOICES),
            ],
            spawnflags=[
                FlagBit(1, "Start Open"),
                FlagBit(2, "Reverse Direction"),
                FlagBit(4, "Crusher"),
                FlagBit(8, "No Monsters"),
                FlagBit(16, "Animated"),
                FlagBit(32, "Toggle"),
                FlagBit(64, "X Axis Pitch"),
                FlagBit(128, "Y Axis Roll"),
            ],
        ),
        _make_ent(
            "func_door_secret", "solid", "Doors & Movers", "Two-stage secret door (moves back then sideways)",
            color=(0.0, 0.45, 0.75),
            include_angle=True, include_targetname=True,
            props=[
                _p("dmg", "integer", "Block Damage", "2"),
                _p("wait", "float", "Wait Before Close", "5"),
                _p("message", "string", "Message", ""),
            ],
            spawnflags=[FlagBit(1, "Always Shoot"), FlagBit(2, "First Left"), FlagBit(4, "First Down")],
        ),
        _make_ent(
            "func_button", "solid", "Doors & Movers", "Pressable or shootable brush switch that fires its target",
            color=(0.1, 0.65, 0.9),
            include_angle=True, include_target=True, include_targetname=True, include_killtarget=True,
            props=[
                _p("speed", "float", "Speed", "40", "Press movement speed"),
                _p("wait", "float", "Reset Wait", "1", "Seconds before popping back (-1 = stay pressed)"),
                _p("lip", "float", "Lip", "4", "Units protruding when pressed"),
                _p("health", "integer", "Shootable Health", "", "If >0, activated by gunfire"),
                _p("sounds", "choices", "Sounds", "0", "Button sound", [ChoiceItem("0", "0 - Audible"), ChoiceItem("1", "1 - Silent")]),
                _p("message", "string", "Message", "", "Activation text"),
                _p("pathtarget", "target_destination", "Elevator Path Target", "", "Optional elevator stop target"),
            ],
        ),
        _make_ent(
            "func_plat", "solid", "Doors & Movers", "Vertical elevator platform triggered by stepping on it",
            color=(0.0, 0.5, 0.8),
            include_targetname=True,
            props=[
                _p("speed", "float", "Speed", "100"),
                _p("accel", "float", "Acceleration", "500"),
                _p("lip", "float", "Lip", "8"),
                _p("height", "float", "Travel Height", "", "Explicit vertical travel distance (blank = brush height - lip)"),
            ],
            spawnflags=[FlagBit(1, "Low Trigger")],
        ),
        _make_ent(
            "func_rotating", "solid", "Doors & Movers", "Continuously spinning brush assembly (requires a child CONTENTS_ORIGIN brush!)",
            color=(0.0, 0.6, 0.8),
            include_targetname=True,
            props=[
                _p("speed", "float", "Speed (deg/s)", "100", "Rotation rate in degrees per second"),
                _p("dmg", "integer", "Block Damage", "2", "Damage when blocked or touched"),
                _p("team", "string", "Team", ""),
                _p("noise", "sound", "Loop Sound", "", "Optional ambient loop WAV"),
            ],
            spawnflags=[
                FlagBit(1, "Start On"),
                FlagBit(2, "Reverse"),
                FlagBit(4, "X Axis"),
                FlagBit(8, "Y Axis"),
                FlagBit(16, "Pain on Touch"),
                FlagBit(32, "Block Stops"),
                FlagBit(64, "Animated"),
                FlagBit(128, "Animated Fast"),
            ],
        ),
        _make_ent(
            "func_train", "solid", "Doors & Movers", "Moving platform following a chain of path_corner stops",
            color=(0.0, 0.5, 0.8),
            include_target=True, include_targetname=True,
            props=[
                _p("speed", "float", "Speed", "100"),
                _p("dmg", "integer", "Block Damage", "2"),
                _p("team", "string", "Team", ""),
                _p("noise", "sound", "Move Sound", "", "WAV path played while moving"),
            ],
            spawnflags=[FlagBit(1, "Start On"), FlagBit(2, "Toggle"), FlagBit(4, "Block Stops")],
        ),
        _make_ent(
            "func_conveyor", "solid", "Doors & Movers", "Brush conveyor pushing players along texture flow direction",
            color=(0.0, 0.5, 0.8),
            include_targetname=True,
            props=[_p("speed", "float", "Speed", "100")],
            spawnflags=[FlagBit(1, "Start On"), FlagBit(2, "Toggle")],
        ),
        _make_ent(
            "func_water", "solid", "Doors & Movers", "Movable rising/draining water brush",
            color=(0.1, 0.45, 0.9),
            include_angle=True, include_targetname=True,
            props=[
                _p("speed", "float", "Speed", "25"),
                _p("wait", "float", "Wait", "-1"),
                _p("lip", "float", "Lip", "0"),
                _p("sounds", "choices", "Sounds", "1", "Liquid sound", [ChoiceItem("0", "0 - None"), ChoiceItem("1", "1 - Water"), ChoiceItem("2", "2 - Lava")]),
                _p("team", "string", "Team", ""),
            ],
            spawnflags=[FlagBit(1, "Start Open")],
        ),
        _make_ent(
            "func_explosive", "solid", "Doors & Movers", "Breakable/exploding brush (note: stripped in vanilla Kingpin DM!)",
            color=(0.85, 0.4, 0.1),
            include_target=True, include_targetname=True,
            props=[
                _p("health", "integer", "Health", "100"),
                _p("mass", "integer", "Debris Mass", "75"),
                _p("dmg", "integer", "Explosion Damage", "0"),
            ],
            spawnflags=[FlagBit(1, "Trigger Spawn"), FlagBit(2, "Animated"), FlagBit(4, "Animated Fast")],
        ),
        _make_ent(
            "func_object", "solid", "Doors & Movers", "Solid brush object that falls when its support is removed",
            color=(0.0, 0.5, 0.8),
            include_targetname=True,
            spawnflags=[FlagBit(1, "Trigger Spawn"), FlagBit(2, "Animated"), FlagBit(4, "Animated Fast")],
        ),
        _make_ent(
            "func_areaportal", "solid", "Doors & Movers", "Door-linked visibility/sound portal sealing two structural rooms (link door.target -> targetname)",
            color=(0.8, 0.2, 0.8),
            include_targetname=True,
        ),
        _make_ent("func_killbox", "solid", "Triggers", "Instantly kills anything inside when triggered", color=(0.95, 0.1, 0.1), include_targetname=True),
        _make_ent(
            "trigger_multiple", "solid", "Triggers", "Repeatable touch trigger firing its target",
            color=(0.85, 0.55, 0.15),
            include_angle=True, include_target=True, include_targetname=True, include_killtarget=True,
            props=[
                _p("wait", "float", "Refire Wait", "0.2", "Seconds before trigger can fire again (-1 = once)"),
                _p("delay", "float", "Fire Delay", "0", "Seconds before target fires"),
                _p("message", "string", "Message", "", "Center-print message (keep <=38 chars/line)"),
                _p("sounds", "choices", "Sounds", "0", "Trigger sound", [ChoiceItem("0", "0 - Default"), ChoiceItem("1", "1 - Secret"), ChoiceItem("2", "2 - Beep"), ChoiceItem("3", "3 - Large Switch")]),
            ],
            spawnflags=[FlagBit(1, "Monsters Only"), FlagBit(2, "Not Player"), FlagBit(4, "Triggered (Start Off)")],
        ),
        _make_ent(
            "trigger_once", "solid", "Triggers", "Single-use touch trigger (deletes itself after firing)",
            color=(0.85, 0.65, 0.15),
            include_angle=True, include_target=True, include_targetname=True, include_killtarget=True,
            props=[
                _p("delay", "float", "Fire Delay", "0"),
                _p("message", "string", "Message", ""),
            ],
            spawnflags=[FlagBit(4, "Triggered (Start Off)")],
        ),
        _make_ent(
            "trigger_push", "solid", "Triggers", "Jump pad or directional current pushing entities along angle/angles",
            color=(0.2, 0.85, 0.45),
            include_angle=True, include_targetname=True,
            props=[
                _p("speed", "float", "Push Speed", "1000", "Push impulse strength"),
                _p("angles", "string", "Angles (P Y R)", "", "Optional pitch yaw roll vector for angled jump pads"),
            ],
            spawnflags=[FlagBit(1, "Push Once")],
        ),
        _make_ent(
            "trigger_hurt", "solid", "Triggers", "Damaging volume (toggleable for hazards & traps)",
            color=(0.9, 0.2, 0.2),
            include_targetname=True,
            props=[_p("dmg", "integer", "Damage", "5", "Damage per tick (9999 for instant kill)")],
            spawnflags=[
                FlagBit(1, "Start Off"),
                FlagBit(2, "Toggle"),
                FlagBit(4, "Silent"),
                FlagBit(8, "No Protection"),
                FlagBit(16, "Slow (1/sec)"),
            ],
        ),
        _make_ent(
            "trigger_counter", "solid", "Triggers", "Fires target after being triggered `count` times",
            color=(0.8, 0.5, 0.2),
            include_target=True, include_targetname=True, include_killtarget=True,
            props=[_p("count", "integer", "Required Count", "2")],
            spawnflags=[FlagBit(1, "No Message")],
        ),
        _make_ent(
            "trigger_gravity", "solid", "Triggers", "Overrides player gravity inside volume",
            color=(0.55, 0.35, 0.9),
            include_targetname=True,
            props=[_p("gravity", "float", "Gravity Factor", "1.0", "Multiplier on world gravity (e.g. 0.5 = half gravity)")],
        ),
        _make_ent(
            "trigger_monsterjump", "solid", "Triggers", "Launches touching AI/monsters along angle",
            color=(0.75, 0.45, 0.15),
            include_angle=True,
            props=[_p("speed", "float", "Forward Speed", "200"), _p("height", "float", "Jump Height", "200")],
        ),
        _make_ent(
            "target_character", "solid", "Targets & Logic", "Numeric display digit brush driven by target_string",
            color=(0.4, 0.4, 0.9),
            include_targetname=True,
            props=[_p("count", "integer", "Digit Position", "1"), _p("team", "string", "Team", "")],
        ),
    ]
    return {e.classname: e for e in ents}


def _build_kingpin_defs() -> Dict[str, EntityClassDef]:
    defs = _build_common_solid_defs()

    # Kingpin-specific Solid entities
    kp_solids: List[EntityClassDef] = [
        _make_ent("func_lift", "solid", "Doors & Movers", "Kingpin call-button lift platform", color=(0.0, 0.55, 0.8), include_targetname=True, props=[_p("speed", "float", "Speed", "100"), _p("height", "float", "Height", "")]),
        _make_ent("func_train_rotating", "solid", "Doors & Movers", "Kingpin rotating train (needs ORIGIN brush + path_corners)", color=(0.0, 0.55, 0.8), include_target=True, include_targetname=True, props=[_p("speed", "float", "Speed", "100"), _p("dmg", "integer", "Damage", "2")], spawnflags=[FlagBit(1, "Start On"), FlagBit(2, "Toggle"), FlagBit(4, "Block Stops")]),
        _make_ent("func_object_repair", "solid", "Doors & Movers", "Kingpin spark/repairable brush prop", color=(0.4, 0.7, 0.9), include_targetname=True, props=[_p("delay", "float", "Spark Delay", "1")]),
        _make_ent("trigger_hurt_electric", "solid", "Triggers", "Kingpin electric shock damage volume", color=(0.3, 0.7, 1.0), include_targetname=True, props=[_p("dmg", "integer", "Damage", "10")], spawnflags=[FlagBit(1, "Start Off"), FlagBit(2, "Toggle"), FlagBit(4, "Silent"), FlagBit(8, "No Protection"), FlagBit(16, "Slow")]),
        _make_ent("trigger_hurt_fire", "solid", "Triggers", "Kingpin fire/burn damage volume", color=(1.0, 0.4, 0.1), include_targetname=True, props=[_p("dmg", "integer", "Damage", "10")], spawnflags=[FlagBit(1, "Start Off"), FlagBit(2, "Toggle"), FlagBit(4, "Silent"), FlagBit(8, "No Protection"), FlagBit(16, "Slow")]),
        _make_ent("trigger_unlock", "solid", "Triggers", "Unlocks a door or trigger when fired", color=(0.8, 0.75, 0.2), include_target=True, include_targetname=True),
        _make_ent("trigger_bomb", "solid", "Spawns & Modes", "Crash Squad bomb plant zone (Site A / Site B)", color=(0.95, 0.25, 0.15), include_target=True, include_targetname=True, props=[_p("message", "string", "Site Label", "Site A", "Bomb site label (e.g. Site A / Site B)"), _p("style", "integer", "Site Index", "1")]),
        _make_ent("trigger_vip", "solid", "Spawns & Modes", "Crash Squad VIP extraction / escape zone", color=(0.95, 0.85, 0.2), include_target=True, include_targetname=True, props=[_p("message", "string", "Escape Zone Label", "VIP Escape")]),
        _make_ent("trigger_motorcycle", "solid", "Triggers", "Kingpin motorcycle getaway trigger", color=(0.7, 0.5, 0.3), include_target=True, include_targetname=True),
        _make_ent("ai_territory", "solid", "AI & Cast", "Marks hostile gang territory (triggers hostility when player enters)", color=(0.9, 0.45, 0.1), include_angle=True, props=[_p("cast_group", "choices", "Cast Group", "2", "Gang ownership", _CAST_GROUP_CHOICES), _p("moral", "choices", "Moral", "7", "Aggression level (7=Psychotic)", _MORAL_CHOICES), _p("radius", "integer", "Alert Radius", "512")]),
        _make_ent("ai_boundary", "solid", "AI & Cast", "Boundary where pursuing NPCs break off and return to guard", color=(0.6, 0.45, 0.9), props=[_p("cast_group", "choices", "Cast Group", "0", "", _CAST_GROUP_CHOICES), _p("moral", "choices", "Moral", "0", "", _MORAL_CHOICES)]),
        _make_ent("ai_event_hostile", "solid", "AI & Cast", "Touching turns matching cast_group NPCs in LOS hostile", color=(0.95, 0.2, 0.2), props=[_p("cast_group", "choices", "Cast Group", "2", "", _CAST_GROUP_CHOICES)]),
        _make_ent("ai_event_follow", "solid", "AI & Cast", "Touching makes matching cast_group NPCs follow player", color=(0.2, 0.85, 0.4), props=[_p("cast_group", "choices", "Cast Group", "1", "", _CAST_GROUP_CHOICES)]),
        _make_ent("ai_locked_door", "solid", "AI & Cast", "Reroutes AI to pathtarget if targeted door is locked", color=(0.7, 0.6, 0.2), include_target=True, props=[_p("pathtarget", "target_destination", "Path Corner Cast", "")]),
        _make_ent("ai_trigger_character", "solid", "AI & Cast", "Starts targeted character along path_corner_cast on touch", color=(0.7, 0.55, 0.25), include_target=True, props=[_p("cast_group", "choices", "Cast Group", "2", "", _CAST_GROUP_CHOICES)]),
        _make_ent("elements_raincloud", "solid", "Props & World FX", "Kingpin SP rain cloud volume (stripped in vanilla DM)", color=(0.35, 0.55, 0.95), props=[_p("fxdensity", "integer", "Density", "3"), _p("speed", "float", "Fall Speed", "300")]),
        _make_ent("elements_snowcloud", "solid", "Props & World FX", "Kingpin SP snow cloud volume (stripped in vanilla DM)", color=(0.8, 0.9, 1.0), props=[_p("fxdensity", "integer", "Density", "3"), _p("speed", "float", "Fall Speed", "80")]),
    ]
    for e in kp_solids:
        defs[e.classname] = e

    # Bounds constants (Kingpin standing hull = 32x32x72: (-16,-16,-24)..(16,16,48))
    B_PLAYER = ((-16.0, -16.0, -24.0), (16.0, 16.0, 48.0))
    B_ITEM = ((-16.0, -16.0, -16.0), (16.0, 16.0, 16.0))
    B_SMALL = ((-8.0, -8.0, -8.0), (8.0, 8.0, 8.0))
    B_TINY = ((-4.0, -4.0, -4.0), (4.0, 4.0, 4.0))

    kp_points: List[EntityClassDef] = [
        # Spawns & Modes
        _make_ent("info_player_start", "point", "Spawns & Modes", "Singleplayer & solo test start point", bounds=B_PLAYER, color=(0.1, 0.95, 0.2), include_angle=True, include_targetname=True),
        _make_ent("info_player_deathmatch", "point", "Spawns & Modes", "Deathmatch / Bagman player spawn", bounds=B_PLAYER, color=(0.2, 0.9, 0.3), include_angle=True, props=[_p("style", "choices", "Team Style", "0", "0=Any, 1=Dragons (Red), 2=Nikki's Boyz (Yellow)", [ChoiceItem("0", "0 - Any / FFA"), ChoiceItem("1", "1 - Dragons (Team 1)"), ChoiceItem("2", "2 - Nikki's Boyz (Team 2)")])]),
        _make_ent("info_player_coop", "point", "Spawns & Modes", "Co-op player spawn", bounds=B_PLAYER, color=(0.2, 0.85, 0.5), include_angle=True),
        _make_ent("info_player_intermission", "point", "Spawns & Modes", "Post-match scoreboard camera origin", bounds=B_SMALL, color=(0.3, 0.95, 0.95), include_angle=True, props=[_p("angles", "string", "Camera Angles (P Y R)", "0 0 0")]),
        _make_ent("info_gang_start", "point", "Spawns & Modes", "Crash Squad Gang (attacker) spawn point", bounds=B_PLAYER, color=(0.95, 0.25, 0.2), include_angle=True),
        _make_ent("info_crash_start", "point", "Spawns & Modes", "Crash Squad Police (defender) spawn point", bounds=B_PLAYER, color=(0.2, 0.5, 1.0), include_angle=True),
        _make_ent("info_vip_start", "point", "Spawns & Modes", "Crash Squad VIP spawn point", bounds=B_PLAYER, color=(1.0, 0.85, 0.2), include_angle=True),
        _make_ent("dm_safebag", "point", "Spawns & Modes", "Bagman team safe (place exact origin at floor_z + 15!)", bounds=B_ITEM, color=(1.0, 0.75, 0.1), include_angle=True, props=[_p("style", "choices", "Team Safe", "1", "1=Dragons (Red), 2=Nikki's Boyz (Yellow)", [ChoiceItem("1", "1 - Dragons (Red)"), ChoiceItem("2", "2 - Nikki's Boyz (Yellow)")])]),
        _make_ent("dm_cashspawn", "point", "Spawns & Modes", "Bagman cash drop spawner (MUST set type to cashroll or cashbag!)", bounds=B_ITEM, color=(0.2, 0.95, 0.35), include_angle=True, props=[_p("type", "choices", "Cash Type (REQUIRED)", "cashroll", "Required by Kingpin Bagman SDK (omitting crashes!)", [ChoiceItem("cashroll", "cashroll ($10)"), ChoiceItem("cashbag", "cashbag ($25)")]), _p("angle", "angle", "Launch Angle", "0")]),
        _make_ent("dm_props_banner", "point", "Spawns & Modes", "Bagman team banner prop", bounds=B_ITEM, color=(0.9, 0.3, 0.3), include_angle=True, props=[_p("style", "choices", "Team Banner", "1", "", [ChoiceItem("1", "1 - Dragons"), ChoiceItem("2", "2 - Nikki's Boyz")]), _p("scale", "float", "Scale", "1")]),
        _make_ent("ctf_flag", "point", "Spawns & Modes", "Capture The Flag base flag", bounds=B_ITEM, color=(0.9, 0.2, 0.9), include_angle=True, props=[_p("style", "choices", "Team", "1", "", [ChoiceItem("1", "1 - Team 1"), ChoiceItem("2", "2 - Team 2")])]),
        _make_ent("power_control_point", "point", "Spawns & Modes", "Control point objective marker", bounds=B_ITEM, color=(0.9, 0.8, 0.2), include_angle=True),

        # Lighting & FX
        _make_ent("light", "point", "Lighting & FX", "Point, Spot, or ericw-tools Sun/Dome light emitter", bounds=B_SMALL, color=(1.0, 0.95, 0.5), props=ERICW_LIGHT_PROPS, spawnflags=[FlagBit(1, "Start Off")]),
        _make_ent("lightflare", "point", "Lighting & FX", "Corona glow sprite (set spawnflag 2 so it renders!)", bounds=B_TINY, color=(1.0, 0.9, 0.3), include_targetname=True, props=[_p("light", "float", "Flare Size", "100"), _p("style", "choices", "Style", "0", "", _LIGHT_STYLE_CHOICES)], spawnflags=[FlagBit(1, "Start Off"), FlagBit(2, "Always Visible Flare", True)]),
        _make_ent("junior", "point", "Lighting & FX", "Dynamic model-only directional light (illuminates players/weapons without affecting world lightmap)", bounds=B_SMALL, color=(0.95, 0.8, 0.4), props=[_p("light", "float", "Radius", "200"), _p("_color", "color", "Color (RGB)", "1.0 1.0 1.0")]),
        _make_ent("rotating_light", "point", "Lighting & FX", "Spinning alarm beacon light", bounds=B_SMALL, color=(1.0, 0.2, 0.1), include_targetname=True, spawnflags=[FlagBit(1, "Start Off"), FlagBit(2, "Alarm Sound")]),
        _make_ent("props_steam_machine", "point", "Lighting & FX", "DM-safe steam jet (angles is a unit direction vector: '0 0 1' = UP!)", bounds=B_SMALL, color=(0.8, 0.9, 1.0), include_targetname=True, props=[_p("angles", "string", "Direction Vector (X Y Z)", "0 0 1", "Unit direction vector ('0 0 1' = straight UP, NOT Euler!)"), _p("thudsurf", "integer", "Width / Spread (1..10)", "5", "Must stay within 1..10"), _p("thudsnd", "integer", "Length / Speed (1..10)", "5", "Must stay within 1..10"), _p("wait", "float", "Interval", "1")]),
        _make_ent("target_splash", "point", "Lighting & FX", "Particle burst / smoke emitter (for sounds 8 smoke, set deadticks >= 2)", bounds=B_SMALL, color=(0.5, 0.85, 0.95), include_targetname=True, props=[_p("sounds", "choices", "Effect Type", "1", "", _STEAM_SOUNDS_CHOICES), _p("count", "integer", "Particle Count", "16"), _p("fxdensity", "integer", "Smoke Density", "4"), _p("deadticks", "integer", "Smoke Lifetime (>=2)", "6"), _p("alphalevel", "integer", "Alpha Level", "12"), _p("angles", "string", "Direction", "0 0 1")]),
        _make_ent("light_sconce", "point", "Lighting & FX", "DM-safe wall sconce model fixture", bounds=B_SMALL, color=(1.0, 0.85, 0.4), include_angle=True, props=[_p("health", "integer", "Health", "10"), _p("light", "float", "Light", "150")]),
        _make_ent("light_deco_sconce", "point", "Lighting & FX", "DM-safe Art Deco wall sconce model", bounds=B_SMALL, color=(1.0, 0.85, 0.4), include_angle=True, props=[_p("health", "integer", "Health", "10")]),
        _make_ent("light_bulb", "point", "Lighting & FX", "DM-safe hanging bare bulb fixture", bounds=B_SMALL, color=(1.0, 0.95, 0.6), include_angle=True, props=[_p("health", "integer", "Health", "10")]),
        _make_ent("light_pendant", "point", "Lighting & FX", "DM-safe hanging industrial pendant lamp", bounds=B_SMALL, color=(1.0, 0.9, 0.5), include_angle=True, props=[_p("health", "integer", "Health", "10")]),
        _make_ent("light_chandelier", "point", "Lighting & FX", "DM-safe hanging chandelier fixture", bounds=B_ITEM, color=(1.0, 0.88, 0.45), include_angle=True, props=[_p("health", "integer", "Health", "20")]),
        _make_ent("light_fire_esm", "point", "Lighting & FX", "DM-safe extra-small animated flame", bounds=B_SMALL, color=(1.0, 0.5, 0.1)),
        _make_ent("light_fire_sm", "point", "Lighting & FX", "DM-safe small animated flame", bounds=B_SMALL, color=(1.0, 0.45, 0.1)),
        _make_ent("light_fire_med", "point", "Lighting & FX", "DM-safe medium animated flame", bounds=B_SMALL, color=(1.0, 0.4, 0.1)),
        _make_ent("light_fire_lg", "point", "Lighting & FX", "DM-safe large animated flame", bounds=B_ITEM, color=(1.0, 0.3, 0.05)),
        _make_ent("smoke_esm", "point", "Lighting & FX", "DM-safe extra-small rising smoke sprite", bounds=B_SMALL, color=(0.65, 0.65, 0.7)),
        _make_ent("smoke_sm", "point", "Lighting & FX", "DM-safe small rising smoke sprite", bounds=B_SMALL, color=(0.65, 0.65, 0.7)),
        _make_ent("smoke_med", "point", "Lighting & FX", "DM-safe medium rising smoke sprite", bounds=B_SMALL, color=(0.65, 0.65, 0.7)),
        _make_ent("smoke_lg", "point", "Lighting & FX", "DM-safe large rising smoke sprite", bounds=B_ITEM, color=(0.65, 0.65, 0.7)),

        # Targets & Logic
        _make_ent("info_null", "point", "Targets & Logic", "Compile-time spotlight aim target (removed at runtime)", bounds=B_TINY, color=(0.1, 0.75, 0.2), include_targetname=True),
        _make_ent("info_notnull", "point", "Targets & Logic", "Runtime target marker (preserved for lasers, cameras & teleporters)", bounds=B_TINY, color=(0.1, 0.85, 0.4), include_targetname=True),
        _make_ent("path_corner", "point", "Targets & Logic", "Waypoint for func_train / func_train_rotating", bounds=B_SMALL, color=(0.55, 0.2, 0.9), include_target=True, include_targetname=True, props=[_p("wait", "float", "Pause Wait", "0", "Seconds to pause (-1 = stop)"), _p("pathtarget", "target_destination", "Fire On Arrival", "")], spawnflags=[FlagBit(1, "Teleport")]),
        _make_ent("path_corner_cast", "point", "Targets & Logic", "Patrol waypoint for Kingpin cast_* NPCs", bounds=B_SMALL, color=(0.75, 0.35, 0.95), include_target=True, include_targetname=True, props=[_p("wait", "float", "Pause Wait", "0"), _p("pathtarget", "target_destination", "Event Target", "")]),
        _make_ent("func_timer", "point", "Targets & Logic", "Periodic timer firing its target every `wait` seconds", bounds=B_SMALL, color=(0.4, 0.2, 0.85), include_target=True, include_targetname=True, props=[_p("wait", "float", "Base Wait", "1"), _p("random", "float", "Random +/-", "0"), _p("delay", "float", "Fire Delay", "0"), _p("pausetime", "float", "Initial Pause", "0")], spawnflags=[FlagBit(1, "Start On")]),
        _make_ent("trigger_relay", "point", "Targets & Logic", "Logic relay passing trigger events with optional delay", bounds=B_SMALL, color=(0.8, 0.6, 0.2), include_target=True, include_targetname=True, include_killtarget=True, props=[_p("delay", "float", "Delay (s)", "0"), _p("message", "string", "Message", "")]),
        _make_ent("trigger_always", "point", "Targets & Logic", "Fires its target once immediately at level start", bounds=B_SMALL, color=(0.9, 0.7, 0.2), include_target=True, include_killtarget=True, props=[_p("delay", "float", "Delay (s)", "0.2")]),
        _make_ent("trigger_key", "point", "Targets & Logic", "Requires player to hold `item` key before firing target", bounds=B_SMALL, color=(0.9, 0.8, 0.2), include_target=True, include_targetname=True, props=[_p("item", "string", "Required Key Class", "key_key1")]),
        _make_ent("trigger_elevator", "point", "Targets & Logic", "Links call button to func_train elevator", bounds=B_SMALL, color=(0.7, 0.7, 0.3), include_target=True, include_targetname=True),
        _make_ent("target_speaker", "point", "Targets & Logic", "Plays a WAV sound (looped or triggered)", bounds=B_SMALL, color=(0.2, 0.85, 0.85), include_targetname=True, props=[_p("noise", "sound", "WAV Path", "world/amb_wind.wav", "Path relative to main/sound/"), _p("volume", "float", "Volume (0..1)", "1.0"), _p("attenuation", "choices", "Attenuation", "1", "Sound falloff (note: looped spawnflags override attenuation in KP!)", _ATTENUATION_CHOICES)], spawnflags=[FlagBit(1, "Looped On"), FlagBit(2, "Looped Off"), FlagBit(4, "Reliable")]),
        _make_ent("target_explosion", "point", "Targets & Logic", "Spawns an explosion fireball & splash damage when triggered", bounds=B_SMALL, color=(1.0, 0.35, 0.1), include_targetname=True, props=[_p("delay", "float", "Delay (s)", "0"), _p("dmg", "integer", "Damage", "120"), _p("fxdensity", "integer", "FX Density", "30")]),
        _make_ent("target_earthquake", "point", "Targets & Logic", "Shakes screen and plays rumble for `count` seconds", bounds=B_SMALL, color=(0.8, 0.45, 0.2), include_targetname=True, props=[_p("speed", "float", "Severity", "200"), _p("count", "float", "Duration (s)", "5")]),
        _make_ent("target_changelevel", "point", "Targets & Logic", "Transitions to the next SP level", bounds=B_SMALL, color=(0.2, 0.9, 0.8), include_targetname=True, props=[_p("map", "string", "Next Map Name", "")]),
        _make_ent("target_lightramp", "point", "Targets & Logic", "Smoothly fades a switchable light between two brightness letters (a..z)", bounds=B_SMALL, color=(0.95, 0.9, 0.3), include_target=True, include_targetname=True, props=[_p("speed", "float", "Duration (s)", "2"), _p("message", "string", "Start/End Letters", "az", "Two letters a (dark) to z (bright), e.g. 'az'")], spawnflags=[FlagBit(1, "Toggle")]),
        _make_ent("target_laser", "point", "Targets & Logic", "Damaging laser beam aimed at target", bounds=B_SMALL, color=(1.0, 0.15, 0.15), include_angle=True, include_target=True, include_targetname=True, props=[_p("dmg", "integer", "Damage", "1")], spawnflags=[FlagBit(1, "Start On"), FlagBit(2, "Red"), FlagBit(4, "Green"), FlagBit(8, "Blue"), FlagBit(16, "Yellow"), FlagBit(32, "Orange"), FlagBit(64, "Fat")]),
        _make_ent("target_spawner", "point", "Targets & Logic", "Spawns an entity of class `target` at this origin when fired", bounds=B_SMALL, color=(0.6, 0.85, 0.3), include_angle=True, include_target=True, include_targetname=True, props=[_p("speed", "float", "Launch Speed", "0")]),
        _make_ent("target_string", "point", "Targets & Logic", "Drives target_character counter brushes", bounds=B_SMALL, color=(0.45, 0.45, 0.95), include_targetname=True, props=[_p("message", "string", "Display Text", ""), _p("team", "string", "Team", "")]),
        _make_ent("target_secret", "point", "Targets & Logic", "Counts a discovered secret", bounds=B_SMALL, color=(0.9, 0.9, 0.2), include_targetname=True, props=[_p("message", "string", "Message", "Secret found!")]),
        _make_ent("target_goal", "point", "Targets & Logic", "Counts a completed mission objective", bounds=B_SMALL, color=(0.2, 0.95, 0.6), include_targetname=True),
        _make_ent("misc_teleporter", "point", "Targets & Logic", "Teleporter pad sending players to target misc_teleporter_dest", bounds=B_ITEM, color=(0.4, 0.2, 0.95), include_target=True, include_targetname=True),
        _make_ent("misc_teleporter_dest", "point", "Targets & Logic", "Destination origin & facing angle for misc_teleporter", bounds=B_PLAYER, color=(0.55, 0.3, 1.0), include_angle=True, include_targetname=True),
        _make_ent("pawn_o_matic", "point", "AI & Cast", "Kingpin Pawn-O-Matic 3D shop interface anchor (pair with pawn_ map prefix)", bounds=B_ITEM, color=(0.95, 0.75, 0.15), include_angle=True),
        _make_ent("ai_guard", "point", "AI & Cast", "Guard post referenced by a cast's guard_target", bounds=B_PLAYER, color=(0.5, 0.5, 1.0), include_targetname=True, props=[_p("guard_radius", "integer", "Guard Radius", "512")]),
        _make_ent("ai_combat_spot", "point", "AI & Cast", "Tactical cover/vantage point for SP combat AI", bounds=B_PLAYER, color=(0.5, 0.5, 1.0)),
        _make_ent("ai_safespot", "point", "AI & Cast", "Retreat/cover spot for SP AI", bounds=B_PLAYER, color=(0.45, 0.6, 1.0)),
        _make_ent("props_crate_bust_32", "point", "Props & World FX", "Breakable 32u wooden crate (can hold SP item)", bounds=((-16.0, -16.0, -16.0), (16.0, 16.0, 16.0)), color=(0.75, 0.55, 0.3), include_angle=True, props=[_p("item", "string", "Dropped Item", ""), _p("health", "integer", "Health", "30")]),
        _make_ent("props_crate_bust_48", "point", "Props & World FX", "Breakable 48u wooden crate", bounds=((-24.0, -24.0, -24.0), (24.0, 24.0, 24.0)), color=(0.75, 0.55, 0.3), include_angle=True, props=[_p("item", "string", "Dropped Item", ""), _p("health", "integer", "Health", "40")]),
        _make_ent("props_crate_bust_64", "point", "Props & World FX", "Breakable 64u wooden crate", bounds=((-32.0, -32.0, -32.0), (32.0, 32.0, 32.0)), color=(0.75, 0.55, 0.3), include_angle=True, props=[_p("item", "string", "Dropped Item", ""), _p("health", "integer", "Health", "60")]),
        _make_ent("props_ammocrate_bust", "point", "Props & World FX", "Breakable ammo crate", bounds=B_ITEM, color=(0.65, 0.55, 0.3), include_angle=True, props=[_p("item", "string", "Dropped Item", "")]),
    ]

    # Kingpin Weapons, Mods, Ammo, Armor, Cash, Health & Keys
    kp_weapons = [
        ("weapon_blackjack", "Blackjack melee (also used with custom 'model' key for DM-safe static props)"),
        ("weapon_crowbar", "Crowbar melee weapon"),
        ("weapon_pistol", "Pistol"),
        ("weapon_spistol", "Silenced Pistol"),
        ("weapon_shotgun", "Pump Shotgun"),
        ("weapon_tommygun", "Thompson Submachine Gun"),
        ("weapon_heavymachinegun", "Heavy Machine Gun (.308)"),
        ("weapon_grenadelauncher", "Grenade Launcher"),
        ("weapon_bazooka", "Bazooka Rocket Launcher"),
        ("weapon_flamethrower", "Flamethrower"),
        ("pistol_mod_damage", "Pistol Magnum Damage Mod"),
        ("pistol_mod_reload", "Pistol Fast Reload Mod"),
        ("pistol_mod_rof", "Pistol Rate-of-Fire Mod"),
        ("hmg_mod_cooling", "HMG Barrel Cooling Mod"),
    ]
    for wcls, wdesc in kp_weapons:
        wprops = [_p("team", "string", "Random Respawn Team", "")]
        if wcls == "weapon_blackjack":
            wprops.append(_p("model", "model", "Custom Static Model", "", "Optional DM-safe static prop .md2/.mdx path"))
        kp_points.append(_make_ent(wcls, "point", "Weapons & Items", wdesc, bounds=B_ITEM, color=(0.25, 0.55, 1.0), include_angle=True, include_target=True, include_targetname=True, props=wprops))

    kp_ammo = [
        ("ammo_bullets", "Pistol / Tommygun bullets clip (20)"),
        ("ammo_cylinder", "Tommygun drum magazine (50)"),
        ("ammo_shells", "Shotgun shells box (10)"),
        ("ammo_308", "HMG .308 ammo clip (30)"),
        ("ammo_grenades", "Grenade launcher rounds (3)"),
        ("ammo_rockets", "Bazooka rockets (5)"),
        ("ammo_flametank", "Flamethrower fuel tank (50)"),
    ]
    for acls, adesc in kp_ammo:
        kp_points.append(_make_ent(acls, "point", "Weapons & Items", adesc, bounds=B_ITEM, color=(0.3, 0.35, 1.0), include_angle=True, include_target=True))

    kp_items = [
        ("item_health_sm", "Small Medkit (+10 HP)", False),
        ("item_health_lg", "Large Medkit (+25 HP)", False),
        ("item_adrenaline", "Adrenaline (+1 max health)", False),
        ("item_armor_helmet", "Light Helmet Armor", False),
        ("item_armor_jacket", "Light Jacket Armor", False),
        ("item_armor_legs", "Light Leg Armor", False),
        ("item_armor_helmet_heavy", "Heavy Helmet Armor", False),
        ("item_armor_jacket_heavy", "Heavy Jacket Armor", False),
        ("item_armor_legs_heavy", "Heavy Leg Armor", False),
        ("item_pack", "Ammo Backpack", False),
        ("item_flashlight", "Flashlight", False),
        ("item_cashroll", "Cash Roll (set currentcash!)", True),
        ("item_cashbagsmall", "Small Cash Bag (set currentcash!)", True),
        ("item_cashbaglarge", "Large Cash Bag (set currentcash!)", True),
        ("key_fuse", "SP Quest Item: Fuse", False),
        ("key_key1", "SP Key #1", False),
        ("key_key2", "SP Key #2", False),
        ("key_key3", "SP Key #3", False),
        ("key_key4", "SP Key #4", False),
    ]
    for icls, idesc, is_cash in kp_items:
        iprops = [_p("team", "string", "Team", "")]
        if is_cash:
            iprops.append(_p("currentcash", "integer", "Cash Value ($)", "25", "Explicit dollar value (omitting prints 'Counterfeit money! 0 dollars')"))
        kp_points.append(_make_ent(icls, "point", "Weapons & Items", idesc, bounds=B_ITEM, color=(0.2, 0.85, 0.55) if is_cash else (0.35, 0.7, 1.0), include_angle=True, include_target=True, props=iprops))

    # Kingpin Singleplayer Cast NPCs
    cast_common_props = [
        _p("name", "string", "Character Name", "", "Required for friendly cast_group 1 NPCs"),
        _p("cast_group", "choices", "Gang Group", "0", "0=Neutral, 1=Friendly, 2=Enemy", _CAST_GROUP_CHOICES),
        _p("localteam", "string", "Squad / Localteam", "", "Squad name sharing aggro"),
        _p("health", "integer", "Health", "100"),
        _p("currentcash", "integer", "Carried Cash", "0", "Cash dropped on death (negative = hire cost)"),
        _p("art_skins", "string", "Head/Body/Legs Skins", "", "3-part skin IDs"),
        _p("moral", "choices", "Moral", "3", "", _MORAL_CHOICES),
        _p("acc", "integer", "Accuracy", "2"),
        _p("cal", "integer", "Weapon Caliber", "3"),
        _p("item", "string", "Drop Item", ""),
        _p("guard_target", "target_destination", "Guard Target", ""),
        _p("combattarget", "target_destination", "Patrol Path", ""),
        _p("deathtarget", "target_destination", "Death Target", ""),
        _p("leader_target", "target_destination", "Leader Target", ""),
        _p("aiflags", "flags", "AI Flags", "", "Kingpin AI behavior bitmask", flags=_CAST_AIFLAGS),
    ]
    cast_sf = [FlagBit(2, "Trigger Spawn"), FlagBit(32, "Immediate Follow Path"), FlagBit(64, "Melee"), FlagBit(128, "No Shadow")]
    for ccls, cdesc in [
        ("cast_thug", "One-handed male thug NPC"),
        ("cast_thug_sit", "Seated male thug NPC"),
        ("cast_punk", "Two-handed male punk/shotgunner NPC"),
        ("cast_bitch", "One-handed female fighter NPC"),
        ("cast_shorty", "Short/compact male NPC"),
        ("cast_runt", "Small shopkeeper / informant NPC (Pawn-O-Matic clerk)"),
        ("cast_whore", "Female civilian NPC"),
        ("cast_bum_sit", "Seated neutral bum NPC"),
        ("cast_dog", "Guard dog NPC"),
    ]:
        kp_points.append(_make_ent(ccls, "point", "AI & Cast", cdesc, bounds=B_PLAYER, color=(1.0, 0.5, 0.1), include_angle=True, include_target=True, include_targetname=True, include_killtarget=True, props=cast_common_props, spawnflags=cast_sf))

    for e in kp_points:
        defs[e.classname] = e
    return defs


def _build_quake2_defs() -> Dict[str, EntityClassDef]:
    defs = _build_common_solid_defs()
    B_PLAYER_Q2 = ((-16.0, -16.0, -24.0), (16.0, 16.0, 32.0))
    B_ITEM = ((-16.0, -16.0, -16.0), (16.0, 16.0, 16.0))
    B_SMALL = ((-8.0, -8.0, -8.0), (8.0, 8.0, 8.0))
    B_TINY = ((-4.0, -4.0, -4.0), (4.0, 4.0, 4.0))

    q2_extra: List[EntityClassDef] = [
        _make_ent("turret_base", "solid", "Quake 2 Monsters", "Turret mounting base", color=(0.5, 0.5, 0.7), include_targetname=True, props=[_p("team", "string", "Team", "")]),
        _make_ent("turret_breach", "solid", "Quake 2 Monsters", "Rotating turret cannon barrel (needs ORIGIN brush)", color=(0.6, 0.4, 0.4), include_angle=True, include_target=True, include_targetname=True, props=[_p("speed", "float", "Speed", "50"), _p("dmg", "integer", "Damage", "10"), _p("minpitch", "float", "Min Pitch", "-30"), _p("maxpitch", "float", "Max Pitch", "30"), _p("team", "string", "Team", "")]),
        _make_ent("info_player_start", "point", "Spawns & Modes", "Quake 2 SP player start (32x32x56 hull)", bounds=B_PLAYER_Q2, color=(0.1, 0.95, 0.2), include_angle=True, include_targetname=True),
        _make_ent("info_player_deathmatch", "point", "Spawns & Modes", "Quake 2 DM spawn", bounds=B_PLAYER_Q2, color=(0.2, 0.9, 0.3), include_angle=True),
        _make_ent("info_player_coop", "point", "Spawns & Modes", "Quake 2 Co-op spawn", bounds=B_PLAYER_Q2, color=(0.2, 0.85, 0.5), include_angle=True),
        _make_ent("info_player_intermission", "point", "Spawns & Modes", "Quake 2 intermission camera", bounds=B_SMALL, color=(0.3, 0.95, 0.95), include_angle=True, props=[_p("angles", "string", "Camera Angles (P Y R)", "0 0 0")]),
        _make_ent("light", "point", "Lighting & FX", "Point, Spot, or ericw-tools Sun/Dome light", bounds=B_SMALL, color=(1.0, 0.95, 0.5), props=ERICW_LIGHT_PROPS, spawnflags=[FlagBit(1, "Start Off")]),
        _make_ent("info_null", "point", "Targets & Logic", "Spotlight target", bounds=B_TINY, color=(0.1, 0.75, 0.2), include_targetname=True),
        _make_ent("info_notnull", "point", "Targets & Logic", "Runtime target marker", bounds=B_TINY, color=(0.1, 0.85, 0.4), include_targetname=True),
        _make_ent("path_corner", "point", "Targets & Logic", "Train/monster path node", bounds=B_SMALL, color=(0.55, 0.2, 0.9), include_target=True, include_targetname=True, props=[_p("wait", "float", "Wait", "0"), _p("pathtarget", "target_destination", "Path Target", "")], spawnflags=[FlagBit(1, "Teleport")]),
        _make_ent("func_timer", "point", "Targets & Logic", "Periodic timer", bounds=B_SMALL, color=(0.4, 0.2, 0.85), include_target=True, include_targetname=True, props=[_p("wait", "float", "Wait", "1"), _p("random", "float", "Random", "0"), _p("delay", "float", "Delay", "0"), _p("pausetime", "float", "Pause", "0")], spawnflags=[FlagBit(1, "Start On")]),
        _make_ent("trigger_relay", "point", "Targets & Logic", "Logic relay", bounds=B_SMALL, color=(0.8, 0.6, 0.2), include_target=True, include_targetname=True, include_killtarget=True, props=[_p("delay", "float", "Delay", "0"), _p("message", "string", "Message", "")]),
        _make_ent("trigger_always", "point", "Targets & Logic", "Fires once at map load", bounds=B_SMALL, color=(0.9, 0.7, 0.2), include_target=True, include_killtarget=True),
        _make_ent("target_speaker", "point", "Targets & Logic", "Sound emitter", bounds=B_SMALL, color=(0.2, 0.85, 0.85), include_targetname=True, props=[_p("noise", "sound", "WAV Path", ""), _p("volume", "float", "Volume", "1.0"), _p("attenuation", "choices", "Attenuation", "1", "", _ATTENUATION_CHOICES)], spawnflags=[FlagBit(1, "Looped On"), FlagBit(2, "Looped Off"), FlagBit(4, "Reliable")]),
        _make_ent("target_explosion", "point", "Targets & Logic", "Triggered explosion", bounds=B_SMALL, color=(1.0, 0.35, 0.1), include_targetname=True, props=[_p("delay", "float", "Delay", "0"), _p("dmg", "integer", "Damage", "120")]),
        _make_ent("target_earthquake", "point", "Targets & Logic", "Triggered quake", bounds=B_SMALL, color=(0.8, 0.45, 0.2), include_targetname=True, props=[_p("speed", "float", "Severity", "200"), _p("count", "float", "Duration", "5")]),
        _make_ent("target_changelevel", "point", "Targets & Logic", "Level exit", bounds=B_SMALL, color=(0.2, 0.9, 0.8), include_targetname=True, props=[_p("map", "string", "Next Map", "")]),
        _make_ent("target_laser", "point", "Targets & Logic", "Laser beam", bounds=B_SMALL, color=(1.0, 0.15, 0.15), include_angle=True, include_target=True, include_targetname=True, props=[_p("dmg", "integer", "Damage", "1")], spawnflags=[FlagBit(1, "Start On"), FlagBit(2, "Red"), FlagBit(4, "Green"), FlagBit(8, "Blue"), FlagBit(16, "Yellow"), FlagBit(32, "Orange"), FlagBit(64, "Fat")]),
        _make_ent("target_splash", "point", "Targets & Logic", "Particle splash", bounds=B_SMALL, color=(0.5, 0.85, 0.95), include_targetname=True, props=[_p("sounds", "choices", "Type", "1", "", _STEAM_SOUNDS_CHOICES), _p("count", "integer", "Count", "16")]),
        _make_ent("misc_teleporter", "point", "Targets & Logic", "Teleporter pad", bounds=B_ITEM, color=(0.4, 0.2, 0.95), include_target=True, include_targetname=True),
        _make_ent("misc_teleporter_dest", "point", "Targets & Logic", "Teleporter destination", bounds=B_PLAYER_Q2, color=(0.55, 0.3, 1.0), include_angle=True, include_targetname=True),
        _make_ent("misc_explobox", "point", "Props & World FX", "Explosive barrel", bounds=B_ITEM, color=(0.95, 0.4, 0.15), props=[_p("mass", "integer", "Mass", "100"), _p("health", "integer", "Health", "80"), _p("dmg", "integer", "Damage", "150")]),
    ]
    for wcls in ("weapon_shotgun", "weapon_supershotgun", "weapon_machinegun", "weapon_chaingun", "weapon_grenadelauncher", "weapon_rocketlauncher", "weapon_hyperblaster", "weapon_railgun", "weapon_bfg"):
        q2_extra.append(_make_ent(wcls, "point", "Weapons & Items", f"Quake 2 {wcls.replace('_', ' ')}", bounds=B_ITEM, color=(0.25, 0.55, 1.0), include_angle=True, include_target=True))
    for acls in ("ammo_shells", "ammo_bullets", "ammo_cells", "ammo_grenades", "ammo_rockets", "ammo_slugs"):
        q2_extra.append(_make_ent(acls, "point", "Weapons & Items", f"Quake 2 {acls.replace('_', ' ')}", bounds=B_ITEM, color=(0.3, 0.35, 1.0), include_angle=True))
    for icls in ("item_health_small", "item_health", "item_health_large", "item_health_mega", "item_armor_shard", "item_armor_jacket", "item_armor_combat", "item_armor_body", "item_power_screen", "item_power_shield", "item_quad", "item_invulnerability", "item_silencer", "item_breather", "item_enviro", "item_bandolier", "item_pack", "item_adrenaline", "key_blue_key", "key_red_key", "key_data_cd", "key_power_cube", "key_pass"):
        q2_extra.append(_make_ent(icls, "point", "Weapons & Items", f"Quake 2 {icls.replace('_', ' ')}", bounds=B_ITEM, color=(0.3, 0.75, 1.0), include_angle=True))
    for mcls in ("monster_soldier_light", "monster_soldier", "monster_soldier_ss", "monster_infantry", "monster_gunner", "monster_berserk", "monster_gladiator", "monster_medic", "monster_mutant", "monster_parasite", "monster_brain", "monster_chick", "monster_flyer", "monster_hover", "monster_floater", "monster_tank", "monster_tank_commander", "monster_supertank", "monster_jorg", "monster_makron"):
        q2_extra.append(_make_ent(mcls, "point", "Quake 2 Monsters", f"Quake 2 {mcls.replace('_', ' ')}", bounds=B_PLAYER_Q2, color=(1.0, 0.4, 0.15), include_angle=True, include_target=True, include_targetname=True, spawnflags=[FlagBit(1, "Ambush"), FlagBit(2, "Trigger Spawn"), FlagBit(4, "Sight")]))

    for e in q2_extra:
        defs[e.classname] = e
    return defs


_BUILTIN_CACHE: Dict[str, Dict[str, EntityClassDef]] = {}
_MERGED_CACHE: Dict[Tuple[str, str, float], Dict[str, EntityClassDef]] = {}


def get_entity_registry(game: str = "kingpin", extra_fgd_path: Optional[Path] = None) -> Dict[str, EntityClassDef]:
    """Return full entity schema dictionary for `game`, optionally merged with a custom .fgd file."""
    g = "quake2" if (game or "").lower() == "quake2" else "kingpin"
    if g not in _BUILTIN_CACHE:
        _BUILTIN_CACHE[g] = _build_quake2_defs() if g == "quake2" else _build_kingpin_defs()
    base = _BUILTIN_CACHE[g]

    if extra_fgd_path is None or not str(extra_fgd_path).strip():
        return base

    fp = Path(extra_fgd_path)
    if not fp.is_file():
        return base

    try:
        mtime = fp.stat().st_mtime
    except OSError:
        return base

    ckey = (g, str(fp.resolve()), mtime)
    if ckey in _MERGED_CACHE:
        return _MERGED_CACHE[ckey]

    merged: Dict[str, EntityClassDef] = dict(base)
    try:
        loaded = parse_fgd_file(fp)
        for cname, cdef in loaded.items():
            if cname in merged:
                # Merge custom FGD keys/spawnflags on top while preserving built-in ericw-tools defaults
                orig = merged[cname]
                props = dict(orig.properties)
                props.update(cdef.properties)
                sf_map = {f.bit: f for f in orig.spawnflags}
                for f in cdef.spawnflags:
                    sf_map[f.bit] = f
                merged[cname] = EntityClassDef(
                    classname=cname,
                    kind=cdef.kind or orig.kind,
                    category=cdef.category or orig.category,
                    description=cdef.description or orig.description,
                    bases=cdef.bases or orig.bases,
                    bounds=cdef.bounds or orig.bounds,
                    color=cdef.color if cdef.color != (0.6, 0.6, 0.6) else orig.color,
                    model_hint=cdef.model_hint or orig.model_hint,
                    properties=props,
                    spawnflags=sorted(sf_map.values(), key=lambda x: x.bit),
                )
            else:
                merged[cname] = cdef
    except Exception:
        return base

    _MERGED_CACHE[ckey] = merged
    return merged


def get_entity_def(classname: str, game: str = "kingpin", extra_fgd_path: Optional[Path] = None) -> Optional[EntityClassDef]:
    reg = get_entity_registry(game=game, extra_fgd_path=extra_fgd_path)
    if classname in reg:
        return reg[classname]
    low = (classname or "").strip().lower()
    for k, v in reg.items():
        if k.lower() == low:
            return v
    return None


def list_entities_by_category(
    kind: Optional[str] = None,
    game: str = "kingpin",
    extra_fgd_path: Optional[Path] = None,
) -> Dict[str, List[EntityClassDef]]:
    reg = get_entity_registry(game=game, extra_fgd_path=extra_fgd_path)
    cats: Dict[str, List[EntityClassDef]] = {}
    for edef in reg.values():
        if kind and edef.kind != kind:
            continue
        cats.setdefault(edef.category, []).append(edef)
    for clist in cats.values():
        clist.sort(key=lambda e: e.classname)
    return dict(sorted(cats.items()))


def default_spawn_properties(classname: str, game: str = "kingpin", extra_fgd_path: Optional[Path] = None) -> Dict[str, str]:
    """Return engine-safe initial properties when spawning a new entity in Blender."""
    out: Dict[str, str] = {}
    low = (classname or "").strip().lower()
    edef = get_entity_def(classname, game=game, extra_fgd_path=extra_fgd_path)
    if edef is not None:
        sf_default = 0
        for sf in edef.spawnflags:
            if sf.default:
                sf_default |= sf.bit
        if sf_default:
            out["spawnflags"] = str(sf_default)

    # Critical Kingpin engine-safety defaults (prevent crashes & invisible entities!)
    if low == "dm_cashspawn":
        out["type"] = "cashroll"
    elif low == "dm_safebag":
        out["style"] = "1"
    elif low == "lightflare":
        out["spawnflags"] = "2"
        out["light"] = "100"
    elif low == "props_steam_machine":
        out["angles"] = "0 0 1"
        out["thudsurf"] = "5"
        out["thudsnd"] = "5"
        out["wait"] = "1"
    elif low in ("item_cashroll", "item_cashbagsmall", "item_cashbaglarge"):
        out["currentcash"] = "10" if low == "item_cashroll" else ("25" if low == "item_cashbagsmall" else "100")
    elif low == "target_speaker":
        out["noise"] = "world/amb_wind.wav"
        out["attenuation"] = "1"
        out["volume"] = "1.0"
    elif low == "func_door_rotating":
        out["distance"] = "90"
        out["speed"] = "120"
        out["wait"] = "3"
    elif low == "func_door":
        out["speed"] = "100"
        out["wait"] = "3"
        out["lip"] = "8"
    elif low == "func_rotating":
        out["speed"] = "60"
        out["spawnflags"] = "1"
    elif low == "trigger_push":
        out["speed"] = "600"
    elif low == "trigger_hurt":
        out["dmg"] = "20"
    return out
