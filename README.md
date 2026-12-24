# MapModelTools

Full **Kingpin: Life of Crime** and **Quake 2** level authoring inside **Blender (`3.6`–`4.3+`)** — with all baked-in TrenchBroom brush, face, entity, and `ericw-tools 2.0` compiler properties — plus a **standalone desktop GUI** and **CLI converter** between `.obj`, `.blend`, `.map` (Valve 220 and Standard Q2), and `.bsp` (vanilla `IBSP v38` and KPX `QBSP v38`).

Zero third-party Python dependencies — pure Python 3.10+ standard library.

## What is included

| Tool / Interface | Inputs | Outputs | Key features |
| :--- | :--- | :--- | :--- |
| **Blender Level Authoring & Import/Export Add-on** (`3.6`–`4.3+`) | `.map`, `.bsp`, Blender scene | `.map`, `.bsp` | Full TrenchBroom-parity **Entity & Brush Inspector** (150+ built-in Kingpin/Crash/Bagman/SP + 100+ Quake 2 classes, spawnflags & appearflags checkboxes, typed choices/colors/bitmasks, custom `.fgd` loader, and all `ericw-tools 2.0` compiler keys), **Edit-Mode Face & UV Inspector** (all 32 content & 32 surface flags per face without duplicating materials, `pak*.pak` + loose texture browser, UV Lock, World Box Project, Fit 1×1/U/V, Texel Nudge, Align to Active Face, and `SURF_FLOWING` `+U` aim), **parent-child multi-brush entities** (`func_door_rotating` + `CONTENTS_ORIGIN`), **GPU viewport overlays** (target link arrows & entity bounds), TrenchBroom visibility filters, live pre-flight validator, `.pts`/`.lin` leak loader, prefab stamping, fast `bsputil` entity patching, and 1-click Compile & Play |
| **Standalone GUI** (`mapmodeltools-gui` / `launch_gui.pyw`) | `.obj`, `.blend`, `.map`, `.bsp` (+ `.stl`, `.glb`) | `.obj`, `.blend`, `.map`, `.bsp` | Simple any-to-any desktop converter with game/textures folder picker, format toggles, world lighting overrides, `.map` pre-flight validation, and live compile log |
| **Standalone CLIs** | `obj2map`, `blend2map`, `map2obj`, `bsp2obj`, `bsp2map`, `mapmodeltools convert|validate|info` | `.obj`, `.blend`, `.map`, `.bsp` | Headless batch pipelines, exact `LUMP_BRUSHES` BSP-to-MAP decompilation, `.map` validation, and zero-Blender `.obj`/`.glb`/`.stl` conversion |

---

## Mapping entirely in Blender

MapModelTools brings the baked-in TrenchBroom mapping workflow directly into Blender's 3D Viewport (`N` -> **MapModelTools** tab) and `Shift+A` -> **Kingpin / Q2 Entity**:

- **Complete Worldspawn Inspector:** Collapsible sections for General (`sky`, `message`, `gravity`, `sounds`, `episode`, `nextmap`), Sun & Skylights (`_sunlight`, `_sunlight_color`, `_sun_mangle`, `_sunlight_penumbra`, `_sun2*`, `_sunlight2*`, `_sunlight3*`), Ambient/Dirt/Radiosity (`_minlight`, `_minlight_color`, `_dirt*`, `_bounce*`, `_bouncestyled`, `_anglescale`, `_gamma`), Fog (`fogdensity`, `fogval`), RGB pickers, and arbitrary custom worldspawn key-values.
- **Unified Entity & Brush Inspector (Mesh, Empty, and Light):**
  - Searchable class picker covering all Kingpin (SP, DM, Bagman, Crash, AI/Cast, Props, FX), Quake 2, and `ericw-tools 2.0` classes — plus optional loading of any TrenchBroom `.fgd` file (`Custom .fgd` in Engine & Paths).
  - Auto-populated **Spawnflags** checkboxes + standard `!Easy / !Norm / !Hard / !DM` appearflags row.
  - Typed property controls (choices, RGB pickers, bitmasks like `aiflags`, direction sync for `angle` / `props_steam_machine` unit-vector `angles` / spotlight `mangle`) and a raw `+`/`-` Key-Value table.
  - Collapsible **`ericw-tools 2.0` Compiler Keys** (`_phong*`, `_shadow*`, `_minlight*`, `_minlight_exclude`, `_autominlight`, `_dirt`, `_bounce`, `_light_alpha`, `_light_twosided`, `_chop_order`, `_mirrorinside`, `_noclipfaces`, lighting channels).
  - **Multi-brush entities via Blender parenting:** Parent a door handle, glass pane, and `CONTENTS_ORIGIN` pivot cube under a `func_door_rotating` parent (or an Empty container) and they export cleanly as one entity — duplicating with `Shift+D` automatically keeps every copy independent.
- **Edit-Mode Face & UV Inspector:**
  - Toggle any of TrenchBroom's 32 **Content Flags** (including `solid`, `detail`, `window`, `translucent`, `areaportal`, `mist`, `aux`, `fence`, `playerclip`, `monsterclip`, `origin`, `ladder`, and all 6 `current_*` liquid directions) and 32 **Surface Flags** (including `light` with per-face `value`, `sky`, `warp`, `flowing`, `trans33/66`, `alpha`, `wndw33/66`, `translight`, `nodraw`, `hint`, `skip`, `specular`, `diffuse`, `mirror`, `reflect_*`, and all 9 Kingpin footstep sounds) directly on selected polygons without creating duplicate materials.
  - **In-Blender Game Texture Browser:** Search and assign textures directly from loose `textures/` folders or `pak*.pak` archives (`.tga`, `.png`, `.jpg`, and auto-decoded `.wal`).
  - **TrenchBroom UV Tools:** 1-click **UV Lock** (Blender Correct Face Attributes), **World Box Project** (in exact Quake units using each texture's real pixel dimensions), **Align UVs to Active Face** (TrenchBroom `Alt+Click` continuation), **Fit 1×1 / Fit U / Fit V**, **±90° Rotate / Flip / Scale**, texel-exact **Nudge**, and **Aim Flow (`+U`) Down / Along Edge** for `SURF_FLOWING` waterfalls.
- **Viewport Overlays, Filters & Level Helpers:**
  - Cached GPU viewport overlay drawing directional **target link arrows** (`target`, `killtarget`, `pathtarget`, `combattarget`, `guard_target`) and TrenchBroom-colored **entity bounding boxes**.
  - One-click visibility filter buttons (`Clip`, `Trig`, `Hint`, `Sky`, `Ents`) so utility volumes never block editing inside rooms.
  - One-click **Add Entity**, **Link Target -> Targetname**, **Add Origin Brush at Pivot**, **PlayerClip Hull**, **Anti-Snag Glide Skirt** (Kingpin low tapered `22u -> 60°` bevel), **Hint / Skip Brush**, **AreaPortal** (auto-links selected doors), **Trigger Volume**, **Player Scale Guide** (`32×32×72` Kingpin / `32×32×56` Q2), **Stamp Prefab (`.map` at 3D Cursor)**, and **Setup Quake Grid & Viewport** (1:1 Quake units or 32u/m, clip distance, Walk Nav height, and UV Lock).
  - **Pre-Flight Scene Validator**, **Leak Pointfile (`.pts`/`.lin`) 3D Loader** (also auto-loaded if `qbsp -leaktest` reports a leak), **Fast Entity-Only BSP Patch (`bsputil --replace-entities`)**, and **Compile & Play**.

---

## Installation

> **Just want to download and run it?** Grab the ready-to-use files from [GitHub Releases](https://github.com/the-boiler-room/mapmodeltools/releases) and follow [INSTALL.md](INSTALL.md) (no Python required on Windows).

### 1. Blender Add-on (Blender 3.6 – 4.3+)

Download **`mapmodeltools-blender-addon.zip`** from [Releases](https://github.com/the-boiler-room/mapmodeltools/releases) (keep it zipped — do not extract it), or build it from source with `python tools/build_addon_zip.py`.

- **Blender 4.2+:** `Edit -> Preferences -> Get Extensions -> (menu) Install from Disk...` and select `mapmodeltools-blender-addon.zip` (or drag and drop the `.zip` onto the Blender window).
- **Blender 3.6 – 4.1:** `Edit -> Preferences -> Add-ons -> Install...`, select `mapmodeltools-blender-addon.zip`, and enable **MapModelTools**.

### 2. Standalone Windows EXE (no Python required)

Download from [Releases](https://github.com/the-boiler-room/mapmodeltools/releases):
- **`MapModelTools-v0.2.0-win64-GUI.exe`** — single-file desktop converter; double-click to run.
- **`MapModelTools-v0.2.0-win64-Suite.zip`** — portable folder with the GUI plus `obj2map.exe`, `blend2map.exe`, `map2obj.exe`, `bsp2obj.exe`, `bsp2map.exe`, `mapmodeltools.exe`, the Blender plugin ZIP, and `INSTALL.txt`.

### 3. From Source (Python 3.10+ on Windows / Linux / macOS)

```bash
pip install -e .
mapmodeltools-gui
# or without installing:
python launch_gui.pyw
```

---

## CLI Examples

```bash
# OBJ / GLB / STL -> clean airtight Kingpin Valve-220 .map
obj2map arch.obj -o arch.map --game kingpin --map-format valve220 --gamedir C:\Games\kingpin\main

# Export for legacy QuArK / KPRadiant in classic Quake 2 Standard format
obj2map arch.obj -o arch_std.map --map-format standard

# Export a .blend file directly to a sealed, compiled IBSP v38 .bsp
blend2map level.blend -o level.bsp --gamedir C:\Games\kingpin\main --wrap-skybox --add-spawn --compile-quality fast

# Pre-flight validate a .map file (checks spawns, origin brushes, dm_cashspawn type, structural tin, minlight, targets)
mapmodeltools validate mymap.map --game kingpin

# Convert a .map to Wavefront .obj + .mtl (reading exact texture sizes from loose files OR pak0.pak)
map2obj mymap.map -o mymap.obj --gamedir C:\Games\kingpin\main --copy-textures

# Extract or decompile a compiled IBSP v38 or KPX QBSP v38 .bsp
bsp2obj bom_cereal_b3.bsp -o cereal.obj --gamedir C:\Games\kingpin\main --skip-sky
bsp2map mymap.bsp -o mymap_decompiled.map --map-format valve220
```

---

## Engine Safety Guards (Kingpin Mode)

When **Target Engine** is set to `kingpin`:
- Texture paths are normalized strictly lowercase with no spaces or hyphens (preventing vanilla Kingpin `MAX_GLTEXTURES` kicks).
- `SURF_SNOW` / `tin` (`0x02000000`) is automatically stripped from structural `worldspawn` and structural `func_group` brushes (prevents `ericw-tools 2.0` Q2R `SURF_ALPHATEST` hull leaks).
- Internal concave split caps force `common/0_nodraw` + `SURF_NODRAW` (never inheriting `SURF_SKY`, `SURF_WARP`, `SURF_LIGHT`, `SURF_ALPHA`, or `SURF_TRANS*`).
- Broken `CONTENTS_PROJECTILECLIP` (`0x4000`) is stripped (prevents Kingpin HOM glitches).
- Bare `CONTENTS_LADDER` (`0x20000000`) is automatically paired with `CONTENTS_PLAYERCLIP` (`0x10000`).
- Entity tokens stay within Kingpin's 127-byte `COM_Parse` limit, raw newlines in `worldspawn` `"message"` are escaped as `\n`, and zero TrenchBroom `_tb_*` properties are emitted.

## License

MIT License — see [LICENSE](LICENSE).
