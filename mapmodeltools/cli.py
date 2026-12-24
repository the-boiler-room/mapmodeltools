"""Unified CLI exposing mapmodeltools, blend2map, obj2map, map2obj, bsp2obj, bsp2map, and mapmodeltools-gui."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from .bsp_parser import parse_bsp_file
from .converter import ConvertOptions, convert_file
from .loaders import load_mesh_file
from .map_parser import parse_map_file
from .validator import validate_map_file


def find_blender_executable(explicit: Optional[str] = None) -> Optional[Path]:
    """Locate Blender executable from explicit arg, env, PATH, or standard install directories."""
    candidates: List[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_b = os.getenv("BLENDER_EXECUTABLE") or os.getenv("BLENDER_BIN")
    if env_b:
        candidates.append(Path(env_b))
    on_path = shutil.which("blender")
    if on_path:
        candidates.append(Path(on_path))

    win_base = Path(r"C:\Program Files\Blender Foundation")
    if win_base.is_dir():
        for d in sorted(win_base.iterdir(), reverse=True):
            exe = d / "blender.exe"
            if exe.is_file():
                candidates.append(exe)
    mac_exe = Path("/Applications/Blender.app/Contents/MacOS/Blender")
    if mac_exe.is_file():
        candidates.append(mac_exe)

    for c in candidates:
        if c.is_file():
            return c
    return None


def _add_common_convert_args(p: argparse.ArgumentParser, *, default_scale: Optional[float] = None) -> None:
    p.add_argument("input", help="Input file (.obj, .blend, .map, .bsp, .stl, .glb, .gltf).")
    p.add_argument("-o", "--output", required=True, help="Output file (.obj, .blend, .map, or .bsp).")
    p.add_argument("--game", choices=["kingpin", "quake2"], default="kingpin", help="Target engine (default: kingpin).")
    p.add_argument("--map-format", choices=["valve220", "standard"], default="valve220", help=".map format: valve220 (TrenchBroom/ericw) or standard (QuArK/KPRadiant/Q2).")
    p.add_argument("--bsp-format", choices=["ibsp", "qbsp"], default="ibsp", help=".bsp format: ibsp (vanilla v38) or qbsp (KPX extended -qbism).")
    p.add_argument("--compile-quality", choices=["fast", "extra4", "qbsp_only"], default="fast", help="ericw-tools compile quality when outputting .bsp (default: fast).")
    p.add_argument("--mode", choices=["auto", "convex", "decompose", "thicken", "terrain", "hull"], default="auto", help="Brush decomposition mode when outputting .map/.bsp (default: auto).")
    p.add_argument("--scale", type=float, default=default_scale, help="Coordinate scale multiplier (auto-selected per direction if omitted).")
    p.add_argument("--snap", type=float, default=0.0, help="Vertex grid snap in Quake units (e.g. 1, 0.5, 0.25; 0 = off).")
    p.add_argument("--thickness", type=float, default=8.0, help="Shell thickness in Quake units for open surfaces (default: 8).")
    p.add_argument("--terrain-pad", type=float, default=32.0, help="Base slab thickness below lowest terrain point (default: 32).")
    p.add_argument("--texture", default="common/0_default", help="Fallback lowercase texture path.")
    p.add_argument("--tex-size", type=int, nargs=2, default=[256, 256], metavar=("W", "H"), help="Default texture pixel size when texture file is absent (default: 256 256).")
    p.add_argument("--gamedir", default=None, help="Game root, main/, baseq2/, or textures/ directory (also reads pak*.pak archives).")
    p.add_argument("--copy-textures", action="store_true", help="Copy/extract referenced textures alongside output .obj or pack into .blend.")
    p.add_argument("--structural", action="store_true", help="Emit brushes as structural instead of CONTENTS_DETAIL.")
    p.add_argument("--entity", default="worldspawn", help="Brush entity classname when converting meshes to .map (default: worldspawn).")
    p.add_argument("--phong-angle", type=float, default=65.0, help="Phong smoothing angle in degrees for smooth-shaded meshes (0 disables; default: 65).")
    p.add_argument("--no-uvs", action="store_true", help="Ignore source UVs and use world-space box projection.")
    p.add_argument("--uv-scale", type=float, default=1.0, help="Fallback box-projection texture scale (default: 1.0).")
    p.add_argument("--sky", default="sr", help="worldspawn sky key (default: sr).")
    p.add_argument("--message", default="", help="worldspawn map title (use \\n for 2-line title).")
    p.add_argument("--minlight", default="", help="worldspawn _minlight override (0..1 in Q2/Kingpin).")
    p.add_argument("--minlight-color", default="", help="worldspawn _minlight_color RGB override.")
    p.add_argument("--wrap-skybox", action="store_true", help="Wrap exported .map/.bsp geometry in a sealed structural skybox.")
    p.add_argument("--skybox-pad", type=float, default=256.0, help="Skybox padding in Quake units (default: 256).")
    p.add_argument("--add-spawn", action="store_true", help="Add default info_player_start & info_player_deathmatch if missing.")
    p.add_argument("--keep-nodraw", action="store_true", help="Keep SURF_NODRAW / skip / hint faces when converting from .map/.bsp.")
    p.add_argument("--skip-sky", action="store_true", help="Skip SURF_SKY faces when converting from .map/.bsp.")
    p.add_argument("--keep-clip", action="store_true", help="Keep playerclip/monsterclip brushes when converting from .map.")
    p.add_argument("--keep-triggers", action="store_true", help="Keep trigger/origin faces when converting from .map/.bsp.")
    p.add_argument("--split-brushes", action="store_true", help="Emit one OBJ/Blender object per individual .map brush.")
    p.add_argument("--keep-z-up", action="store_true", help="Keep Z-up coordinates for OBJ I/O instead of converting Y-up <-> Z-up.")
    p.add_argument("--triangulate", action="store_true", help="Triangulate polygons when exporting OBJ.")
    p.add_argument("--blender", default=None, help="Path to Blender executable (auto-detected if omitted).")
    p.add_argument("--tools-dir", default=None, help="Path to ericw-tools directory containing qbsp/vis/light (auto-detected if omitted).")
    p.add_argument("--selected-only", action="store_true", help="Export only selected objects from a .blend file.")
    p.add_argument("--no-lights", action="store_true", help="Skip exporting Blender Lights.")
    p.add_argument("--no-empties", action="store_true", help="Skip exporting Blender Empties.")


def _run_convert(args: argparse.Namespace) -> int:
    opts = ConvertOptions(
        game=args.game,
        map_format=args.map_format,
        bsp_format=args.bsp_format,
        compile_quality=args.compile_quality,
        brush_mode=args.mode,
        scale=args.scale,
        grid_snap=float(args.snap),
        shell_thickness=float(args.thickness),
        terrain_base_pad=float(args.terrain_pad),
        structural=bool(args.structural),
        entity_class=args.entity,
        phong_angle=float(args.phong_angle),
        use_uvs=not bool(args.no_uvs),
        uv_fallback_scale=float(args.uv_scale),
        default_texture=args.texture,
        default_tex_size=(int(args.tex_size[0]), int(args.tex_size[1])),
        gamedir=Path(args.gamedir) if args.gamedir else None,
        copy_textures=bool(args.copy_textures),
        sky=args.sky,
        map_message=args.message,
        minlight=args.minlight,
        minlight_color=args.minlight_color,
        wrap_skybox=bool(args.wrap_skybox),
        skybox_pad=float(args.skybox_pad),
        add_default_spawn=bool(args.add_spawn),
        skip_nodraw=not bool(args.keep_nodraw),
        skip_sky=bool(args.skip_sky),
        skip_clip=not bool(args.keep_clip),
        skip_trigger=not bool(args.keep_triggers),
        split_brushes=bool(args.split_brushes),
        keep_z_up=bool(args.keep_z_up),
        triangulate=bool(args.triangulate),
        blender_exe=Path(args.blender) if args.blender else None,
        ericw_tools_dir=Path(args.tools_dir) if args.tools_dir else None,
        selected_only=bool(args.selected_only),
        export_lights=not bool(args.no_lights),
        export_empties=not bool(args.no_empties),
    )
    res = convert_file(Path(args.input), Path(args.output), opts, log_cb=print)
    for w in res.warnings[:25]:
        print(f"  [WARN] {w}")
    if not res.ok:
        print(f"[ERROR] {res.summary}", file=sys.stderr)
        return 1
    return 0


def _run_info(args: argparse.Namespace) -> int:
    p = Path(args.input).resolve()
    if not p.is_file():
        print(f"ERROR: File not found: {p}", file=sys.stderr)
        return 2
    ext = p.suffix.lower()
    if ext == ".map":
        sc = parse_map_file(p)
        ws = sc.entities[0].properties if (sc.entities and sc.entities[0].classname == "worldspawn") else {}
        print(f".map info: {p.name}")
        print(f"  Entities   : {len(sc.entities)}")
        print(f"  Brushes    : {sc.brush_count}")
        print(f"  Faces      : {sc.face_count}")
        for k in ("message", "sky", "_minlight", "_minlight_color", "_sunlight", "fogdensity"):
            if k in ws:
                print(f"  worldspawn.{k}: {ws[k]!r}")
        return 0
    if ext == ".bsp":
        sc = parse_bsp_file(p, skip_nodraw=False, skip_trigger=False)
        print(f".bsp info: {p.name} ({sc.magic} v{sc.version})")
        print(f"  Models        : {len(sc.models)}")
        print(f"  Visible Faces : {sc.total_faces}")
        print(f"  Point Ents    : {len(sc.point_entities)}")
        for k in ("message", "sky", "_minlight", "_minlight_color", "_sunlight", "fogdensity"):
            if k in sc.worldspawn_properties:
                print(f"  worldspawn.{k}: {sc.worldspawn_properties[k]!r}")
        return 0
    meshes = load_mesh_file(p)
    tot_v = sum(len(m.verts) for m in meshes)
    tot_f = sum(len(m.faces) for m in meshes)
    print(f"Mesh info: {p.name} ({len(meshes)} object(s), {tot_v} verts, {tot_f} faces)")
    return 0


def _run_validate(args: argparse.Namespace) -> int:
    p = Path(args.input).resolve()
    if not p.is_file():
        print(f"ERROR: File not found: {p}", file=sys.stderr)
        return 2
    fgd_p = Path(args.fgd).resolve() if getattr(args, "fgd", None) else None
    rep = validate_map_file(p, game=args.game, extra_fgd_path=fgd_p)
    print(f"Validate {p.name} ({args.game}): {rep.summary()}")
    for iss in rep.issues:
        obj_tag = f" [{iss.object_name}]" if iss.object_name else ""
        print(f"  [{iss.severity}] {iss.code}{obj_tag}: {iss.message}")
    return 0 if rep.ok else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mapmodeltools",
        description="Kingpin / Quake 2 bidirectional Blender, GUI & CLI converter (obj, blend, map, bsp).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name, desc, d_scale in (
        ("convert", "Universal converter: any of (obj, blend, map, bsp) -> any of (obj, blend, map, bsp).", None),
        ("blend2map", "Export a Blender .blend scene (or mesh) to a Kingpin / Q2 .map file.", 32.0),
        ("obj2map", "Convert .obj/.stl/.glb/.gltf to clean airtight Kingpin / Q2 .map brushes.", 1.0),
        ("map2obj", "Convert a Kingpin / Q2 .map file to Wavefront .obj + .mtl.", 1.0),
        ("bsp2obj", "Convert a compiled IBSP/QBSP v38 .bsp file to Wavefront .obj + .mtl.", 1.0),
        ("bsp2map", "Decompile an IBSP/QBSP v38 .bsp back into an editable .map file.", 1.0),
    ):
        sp = sub.add_parser(cmd_name, help=desc)
        _add_common_convert_args(sp, default_scale=d_scale)
        sp.set_defaults(func=_run_convert)

    p_gui = sub.add_parser("gui", help="Launch the standalone graphical converter.")
    p_gui.set_defaults(func=lambda _a: main_gui())

    p_info = sub.add_parser("info", help="Inspect entities, brushes, faces, models, and lighting keys.")
    p_info.add_argument("input", help="File to inspect (.map, .bsp, .obj, .stl, .glb).")
    p_info.set_defaults(func=_run_info)

    p_val = sub.add_parser("validate", help="Pre-flight validate a Kingpin / Q2 .map file.")
    p_val.add_argument("input", help=".map file to validate.")
    p_val.add_argument("--game", choices=["kingpin", "quake2"], default="kingpin")
    p_val.add_argument("--fgd", default=None, help="Optional custom TrenchBroom .fgd file.")
    p_val.set_defaults(func=_run_validate)

    args = parser.parse_args(argv)
    return int(args.func(args))


def main_gui(argv: Optional[Sequence[str]] = None) -> int:
    _ = argv
    from .gui import launch_gui

    return launch_gui()


def main_blend2map(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="blend2map", description="Export .blend (or mesh) to Kingpin / Q2 .map or .bsp.")
    _add_common_convert_args(p, default_scale=32.0)
    return _run_convert(p.parse_args(argv))


def main_obj2map(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="obj2map", description="Convert .obj/.stl/.glb/.gltf to clean Kingpin / Q2 .map brushes.")
    _add_common_convert_args(p, default_scale=1.0)
    return _run_convert(p.parse_args(argv))


def main_map2obj(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="map2obj", description="Convert Kingpin / Q2 .map to Wavefront .obj + .mtl.")
    _add_common_convert_args(p, default_scale=1.0)
    return _run_convert(p.parse_args(argv))


def main_bsp2obj(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="bsp2obj", description="Convert compiled IBSP/QBSP v38 .bsp to Wavefront .obj + .mtl.")
    _add_common_convert_args(p, default_scale=1.0)
    return _run_convert(p.parse_args(argv))


def main_bsp2map(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="bsp2map", description="Decompile compiled IBSP/QBSP v38 .bsp back into an editable .map.")
    _add_common_convert_args(p, default_scale=1.0)
    return _run_convert(p.parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
