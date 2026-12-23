"""Build full MapModelTools release artifacts:
  1. dist/mapmodeltools-blender-addon.zip          (Blender 3.6 - 4.3+ add-on / extension)
  2. dist/MapModelTools-v{VER}-win64-GUI.exe       (single-file Windows standalone GUI)
  3. dist/MapModelTools-v{VER}-win64-Suite.zip     (portable Windows folder with GUI + all CLI .exes + add-on ZIP)
  4. dist/SHA256SUMS.txt
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mapmodeltools import __version__ as VERSION  # noqa: E402
from tools.build_addon_zip import build_zip as build_addon_zip  # noqa: E402

DIST_DIR = REPO_ROOT / "dist"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _stage_clean_source_tree(dst_pkg: Path) -> None:
    """Copy clean mapmodeltools/*.py source files (no __pycache__) for PyInstaller headless Blender bridge."""
    src_pkg = REPO_ROOT / "mapmodeltools"
    for p in sorted(src_pkg.rglob("*")):
        if not p.is_file() or "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
            continue
        rel = p.relative_to(src_pkg)
        out = dst_pkg / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out)


def build_all() -> None:
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Blender Add-on / Extension ZIP
    addon_zip = build_addon_zip()

    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        src_stage = work / "src_stage"
        _stage_clean_source_tree(src_stage / "mapmodeltools")

        # Write tiny launcher entry scripts for PyInstaller
        entry_gui = work / "entry_gui.py"
        entry_gui.write_text("from mapmodeltools.gui import launch_gui\nraise SystemExit(launch_gui())\n", encoding="utf-8")

        cli_entries = {
            "mapmodeltools": "main",
            "obj2map": "main_obj2map",
            "blend2map": "main_blend2map",
            "map2obj": "main_map2obj",
            "bsp2obj": "main_bsp2obj",
            "bsp2map": "main_bsp2map",
        }
        entry_scripts: dict[str, Path] = {}
        for name, fn in cli_entries.items():
            sp = work / f"entry_{name}.py"
            sp.write_text(f"from mapmodeltools.cli import {fn}\nraise SystemExit({fn}())\n", encoding="utf-8")
            entry_scripts[name] = sp

        # 2. Single-file standalone Windows GUI EXE
        gui_name = f"MapModelTools-v{VERSION}-win64-GUI"
        print(f"=== Building {gui_name}.exe ===")
        subprocess.run(
            [
                sys.executable, "-m", "PyInstaller",
                "--noconfirm", "--clean",
                "--onefile", "--windowed",
                "--name", gui_name,
                "--paths", str(REPO_ROOT),
                "--add-data", f"{src_stage / 'mapmodeltools'};mapmodeltools_src/mapmodeltools",
                "--distpath", str(DIST_DIR),
                "--workpath", str(work / "build_onefile"),
                "--specpath", str(work / "spec_onefile"),
                str(entry_gui),
            ],
            check=True,
        )
        gui_exe = DIST_DIR / f"{gui_name}.exe"
        assert gui_exe.is_file(), f"Missing {gui_exe}"

        # 3. Multi-EXE shared-runtime Windows Suite (--onedir via .spec COLLECT -> tiny ZIP!)
        suite_spec = work / "suite.spec"
        spec_lines = [
            "# -*- mode: python ; coding: utf-8 -*-",
            f"repo_root = {str(REPO_ROOT)!r}",
            f"src_datas = [({str(src_stage / 'mapmodeltools')!r}, 'mapmodeltools_src/mapmodeltools')]",
            f"a_gui = Analysis([{str(entry_gui)!r}], pathex=[repo_root], datas=src_datas, hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.filedialog', 'tkinter.messagebox', 'tkinter.scrolledtext'])",
            "pyz_gui = PYZ(a_gui.pure)",
            "exe_gui = EXE(pyz_gui, a_gui.scripts, [], exclude_binaries=True, name='MapModelTools-GUI', console=False)",
            "collect_items = [exe_gui, a_gui.binaries, a_gui.datas]",
        ]
        for name, sp in entry_scripts.items():
            spec_lines.extend([
                f"a_{name} = Analysis([{str(sp)!r}], pathex=[repo_root], datas=src_datas)",
                f"pyz_{name} = PYZ(a_{name}.pure)",
                f"exe_{name} = EXE(pyz_{name}, a_{name}.scripts, [], exclude_binaries=True, name={name!r}, console=True)",
                f"collect_items.extend([exe_{name}, a_{name}.binaries, a_{name}.datas])",
            ])
        suite_folder_name = f"MapModelTools-v{VERSION}-win64-Suite"
        spec_lines.append(f"coll = COLLECT(*collect_items, strip=False, upx=False, name={suite_folder_name!r})")
        suite_spec.write_text("\n".join(spec_lines) + "\n", encoding="utf-8")

        print(f"=== Building {suite_folder_name}.zip ===")
        subprocess.run(
            [
                sys.executable, "-m", "PyInstaller",
                "--noconfirm", "--clean",
                "--distpath", str(work / "dist_suite"),
                "--workpath", str(work / "build_suite"),
                str(suite_spec),
            ],
            check=True,
        )

        suite_dir = work / "dist_suite" / suite_folder_name
        shutil.copy2(addon_zip, suite_dir / addon_zip.name)
        shutil.copy2(REPO_ROOT / "INSTALL.md", suite_dir / "INSTALL.txt")
        shutil.copy2(REPO_ROOT / "README.md", suite_dir / "README.md")
        shutil.copy2(REPO_ROOT / "LICENSE", suite_dir / "LICENSE")

        suite_zip = DIST_DIR / f"{suite_folder_name}.zip"
        with zipfile.ZipFile(suite_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for p in sorted(suite_dir.rglob("*")):
                if p.is_file():
                    zf.write(p, f"{suite_folder_name}/{p.relative_to(suite_dir).as_posix()}")
        with zipfile.ZipFile(suite_zip, "r") as zf:
            assert zf.testzip() is None

    # 4. Copy user-friendly INSTALL.txt to dist & generate SHA256SUMS.txt
    install_txt = DIST_DIR / "INSTALL.txt"
    shutil.copy2(REPO_ROOT / "INSTALL.md", install_txt)

    artifacts = [addon_zip, gui_exe, suite_zip, install_txt]
    sums_lines = [f"{_sha256(a)}  {a.name}" for a in artifacts]
    sums_path = DIST_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(sums_lines) + "\n", encoding="utf-8", newline="\n")

    print("\n=== RELEASE ARTIFACTS READY ===")
    for a in [*artifacts, sums_path]:
        print(f"  {a.name:44s} {a.stat().st_size / (1024 * 1024):6.2f} MiB")


if __name__ == "__main__":
    build_all()
