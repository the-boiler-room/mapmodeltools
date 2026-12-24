"""ericw-tools 2.0 (qbsp / vis / light) discovery and .map -> .bsp compiler bridge."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple


@dataclass
class CompileSettings:
    game: str = "kingpin"              # "kingpin" | "quake2"
    bsp_format: str = "ibsp"           # "ibsp" (vanilla v38) | "qbsp" (KPX extended -qbism)
    quality: str = "fast"              # "qbsp_only" | "fast" | "extra4"
    gamedir: Optional[Path] = None
    tools_dir: Optional[Path] = None
    leaktest: bool = True
    subdivide: int = 240
    addmin: bool = True


@dataclass
class CompileReport:
    ok: bool
    bsp_path: Path
    leaked: bool = False
    logs: List[str] = field(default_factory=list)
    error: str = ""

    def summary(self) -> str:
        if self.ok:
            sz = self.bsp_path.stat().st_size if self.bsp_path.is_file() else 0
            return f"Compiled {self.bsp_path.name} ({sz:,} B)"
        if self.leaked:
            return f"Compile failed: MAP LEAKED (check {self.bsp_path.with_suffix('.pts').name})"
        return f"Compile failed: {self.error}"


def find_ericw_tools(explicit_dir: Optional[Path] = None) -> Dict[str, Optional[Path]]:
    """Locate qbsp, vis, and light executables from explicit folder, env, or PATH."""
    search_dirs: List[Path] = []
    if explicit_dir:
        search_dirs.append(Path(explicit_dir))
    env_dir = os.getenv("ERICW_TOOLS_DIR")
    if env_dir:
        search_dirs.append(Path(env_dir))

    out: Dict[str, Optional[Path]] = {"qbsp": None, "vis": None, "light": None, "bsputil": None}
    for name in ("qbsp", "vis", "light", "bsputil"):
        found: Optional[Path] = None
        for d in search_dirs:
            for cand in (d / f"{name}.exe", d / name):
                if cand.is_file():
                    found = cand
                    break
            if found:
                break
        if found is None:
            on_path = shutil.which(name) or shutil.which(f"{name}.exe")
            if on_path:
                found = Path(on_path)
        out[name] = found
    return out


def patch_bsp_entities(
    bsp_path: Path,
    entity_lump_text: str,
    *,
    tools_dir: Optional[Path] = None,
) -> CompileReport:
    """Fast (< 0.5s) entity-only BSP update via ericw-tools `bsputil --replace-entities`."""
    bsp_p = Path(bsp_path).resolve()
    if not bsp_p.is_file():
        return CompileReport(ok=False, bsp_path=bsp_p, error=f"BSP not found: {bsp_p}")
    tools = find_ericw_tools(tools_dir)
    if tools.get("bsputil") is None:
        return CompileReport(ok=False, bsp_path=bsp_p, error="Could not find bsputil (ericw-tools 2.0).")
    ent_p = bsp_p.with_suffix(".ent")
    ent_p.write_text(entity_lump_text, encoding="utf-8", newline="\n")
    cmd = [str(tools["bsputil"]), "--replace-entities", str(ent_p), str(bsp_p)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    combined = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip().splitlines()
    if proc.returncode != 0:
        return CompileReport(ok=False, bsp_path=bsp_p, logs=combined, error=f"bsputil exited with code {proc.returncode}")
    return CompileReport(ok=True, bsp_path=bsp_p, logs=combined)


def compile_map_to_bsp(
    map_path: Path,
    output_bsp: Optional[Path] = None,
    settings: Optional[CompileSettings] = None,
    *,
    log_cb: Optional[Callable[[str], None]] = None,
) -> CompileReport:
    """Compile a .map file into a Kingpin / Quake 2 .bsp using ericw-tools 2.0."""
    cfg = settings or CompileSettings()
    map_p = Path(map_path).resolve()
    target_bsp = Path(output_bsp).resolve() if output_bsp else map_p.with_suffix(".bsp")
    work_bsp = map_p.with_suffix(".bsp")

    tools = find_ericw_tools(cfg.tools_dir)
    if tools["qbsp"] is None:
        return CompileReport(
            ok=False,
            bsp_path=target_bsp,
            error="Could not find qbsp (ericw-tools 2.0). Add ericw-tools to PATH or set Tools Folder.",
        )

    logs: List[str] = []

    def _emit(line: str) -> None:
        logs.append(line)
        if log_cb is not None:
            log_cb(line)

    common_paths: List[str] = ["-defaultpaths", "0", "-nocolor"]
    if cfg.gamedir:
        gd = Path(cfg.gamedir).resolve()
        # Normalize to main/ or baseq2/ if user pointed at game root
        if (gd / "main").is_dir():
            gd = gd / "main"
        elif (gd / "baseq2").is_dir():
            gd = gd / "baseq2"
        common_paths.extend(["-gamedir", str(gd), "-path", str(gd), "-filepriority", "loose"])

    def _run_step(label: str, cmd: List[str]) -> Tuple[int, str]:
        _emit(f"--- {label} ---")
        _emit("CMD: " + " ".join(cmd))
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
        combined = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        for ln in combined.splitlines():
            s = ln.rstrip()
            if s:
                _emit(s)
        return proc.returncode, combined

    # 1. qbsp
    qbsp_cmd = [str(tools["qbsp"]), *common_paths]
    if cfg.leaktest:
        qbsp_cmd.append("-leaktest")
    if (cfg.bsp_format or "ibsp").lower() == "qbsp":
        qbsp_cmd.append("-qbism")
    else:
        qbsp_cmd.extend(["-q2bsp", "-noallowupgrade"])
    if cfg.subdivide > 0:
        qbsp_cmd.extend(["-subdivide", str(int(cfg.subdivide))])
    qbsp_cmd.append(str(map_p))

    rc, out_txt = _run_step("qbsp", qbsp_cmd)
    if rc != 0:
        leaked = "leak" in out_txt.lower()
        return CompileReport(ok=False, bsp_path=target_bsp, leaked=leaked, logs=logs, error=f"qbsp exited with code {rc}")

    # 2. vis
    quality = (cfg.quality or "fast").lower()
    if quality != "qbsp_only" and tools["vis"] is not None:
        vis_cmd = [str(tools["vis"]), "-defaultpaths", "0", "-nostate", "-nocolor"]
        if quality == "fast":
            vis_cmd.append("-fast")
        vis_cmd.append(str(work_bsp))
        rc, _ = _run_step("vis", vis_cmd)
        if rc != 0:
            return CompileReport(ok=False, bsp_path=target_bsp, logs=logs, error=f"vis exited with code {rc}")

    # 3. light
    if quality != "qbsp_only" and tools["light"] is not None:
        light_cmd = [str(tools["light"]), *common_paths, "-emissivequality", "low", "-gate", "0.01"]
        if cfg.addmin:
            light_cmd.append("-addmin")
        if quality == "extra4":
            light_cmd.append("-extra4")
        light_cmd.append(str(work_bsp))
        rc, _ = _run_step("light", light_cmd)
        if rc != 0:
            return CompileReport(ok=False, bsp_path=target_bsp, logs=logs, error=f"light exited with code {rc}")

    if not work_bsp.is_file():
        return CompileReport(ok=False, bsp_path=target_bsp, logs=logs, error=f"Expected BSP was not created: {work_bsp}")

    if target_bsp != work_bsp:
        target_bsp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(work_bsp, target_bsp)
        _emit(f"[OK] Copied compiled BSP -> {target_bsp}")

    return CompileReport(ok=True, bsp_path=target_bsp, logs=logs)
