"""Universal Any-to-Any conversion router supporting {obj, stl, glb, blend, map, bsp} <-> {obj, blend, map, bsp}."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .bsp_parser import bsp_to_map_document, parse_bsp_file
from .compiler import CompileSettings, compile_map_to_bsp
from .exporter import ExportSettings, write_map_file
from .flags import CONTENTS_DETAIL, sanitize_texture_name
from .loaders import load_mesh_file
from .map_parser import parse_map_file
from .map_writer import serialize_map
from .obj_writer import bsp_scene_to_obj, map_scene_to_obj
from .textures import TextureResolver, auto_detect_gamedir


@dataclass
class ConvertOptions:
    game: str = "kingpin"              # "kingpin" | "quake2"
    map_format: str = "valve220"       # "valve220" | "standard"
    bsp_format: str = "ibsp"           # "ibsp" | "qbsp"
    compile_quality: str = "fast"      # "qbsp_only" | "fast" | "extra4"
    brush_mode: str = "auto"           # "auto" | "convex" | "decompose" | "thicken" | "terrain" | "hull"
    scale: Optional[float] = None      # Auto-picked per direction if None
    grid_snap: float = 0.0
    shell_thickness: float = 8.0
    terrain_base_pad: float = 32.0
    structural: bool = False
    entity_class: str = "worldspawn"
    phong_angle: float = 65.0
    use_uvs: bool = True
    uv_fallback_scale: float = 1.0
    default_texture: str = "common/0_default"
    default_tex_size: Tuple[int, int] = (256, 256)
    gamedir: Optional[Path] = None
    copy_textures: bool = False        # Copy referenced textures alongside output .obj/.blend
    sky: str = "sr"
    map_message: str = ""
    minlight: str = ""
    minlight_color: str = ""
    extra_worldspawn_kv: Dict[str, str] = field(default_factory=dict)
    wrap_skybox: bool = False
    skybox_pad: float = 256.0
    add_default_spawn: bool = False
    skip_nodraw: bool = True
    skip_sky: bool = False
    skip_clip: bool = True
    skip_trigger: bool = True
    split_brushes: bool = False
    keep_z_up: bool = False
    triangulate: bool = False
    blender_exe: Optional[Path] = None
    ericw_tools_dir: Optional[Path] = None
    selected_only: bool = False
    export_lights: bool = True
    export_empties: bool = True


@dataclass
class ConvertResult:
    ok: bool
    input_path: Path
    output_path: Path
    summary: str
    warnings: List[str] = field(default_factory=list)
    logs: List[str] = field(default_factory=list)


def _run_blender_bridge(
    blender_exe: Optional[Path],
    task_payload: dict,
    *,
    blend_file: Optional[Path] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str, List[str]]:
    from .cli import find_blender_executable

    exe = find_blender_executable(str(blender_exe) if blender_exe else None)
    if exe is None:
        return False, "Could not find Blender executable (install Blender 3.6+ or set Blender Path).", []

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bridge = Path(getattr(sys, "_MEIPASS")) / "mapmodeltools_src" / "mapmodeltools" / "blender_addon" / "headless_bridge.py"
    else:
        bridge = Path(__file__).resolve().parent / "blender_addon" / "headless_bridge.py"
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
        json.dump(task_payload, tf)
        task_file = Path(tf.name)

    cmd = [str(exe), "--background"]
    if blend_file is not None:
        cmd.append(str(blend_file))
    else:
        cmd.append("--factory-startup")
    cmd.extend(["--python-exit-code", "1", "--python", str(bridge), "--", "--task-json", str(task_file)])

    logs: List[str] = []
    if log_cb:
        log_cb("Running headless Blender: " + " ".join(cmd))
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        for ln in combined.splitlines():
            s = ln.rstrip()
            if s:
                logs.append(s)
                if log_cb:
                    log_cb(s)
        if proc.returncode != 0:
            return False, f"Blender bridge failed (exit {proc.returncode}).", logs
        ok_lines = [ln for ln in logs if "[OK]" in ln]
        return True, ok_lines[-1] if ok_lines else "Blender bridge completed.", logs
    finally:
        task_file.unlink(missing_ok=True)


def _collect_worldspawn_overrides(opts: ConvertOptions) -> Dict[str, str]:
    ws = dict(opts.extra_worldspawn_kv)
    if opts.minlight.strip():
        ws["_minlight"] = opts.minlight.strip()
    if opts.minlight_color.strip():
        ws["_minlight_color"] = opts.minlight_color.strip()
    return ws


def convert_file(
    src: Path,
    dst: Path,
    opts: Optional[ConvertOptions] = None,
    *,
    log_cb: Optional[Callable[[str], None]] = None,
) -> ConvertResult:
    """Convert between any supported input (.obj/.stl/.glb/.blend/.map/.bsp) and output (.obj/.blend/.map/.bsp)."""
    cfg = opts or ConvertOptions()
    in_p = Path(src).resolve()
    out_p = Path(dst).resolve()
    if not in_p.is_file():
        return ConvertResult(False, in_p, out_p, f"Input file not found: {in_p}")

    in_ext = in_p.suffix.lower()
    out_ext = out_p.suffix.lower()
    gd = Path(cfg.gamedir).resolve() if cfg.gamedir else auto_detect_gamedir(in_p)

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)

    mesh_exts = {".obj", ".stl", ".glb", ".gltf"}

    # 1. MESH (.obj/.stl/.glb) -> .map
    if in_ext in mesh_exts and out_ext == ".map":
        scale = float(cfg.scale if cfg.scale is not None else 1.0)
        meshes = load_mesh_file(
            in_p,
            scale=scale,
            y_up_to_z_up=not cfg.keep_z_up,
            default_texture=sanitize_texture_name(cfg.default_texture),
            default_tex_size=cfg.default_tex_size,
        )
        # If gamedir is available, resolve real pixel sizes for each material texture!
        resolver = TextureResolver(gamedir=gd, default_size=cfg.default_tex_size)
        for m in meshes:
            m.mode = cfg.brush_mode.upper()
            m.grid_snap = cfg.grid_snap
            m.shell_thickness = cfg.shell_thickness
            m.terrain_base_pad = cfg.terrain_base_pad
            m.force_detail = False if cfg.structural else True
            m.entity_class = cfg.entity_class
            m.phong_angle = cfg.phong_angle
            m.use_uvs = cfg.use_uvs
            m.uv_fallback_scale = cfg.uv_fallback_scale
            for mat in m.materials:
                mat.tex_size = resolver.get_size(mat.texture)
                if cfg.structural:
                    mat.contents &= ~CONTENTS_DETAIL
        es = ExportSettings(
            game=cfg.game,
            map_format=cfg.map_format,
            sky=cfg.sky,
            map_message=cfg.map_message,
            worldspawn_kv=_collect_worldspawn_overrides(cfg),
            wrap_skybox=cfg.wrap_skybox,
            skybox_pad=cfg.skybox_pad,
            add_default_spawn=cfg.add_default_spawn,
        )
        rep = write_map_file(out_p, meshes, [], es)
        _log(f"[OK] {rep.summary()}")
        return ConvertResult(True, in_p, out_p, rep.summary(), warnings=rep.warnings)

    # 2. .map -> .obj
    if in_ext == ".map" and out_ext == ".obj":
        scale = float(cfg.scale if cfg.scale is not None else 1.0)
        resolver = TextureResolver(gamedir=gd, default_size=cfg.default_tex_size)
        scene = parse_map_file(
            in_p,
            gamedir=gd,
            default_tex_size=cfg.default_tex_size,
            skip_nodraw=cfg.skip_nodraw,
            skip_sky=cfg.skip_sky,
            skip_clip=cfg.skip_clip,
            skip_trigger=cfg.skip_trigger,
            scale=scale,
        )
        if cfg.copy_textures and gd is not None:
            tex_names = [f.texture for e in scene.entities for b in e.brushes for f in b.faces]
            copied = resolver.copy_textures_to(tex_names, out_p.parent / "textures")
            resolver = TextureResolver(gamedir=out_p.parent, default_size=cfg.default_tex_size)
            _log(f"[OK] Copied {len(copied)} texture(s) -> {out_p.parent / 'textures'}")
        rep = map_scene_to_obj(
            scene,
            out_p,
            resolver=resolver,
            split_brushes=cfg.split_brushes,
            z_up_to_y_up=not cfg.keep_z_up,
            triangulate=cfg.triangulate,
        )
        _log(f"[OK] {rep.summary()}")
        return ConvertResult(True, in_p, out_p, rep.summary(), warnings=scene.warnings)

    # 3. .bsp -> .obj
    if in_ext == ".bsp" and out_ext == ".obj":
        scale = float(cfg.scale if cfg.scale is not None else 1.0)
        resolver = TextureResolver(gamedir=gd, default_size=cfg.default_tex_size)
        scene = parse_bsp_file(
            in_p,
            gamedir=gd,
            default_tex_size=cfg.default_tex_size,
            skip_nodraw=cfg.skip_nodraw,
            skip_sky=cfg.skip_sky,
            skip_trigger=cfg.skip_trigger,
            scale=scale,
        )
        if cfg.copy_textures and gd is not None:
            tex_names = [f.texture for m in scene.models for f in m.faces]
            copied = resolver.copy_textures_to(tex_names, out_p.parent / "textures")
            resolver = TextureResolver(gamedir=out_p.parent, default_size=cfg.default_tex_size)
            _log(f"[OK] Copied {len(copied)} texture(s) -> {out_p.parent / 'textures'}")
        rep = bsp_scene_to_obj(
            scene,
            out_p,
            resolver=resolver,
            z_up_to_y_up=not cfg.keep_z_up,
            triangulate=cfg.triangulate,
        )
        _log(f"[OK] {rep.summary()}")
        return ConvertResult(True, in_p, out_p, rep.summary(), warnings=scene.warnings)

    # 4. .bsp -> .map (direct LUMP_BRUSHES decompile preserving entities, UVs, flags & worldspawn keys!)
    if in_ext == ".bsp" and out_ext == ".map":
        scale = float(cfg.scale if cfg.scale is not None else 1.0)
        doc, warns = bsp_to_map_document(
            in_p,
            game=cfg.game,
            map_format=cfg.map_format,
            scale=scale,
        )
        for k, v in _collect_worldspawn_overrides(cfg).items():
            doc.worldspawn_kv[k] = v
        if cfg.wrap_skybox:
            doc.wrap_skybox = True
            doc.skybox_pad = cfg.skybox_pad
        if cfg.add_default_spawn:
            doc.add_default_spawn = True
        text, ser_warns = serialize_map(doc)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8", newline="\n")
        tot_b = len(doc.world_brushes) + sum(len(bl) for _, _, bl in doc.brush_entities)
        summary = f"Decompiled {in_p.name} -> {out_p.name} ({tot_b} brush(es), {len(doc.brush_entities)} brush entity(s), {len(doc.point_entities)} point entity(s), format={cfg.map_format})"
        _log(f"[OK] {summary}")
        return ConvertResult(True, in_p, out_p, summary, warnings=warns + ser_warns)

    # 5. .map -> .map (reformat Valve-220 <-> Standard Q2 or re-sanitize!)
    if in_ext == ".map" and out_ext == ".map":
        # Reconstruct brushes & re-serialize via ExportSettings
        scale = float(cfg.scale if cfg.scale is not None else 1.0)
        scene = parse_map_file(in_p, gamedir=gd, default_tex_size=cfg.default_tex_size, scale=scale)
        # Convert reconstructed brushes back cleanly via MapDocument
        from .map_writer import MapDocument, PointEntity
        from .mesh_decompose import BrushFace, ConvexBrush
        from .uv_valve220 import solve_valve220_uv

        ws_props = dict(scene.entities[0].properties) if (scene.entities and scene.entities[0].classname == "worldspawn") else {}
        ws_props.update(_collect_worldspawn_overrides(cfg))
        doc = MapDocument(
            game=cfg.game,
            map_format=cfg.map_format,
            sky=ws_props.pop("sky", cfg.sky),
            message=ws_props.pop("message", cfg.map_message),
            worldspawn_kv={k: v for k, v in ws_props.items() if k not in ("classname", "Version")},
            wrap_skybox=cfg.wrap_skybox,
            skybox_pad=cfg.skybox_pad,
            add_default_spawn=cfg.add_default_spawn,
        )
        resolver = TextureResolver(gamedir=gd, default_size=cfg.default_tex_size)
        for ent in scene.entities:
            if not ent.brushes and ent.classname != "worldspawn":
                ox, oy, oz = [float(x) for x in ent.properties.get("origin", "0 0 0").split()[:3]]
                doc.point_entities.append(
                    PointEntity(ent.classname, (ox * scale, oy * scale, oz * scale), {k: v for k, v in ent.properties.items() if k not in ("classname", "origin")})
                )
                continue
            out_brushes: List[ConvexBrush] = []
            for br in ent.brushes:
                bfaces: List[BrushFace] = []
                for rf in br.faces:
                    if len(rf.verts) < 3:
                        continue
                    tsz = resolver.get_size(rf.texture)
                    uv = solve_valve220_uv(rf.verts, rf.uvs, tex_size=tsz, outward_normal=rf.normal)
                    bfaces.append(
                        BrushFace(
                            p1=rf.verts[0],
                            p2=rf.verts[2],
                            p3=rf.verts[1],
                            normal=rf.normal,
                            d=sum(rf.normal[k] * rf.verts[0][k] for k in range(3)),
                            texture=rf.texture,
                            uv=uv,
                            contents=rf.contents,
                            surface=rf.surface,
                            value=rf.value,
                        )
                    )
                if len(bfaces) >= 4:
                    out_brushes.append(ConvexBrush(faces=bfaces))
            if ent.classname == "worldspawn":
                doc.world_brushes.extend(out_brushes)
            elif out_brushes:
                doc.brush_entities.append((ent.classname, {k: v for k, v in ent.properties.items() if k != "classname"}, out_brushes))
        text, warns = serialize_map(doc)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text, encoding="utf-8", newline="\n")
        return ConvertResult(True, in_p, out_p, f"Converted {in_p.name} -> {out_p.name} (format={cfg.map_format})", warnings=warns)

    # 6. .map -> .bsp (compile with ericw-tools!)
    if in_ext == ".map" and out_ext == ".bsp":
        rep = compile_map_to_bsp(
            in_p,
            output_bsp=out_p,
            settings=CompileSettings(
                game=cfg.game,
                bsp_format=cfg.bsp_format,
                quality=cfg.compile_quality,
                gamedir=gd,
                tools_dir=cfg.ericw_tools_dir,
            ),
            log_cb=log_cb,
        )
        return ConvertResult(rep.ok, in_p, out_p, rep.summary(), logs=rep.logs)

    # 7. (.obj/.stl/.glb OR .blend) -> .bsp (2-stage: export .map -> compile .bsp!)
    if out_ext == ".bsp" and (in_ext in mesh_exts or in_ext == ".blend"):
        tmp_map = out_p.with_suffix(".map")
        stage1 = convert_file(in_p, tmp_map, cfg, log_cb=log_cb)
        if not stage1.ok:
            return ConvertResult(False, in_p, out_p, f"Stage 1 (.map export) failed: {stage1.summary}", warnings=stage1.warnings, logs=stage1.logs)
        stage2 = convert_file(tmp_map, out_p, cfg, log_cb=log_cb)
        return ConvertResult(
            stage2.ok,
            in_p,
            out_p,
            f"{stage1.summary} | {stage2.summary}",
            warnings=stage1.warnings + stage2.warnings,
            logs=stage1.logs + stage2.logs,
        )

    # 8. .blend -> .map OR .blend -> .obj
    if in_ext == ".blend" and out_ext in (".map", ".obj"):
        scale = float(cfg.scale if cfg.scale is not None else (32.0 if out_ext == ".map" else 1.0))
        payload = {
            "action": "blend_to_map" if out_ext == ".map" else "blend_to_obj",
            "output": str(out_p),
            "game": cfg.game,
            "map_format": cfg.map_format,
            "mode": cfg.brush_mode,
            "scale": scale,
            "snap": cfg.grid_snap,
            "thickness": cfg.shell_thickness,
            "terrain_pad": cfg.terrain_base_pad,
            "structural": cfg.structural,
            "texture": cfg.default_texture,
            "phong_angle": cfg.phong_angle,
            "use_uvs": cfg.use_uvs,
            "uv_scale": cfg.uv_fallback_scale,
            "sky": cfg.sky,
            "message": cfg.map_message,
            "minlight": cfg.minlight,
            "minlight_color": cfg.minlight_color,
            "wrap_skybox": cfg.wrap_skybox,
            "skybox_pad": cfg.skybox_pad,
            "add_spawn": cfg.add_default_spawn,
            "selected_only": cfg.selected_only,
            "export_lights": cfg.export_lights,
            "export_empties": cfg.export_empties,
            "keep_z_up": cfg.keep_z_up,
            "triangulate": cfg.triangulate,
        }
        ok, summary, logs = _run_blender_bridge(cfg.blender_exe, payload, blend_file=in_p, log_cb=log_cb)
        return ConvertResult(ok, in_p, out_p, summary, logs=logs)

    # 9. (.map OR .bsp OR .obj/.stl/.glb) -> .blend
    if out_ext == ".blend" and (in_ext in (".map", ".bsp") or in_ext in mesh_exts):
        default_scale = (1.0 / 32.0) if in_ext in (".map", ".bsp") else 1.0
        scale = float(cfg.scale if cfg.scale is not None else default_scale)
        payload = {
            "action": "import_to_blend",
            "input": str(in_p),
            "output": str(out_p),
            "gamedir": str(gd) if gd else "",
            "scale": scale,
            "default_tex_size": list(cfg.default_tex_size),
            "skip_nodraw": cfg.skip_nodraw,
            "skip_sky": cfg.skip_sky,
            "skip_clip": cfg.skip_clip,
            "skip_trigger": cfg.skip_trigger,
            "split_brushes": cfg.split_brushes,
            "pack_textures": cfg.copy_textures,
        }
        ok, summary, logs = _run_blender_bridge(cfg.blender_exe, payload, blend_file=None, log_cb=log_cb)
        return ConvertResult(ok, in_p, out_p, summary, logs=logs)

    return ConvertResult(False, in_p, out_p, f"Unsupported conversion: {in_ext} -> {out_ext}")
