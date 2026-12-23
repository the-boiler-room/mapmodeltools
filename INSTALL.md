# MapModelTools — Install & Quick-Start Guide

MapModelTools converts levels and models back and forth between **Blender**, **Wavefront OBJ** (`.obj`), **Quake 2 / Kingpin `.map`** (Valve 220 and Standard Q2 formats, compatible with TrenchBroom, QuArK, and KPRadiant), and **compiled `.bsp`** (`IBSP v38` and KPX `QBSP v38`).

---

## Which file should I download?

From the [GitHub Releases](https://github.com/the-boiler-room/mapmodeltools/releases) page, grab whichever matches what you want:

1. **Blender plugin only:** `mapmodeltools-blender-addon.zip`
   - Adds `.map` and `.bsp` import/export plus Kingpin/Quake 2 material flags and worldspawn lighting controls inside Blender 3.6–4.3+.
   - **Do not unzip this file** — Blender installs the `.zip` directly.
2. **Standalone Windows app (single EXE):** `MapModelTools-v0.1.0-win64-GUI.exe`
   - Double-click to run the visual converter on Windows 10/11. **No Python installation required.**
3. **Full portable Windows bundle:** `MapModelTools-v0.1.0-win64-Suite.zip`
   - Extract anywhere. Contains the standalone GUI (`MapModelTools-GUI.exe`), all command-line converters (`obj2map.exe`, `blend2map.exe`, `map2obj.exe`, `bsp2obj.exe`, `bsp2map.exe`, `mapmodeltools.exe`), the Blender plugin ZIP, and this guide.

---

## Installing the Blender plugin (Blender 3.6 – 4.3+)

> **Important:** Keep `mapmodeltools-blender-addon.zip` as a `.zip` file. Do not extract it first.

### Blender 4.2, 4.3, and newer (Extensions system)

1. Open **Blender**.
2. Go to **Edit -> Preferences -> Get Extensions**.
3. Click the small down-arrow menu (`v`) in the top-right corner of the Preferences window and choose **Install from Disk...**
   *(Shortcut: you can also drag and drop `mapmodeltools-blender-addon.zip` straight onto the Blender window.)*
4. Browse to `mapmodeltools-blender-addon.zip` and click **Install from Disk**.
5. Confirm **MapModelTools** appears in the list with its checkbox enabled.

### Blender 3.6 to 4.1 (Legacy Add-ons system)

1. Open **Blender**.
2. Go to **Edit -> Preferences -> Add-ons**.
3. Click **Install...** near the top-right corner.
4. Select `mapmodeltools-blender-addon.zip` and click **Install Add-on**.
5. Search for `MapModelTools` and check the box next to **Import-Export: MapModelTools** to enable it.

### Where to find the tools in Blender

Once enabled, MapModelTools adds four places in the Blender UI:

- **Import:** `File -> Import -> Kingpin / Quake 2 (.map)` and `File -> Import -> Kingpin / Quake 2 (.bsp)`
- **Export:** `File -> Export -> Kingpin / Quake 2 (.map)` and `File -> Export -> Kingpin / Quake 2 (.bsp)`
- **3D Viewport Sidebar (`N` key) -> `MapModelTools` tab:**
  - Set **Target Engine** (`Kingpin` or `Quake 2`) and **Map Format** (`Valve 220` or `Standard Q2`).
  - Set **Game / Textures Folder** so Blender loads loose textures and `pak*.pak` textures cleanly and exports matching UV scale.
  - Edit `worldspawn` lighting keys (`_minlight`, `_minlight_color`, `sky`, `_sunlight`, fog, etc.) — importing a `.map` or `.bsp` fills these in automatically so re-exporting keeps your lighting intact.
  - Choose per-object brush conversion mode (`Auto`, `Convex`, `Concave Decompose`, `Thicken Shell`, `Terrain Prism`, or `Convex Hull`) and generate quick `PlayerClip` hulls.
- **Material Properties -> `MapModelTools: Kingpin / Q2 Flags`:**
  - Toggle surface and content flags, custom texture path overrides, light emission value, and one-click presets (such as **Light Fixture (No Sharp Shadows)** using `CONTENTS_WINDOW`, **Glass**, **Clip**, **Water**, and **Ladder**).

### Updating the Blender plugin

Uninstall the old version from **Preferences -> Get Extensions** (or **Add-ons**), restart Blender if prompted, then install the new `mapmodeltools-blender-addon.zip` using the same steps above.

---

## Using the standalone Windows GUI (`MapModelTools-v0.1.0-win64-GUI.exe`)

1. Download **`MapModelTools-v0.1.0-win64-GUI.exe`** (or extract **`MapModelTools-v0.1.0-win64-Suite.zip`** and open `MapModelTools-GUI.exe`).
2. Double-click the `.exe` to launch. No Python or extra packages are required.
   - *Windows SmartScreen note:* Because this is an unsigned community tool, Windows may show **"Windows protected your PC"** the first time you run it. Click **More info -> Run anyway**. You can also check the file hash against `SHA256SUMS.txt`.
3. Choose your **Input File** (`.obj`, `.stl`, `.glb`, `.blend`, `.map`, or `.bsp`) and **Output File** (`.obj`, `.blend`, `.map`, or `.bsp`).
4. *(Recommended)* Set **Game / Textures Folder** to your game directory (for example `C:\Games\kingpin\main` or `C:\Games\quake2\baseq2`) or directly to a `textures` folder.
   - If you leave it blank, MapModelTools checks parent folders of the input `.map` or `.bsp` automatically.
   - Reads loose `.tga`, `.png`, `.jpg`, `.wal`, and `.pcx` files **and** reads inside `pak0.pak` / `pak*.pak` archives automatically.
   - Check **Copy / Pack Textures** if you want referenced textures copied beside an exported `.obj` (or packed into an exported `.blend`).
5. Pick your **Target Engine** (`Kingpin` or `Quake 2`) and **Map Format**:
   - **Valve 220** (recommended for TrenchBroom, ericw-tools 2.0, modern KPRadiant, and exact Blender UV matching).
   - **Standard Q2** (for classic QuArK and older Quake 2 editors that do not support Valve 220 axes).
6. Click **Convert** and watch the log at the bottom.

### Optional external tools (only needed for `.blend` or compiling `.bsp`)

- **`.obj` / `.stl` / `.glb` / `.map` / `.bsp` (reading & decompiling):** Works completely standalone with nothing else installed.
- **Reading or writing `.blend` files from the standalone GUI/CLI:** Requires **Blender 3.6+** installed on your PC. MapModelTools auto-detects Blender in standard install folders, or you can point **Blender Path** to your `blender.exe`.
- **Compiling directly to `.bsp`:** Requires **ericw-tools** (`qbsp.exe`, `vis.exe`, `light.exe`). MapModelTools auto-detects `ericw-tools` on `PATH` or common folders, or you can browse to its folder in **ericw-tools Dir**.

---

## Using the standalone Windows CLI tools (Suite ZIP)

If you downloaded `MapModelTools-v0.1.0-win64-Suite.zip`, extract the folder and open Command Prompt or PowerShell inside it:

```bat
REM Convert an OBJ model to a Valve-220 Kingpin .map
obj2map.exe arch.obj -o arch.map --game kingpin --map-format valve220 --gamedir C:\Games\kingpin\main

REM Convert a .map to .obj + .mtl and copy referenced textures
map2obj.exe mymap.map -o mymap.obj --gamedir C:\Games\kingpin\main --copy-textures

REM Extract a compiled .bsp to .obj + .mtl
bsp2obj.exe mymap.bsp -o mymap.obj --gamedir C:\Games\kingpin\main --skip-sky

REM Decompile a compiled .bsp back into an editable .map
bsp2map.exe mymap.bsp -o mymap_decompiled.map --map-format valve220

REM Convert a .blend scene straight to a compiled .bsp
blend2map.exe mylevel.blend -o mylevel.bsp --gamedir C:\Games\kingpin\main --wrap-skybox --add-spawn

REM Universal converter (for example .bsp -> .blend with packed textures)
mapmodeltools.exe convert mymap.bsp -o mymap.blend --gamedir C:\Games\kingpin\main --copy-textures
```

Run any tool with `--help` (for example `obj2map.exe --help`) to see all options.
