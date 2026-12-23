"""Build ready-to-install Blender add-on / extension ZIP (`dist/mapmodeltools-blender-addon.zip`).

Works with BOTH:
  - Blender 4.2+ (Edit -> Preferences -> Get Extensions -> Install from Disk...)
  - Blender 3.6 - 4.1 (Edit -> Preferences -> Add-ons -> Install...)
"""
from __future__ import annotations

import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = REPO_ROOT / "mapmodeltools"
OUT_ZIP = REPO_ROOT / "dist" / "mapmodeltools-blender-addon.zip"


def build_zip() -> Path:
    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for p in sorted(PKG_DIR.rglob("*")):
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix in (".pyc", ".pyo"):
                continue
            arc = p.relative_to(REPO_ROOT).as_posix()
            zf.write(p, arc)
            count += 1
        zf.write(REPO_ROOT / "LICENSE", "mapmodeltools/LICENSE")
        count += 1

    with zipfile.ZipFile(OUT_ZIP, "r") as zf:
        bad = zf.testzip()
        assert bad is None, f"Corrupt ZIP entry: {bad}"
    print(f"[OK] Built {OUT_ZIP} ({count} files, {OUT_ZIP.stat().st_size:,} B)")
    return OUT_ZIP


if __name__ == "__main__":
    build_zip()
