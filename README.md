# MapModelTools

Complete bidirectional **Blender add-on**, **standalone GUI**, and **CLI toolkit** for **Kingpin: Life of Crime** and **Quake 2** engine maps and models (`TrenchBroom`, `QuArK`, `KPRadiant`, `ericw-tools 2.0`, vanilla `IBSP v38`, and KPX `QBSP v38`).

Zero third-party Python dependencies — pure Python 3.10+ standard library.

## What is included

| Tool / Interface | Inputs | Outputs | Key features |
| :--- | :--- | :--- | :--- |
| **Blender Import Add-on** (`3.6`–`4.3+`) | `.map`, `.bsp` | Blender scene | Valve-220 & Standard Q2 `.map` (TrenchBroom, QuArK, KPRadiant), `IBSP v38` & KPX `QBSP v38` `.bsp`, real `.tga`/`.png`/`.wal` + `pak*.pak` texture loading, exact UVs, Point Lights/Empties, and full `worldspawn` lighting transfer (`_minlight`, `_minlight_color`, `_sunlight`, `sky`, fog, etc.) |
| **Blender Export Add-on** (`3.6`–`4.3+`) | Blender scene | `.map`, `.bsp` | Smart convex detection, coplanar face merging, recursive reflex-edge BSP concave decomposition with hole-bridging caps, open-shell thickening, airtight terrain prisms, convex hull clip helper, exact affine Blender-UV -> Valve-220 **and** Standard Q2 projection, automatic `func_group` `_phong` smoothing, Kingpin presets & safety guards, and direct `.bsp` compilation via `ericw-tools 2.0` |
| **Standalone GUI** (`mapmodeltools-gui` / `launch_gui.pyw`) | `.obj`, `.blend`, `.map`, `.bsp` (+ `.stl`, `.glb`) | `.obj`, `.blend`, `.map`, `.bsp` | Simple any-to-any desktop converter with game/textures folder picker, format toggles, world lighting overrides, and live compile log |
| **Standalone CLIs** | `obj2map`, `blend2map`, `map2obj`, `bsp2obj`, `bsp2map`, `mapmodeltools convert` | `.obj`, `.blend`, `.map`, `.bsp` | Headless batch pipelines, exact `LUMP_BRUSHES` BSP-to-MAP decompilation, and zero-Blender `.obj`/`.glb`/`.stl` conversion |

---

## Installation

> **Just want to download and run it?** Grab the ready-to-use files from [GitHub Releases](https://github.com/the-boiler-room/mapmodeltools/releases) and follow [INSTALL.md](INSTALL.md) (no Python required on Windows).

### 1. Blender Add-on (Blender 3.6 – 4.3+)

Download **`mapmodeltools-blender-addon.zip`** from [Releases](https://github.com/the-boiler-room/mapmodeltools/releases) (keep it zipped — do not extract it), or build it from source with `python tools/build_addon_zip.py`.

- **Blender 4.2+:** `Edit -> Preferences -> Get Extensions -> (menu) Install from Disk...` and select `mapmodeltools-blender-addon.zip` (or drag and drop the `.zip` onto the Blender window).
- **Blender 3.6 – 4.1:** `Edit -> Preferences -> Add-ons -> Install...`, select `mapmodeltools-blender-addon.zip`, and enable **MapModelTools**.

Once enabled:
- **File -> Import:** `Kingpin / Quake 2 (.map)` and `Kingpin / Quake 2 (.bsp)`
- **File -> Export:** `Kingpin / Quake 2 (.map)` and `Kingpin / Quake 2 (.bsp)`
- **3D View Sidebar (`N`):** `MapModelTools` tab for worldspawn lighting (`_minlight`, `_minlight_color`, `sky`, fog), format toggles (`Valve 220` / `Standard Q2`), brush decomposition modes, and quick PlayerClip hulls
- **Material Properties:** `MapModelTools: Kingpin / Q2 Flags` panel with content/surface checkboxes and one-click presets (including **Light Fixture (No Sharp Shadows)** using `CONTENTS_WINDOW`)

### 2. Standalone Windows EXE (no Python required)

Download from [Releases](https://github.com/the-boiler-room/mapmodeltools/releases):
- **`MapModelTools-v0.1.0-win64-GUI.exe`** — single-file desktop converter; double-click to run.
- **`MapModelTools-v0.1.0-win64-Suite.zip`** — portable folder with the GUI plus `obj2map.exe`, `blend2map.exe`, `map2obj.exe`, `bsp2obj.exe`, `bsp2map.exe`, `mapmodeltools.exe`, the Blender plugin ZIP, and `INSTALL.txt`.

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
# OBJ / GLB / STL -> clean airtight Kingpin Valve-220 .map (better than legacy obj2map!)
obj2map arch.obj -o arch.map --game kingpin --map-format valve220 --gamedir C:\Games\kingpin\main

# Export for legacy QuArK / KPRadiant in classic Quake 2 Standard format
obj2map arch.obj -o arch_std.map --map-format standard

# Export a .blend file directly to a sealed, compiled IBSP v38 .bsp
blend2map level.blend -o level.bsp --gamedir C:\Games\kingpin\main --wrap-skybox --add-spawn --compile-quality fast

# Convert a .map to Wavefront .obj + .mtl (reading exact texture sizes from loose files OR pak0.pak!)
map2obj mymap.map -o mymap.obj --gamedir C:\Games\kingpin\main --copy-textures

# Extract a compiled IBSP v38 or KPX QBSP v38 .bsp to .obj + .mtl
bsp2obj bom_cereal_b2.bsp -o cereal.obj --gamedir C:\Games\kingpin\main --skip-sky

# Decompile a compiled .bsp back to an editable .map (recovers LUMP_BRUSHES + entities + worldspawn keys)
bsp2map mymap.bsp -o mymap_decompiled.map --map-format valve220

# Any-to-any conversion (e.g., .bsp -> .blend with packed textures!)
mapmodeltools convert mymap.bsp -o mymap.blend --gamedir C:\Games\kingpin\main --copy-textures
```

---

## Textures, PAK Archives & Lighting Metadata Transfer

- **Textures folder (`--gamedir` / Game Dir):** Point to your game root (`C:\Games\kingpin`), `main/`, `baseq2/`, or `textures/` folder. If omitted, MapModelTools walks parent folders of the input `.map`/`.bsp` automatically.
- **Loose files + `.pak` support:** Reads `.tga`, `.png`, `.jpg`, `.wal`, and `.pcx` dimensions and pixels directly from loose `textures/` folders **and** `pak*.pak` archives (highest pak wins, matching Quake 2 / Kingpin VFS order). `.wal` files are automatically decoded to `.tga` for Blender viewport display and `.mtl` references.
- **Lighting & worldspawn round-tripping:** Importing a `.map` or `.bsp` into Blender automatically transfers `worldspawn` keys (`sky`, `message`, `_minlight`, `_minlight_color`, `_sunlight`, `_sunlight_color`, `_sun_mangle`, `_sunlight2`, `_dirt`, `_bouncestyled`, `fogdensity`, `fogval`, plus arbitrary extra keys) and per-entity keys (`_minlight`, `_minlight_color`, `_shadow`, `_phong`, `_phong_angle`, `_phong_group`, `target`, `targetname`, etc.) so re-exporting preserves them cleanly.

---

## Engine Safety Guards (Kingpin Mode)

When **Target Engine** is set to `kingpin`:
- Texture paths are normalized strictly lowercase with no spaces or hyphens (preventing vanilla Kingpin `MAX_GLTEXTURES` kicks).
- `SURF_SNOW` / `tin` (`0x02000000`) is automatically stripped from structural brushes (prevents `ericw-tools 2.0` Q2R `SURF_ALPHATEST` hull leaks).
- Broken `CONTENTS_PROJECTILECLIP` (`0x4000`) is stripped (prevents Kingpin HOM glitches).
- Bare `CONTENTS_LADDER` (`0x20000000`) is automatically paired with `CONTENTS_PLAYERCLIP` (`0x10000`).
- Entity tokens stay within Kingpin's 127-byte `COM_Parse` limit, and raw newlines in `worldspawn` `"message"` are escaped as `\n`.
- Zero TrenchBroom `_tb_*` properties are emitted.

## License

MIT License — see [LICENSE](LICENSE).
