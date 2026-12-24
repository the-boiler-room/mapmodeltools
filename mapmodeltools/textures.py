"""Pure-Python texture resolver supporting loose files AND Quake 2 / Kingpin .pak archives + .wal decoding."""
from __future__ import annotations

import hashlib
import shutil
import struct
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


def read_image_dimensions_from_bytes(data: bytes, ext: str) -> Optional[Tuple[int, int]]:
    ext = ext.lower()
    if ext == ".tga" and len(data) >= 18:
        w, h = struct.unpack_from("<HH", data, 12)
        if w > 0 and h > 0:
            return (int(w), int(h))
    elif ext == ".wal" and len(data) >= 40:
        w, h = struct.unpack_from("<II", data, 32)
        if w > 0 and h > 0:
            return (int(w), int(h))
    elif ext == ".png" and len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack_from(">II", data, 16)
        if w > 0 and h > 0:
            return (int(w), int(h))
    elif ext == ".pcx" and len(data) >= 12 and data[0] == 0x0A:
        xmin, ymin, xmax, ymax = struct.unpack_from("<HHHH", data, 4)
        w, h = (xmax - xmin) + 1, (ymax - ymin) + 1
        if w > 0 and h > 0:
            return (int(w), int(h))
    elif ext in (".jpg", ".jpeg") and len(data) >= 4 and data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                h, w = struct.unpack_from(">HH", data, i + 5)
                if w > 0 and h > 0:
                    return (int(w), int(h))
                break
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                i += 2
                continue
            seg_len = struct.unpack_from(">H", data, i + 2)[0]
            if seg_len < 2:
                break
            i += 2 + seg_len
    return None


def read_image_dimensions(path: Path) -> Optional[Tuple[int, int]]:
    """Read (width, height) directly from .tga, .wal, .png, .pcx, or .jpg headers with zero external deps."""
    if not path.is_file():
        return None
    try:
        with path.open("rb") as f:
            data = f.read(65536 if path.suffix.lower() in (".jpg", ".jpeg") else 64)
        return read_image_dimensions_from_bytes(data, path.suffix.lower())
    except OSError:
        return None


def _default_q2_palette() -> bytes:
    """Fallback grayscale+warm 256-color RGB palette when pics/colormap.pcx isn't available."""
    out = bytearray(768)
    for i in range(256):
        out[i * 3 : i * 3 + 3] = bytes((i, i, i))
    return bytes(out)


def _read_pcx_palette(data: bytes) -> Optional[bytes]:
    if len(data) >= 769 and data[-769] == 0x0C:
        return data[-768:]
    return None


def wal_bytes_to_tga_bytes(wal_data: bytes, palette_rgb: Optional[bytes] = None) -> Optional[bytes]:
    """Decode Quake 2 / Kingpin 8-bit indexed .wal mip0 into a standard 24-bit top-down TGA."""
    if len(wal_data) < 100:
        return None
    w, h = struct.unpack_from("<II", wal_data, 32)
    off0 = struct.unpack_from("<I", wal_data, 40)[0]
    if w == 0 or h == 0 or w > 4096 or h > 4096 or off0 + w * h > len(wal_data):
        return None
    pal = palette_rgb if (palette_rgb and len(palette_rgb) == 768) else _default_q2_palette()
    # Uncompressed 24-bit BGR TGA, origin top-left (descriptor 0x20)
    hdr = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0, w, h, 24, 0x20)
    pixels = wal_data[off0 : off0 + w * h]
    bgr = bytearray(w * h * 3)
    for idx, pi in enumerate(pixels):
        p3 = pi * 3
        o3 = idx * 3
        bgr[o3] = pal[p3 + 2]
        bgr[o3 + 1] = pal[p3 + 1]
        bgr[o3 + 2] = pal[p3]
    return hdr + bytes(bgr)


class _PakArchive:
    """Read-only Quake / Quake 2 / Kingpin PACK archive reader."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.entries: Dict[str, Tuple[int, int]] = {}
        try:
            with path.open("rb") as f:
                hdr = f.read(12)
                if len(hdr) < 12 or hdr[:4] != b"PACK":
                    return
                dir_off, dir_len = struct.unpack_from("<II", hdr, 4)
                f.seek(dir_off)
                raw = f.read(dir_len)
                for off in range(0, len(raw) - 63, 64):
                    name_b, f_off, f_len = struct.unpack_from("<56sII", raw, off)
                    name = name_b.split(b"\x00", 1)[0].decode("latin-1", errors="replace").replace("\\", "/").lower().lstrip("/")
                    if name and f_len > 0:
                        self.entries[name] = (f_off, f_len)
        except OSError:
            pass

    def read_bytes(self, rel_path: str, max_bytes: Optional[int] = None) -> Optional[bytes]:
        rec = self.entries.get(rel_path.lower())
        if rec is None:
            return None
        off, length = rec
        to_read = min(length, max_bytes) if max_bytes is not None else length
        try:
            with self.path.open("rb") as f:
                f.seek(off)
                return f.read(to_read)
        except OSError:
            return None


def auto_detect_gamedir(source_file: Optional[Path]) -> Optional[Path]:
    """Walk parent directories of a .map/.bsp file looking for a Kingpin/Q2 main/ or textures/ root."""
    if source_file is None:
        return None
    cur = source_file.resolve().parent
    for _ in range(5):
        if (cur / "textures").is_dir() or (cur / "pak0.pak").is_file():
            return cur
        if (cur / "main" / "textures").is_dir() or (cur / "main" / "pak0.pak").is_file():
            return cur / "main"
        if (cur / "baseq2" / "textures").is_dir() or (cur / "baseq2" / "pak0.pak").is_file():
            return cur / "baseq2"
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


class TextureResolver:
    """Resolve Kingpin/Quake 2 textures across loose folders AND pak*.pak archives."""

    SEARCH_EXTS: Sequence[str] = (".tga", ".png", ".jpg", ".jpeg", ".wal", ".pcx")
    BLENDER_NATIVE_EXTS = {".tga", ".png", ".jpg", ".jpeg", ".bmp"}

    def __init__(
        self,
        gamedir: Optional[Path] = None,
        *,
        default_size: Tuple[int, int] = (256, 256),
        extract_cache_dir: Optional[Path] = None,
    ) -> None:
        self.default_size = (max(1, int(default_size[0])), max(1, int(default_size[1])))
        self.gamedir = Path(gamedir) if gamedir else None
        self.roots: List[Path] = []
        self.paks: List[_PakArchive] = []
        self._palette_rgb: Optional[bytes] = None
        self._cache_dir = Path(extract_cache_dir) if extract_cache_dir else None

        if self.gamedir is not None:
            gd = self.gamedir
            # Loose texture directories (priority order)
            for cand in (gd / "main" / "textures", gd / "baseq2" / "textures", gd / "textures", gd):
                if cand.is_dir() and cand not in self.roots:
                    self.roots.append(cand)
            # PAK archives (highest pak number wins, matching Quake 2/Kingpin virtual FS!)
            pak_dirs = [d for d in (gd / "main", gd / "baseq2", gd, gd.parent) if d.is_dir()]
            seen_paks: set[Path] = set()
            for pd in pak_dirs:
                for pf in sorted(pd.glob("pak*.pak"), key=lambda p: p.name.lower(), reverse=True):
                    rp = pf.resolve()
                    if rp not in seen_paks:
                        seen_paks.add(rp)
                        self.paks.append(_PakArchive(rp))

        self._path_cache: Dict[str, Optional[Path]] = {}
        self._size_cache: Dict[str, Tuple[int, int]] = {}
        self._display_cache: Dict[str, Optional[Path]] = {}

    @staticmethod
    def _norm_key(texture_name: str) -> str:
        key = (texture_name or "").strip().replace("\\", "/").lower().lstrip("/")
        if key.startswith("textures/"):
            key = key[len("textures/") :]
        return key

    def _get_palette(self) -> Optional[bytes]:
        if self._palette_rgb is not None:
            return self._palette_rgb
        # Look for pics/colormap.pcx in gamedir or paks
        if self.gamedir:
            for cand in (
                self.gamedir / "pics" / "colormap.pcx",
                self.gamedir / "main" / "pics" / "colormap.pcx",
                self.gamedir / "baseq2" / "pics" / "colormap.pcx",
            ):
                if cand.is_file():
                    pal = _read_pcx_palette(cand.read_bytes())
                    if pal:
                        self._palette_rgb = pal
                        return pal
        for pak in self.paks:
            raw = pak.read_bytes("pics/colormap.pcx")
            if raw:
                pal = _read_pcx_palette(raw)
                if pal:
                    self._palette_rgb = pal
                    return pal
        return None

    def find_file(self, texture_name: str) -> Optional[Path]:
        """Find a loose texture file on disk (returns None if only in .pak or missing)."""
        key = self._norm_key(texture_name)
        if key in self._path_cache:
            return self._path_cache[key]
        found: Optional[Path] = None
        if key and self.roots:
            for root in self.roots:
                base = root / key
                if base.is_file():
                    found = base
                    break
                for ext in self.SEARCH_EXTS:
                    cand = root / f"{key}{ext}"
                    if cand.is_file():
                        found = cand
                        break
                if found is not None:
                    break
        self._path_cache[key] = found
        return found

    def _find_in_paks(self, key: str) -> Optional[Tuple[_PakArchive, str, str]]:
        if not key or not self.paks:
            return None
        for pak in self.paks:
            for ext in self.SEARCH_EXTS:
                rel = f"textures/{key}{ext}" if not key.endswith(ext) else f"textures/{key}"
                if rel in pak.entries:
                    return (pak, rel, ext)
        return None

    def get_size(self, texture_name: str) -> Tuple[int, int]:
        """Return exact (width, height) from loose texture OR pak*.pak archive, else default_size."""
        key = self._norm_key(texture_name)
        if key in self._size_cache:
            return self._size_cache[key]

        dims: Optional[Tuple[int, int]] = None
        fp = self.find_file(key)
        if fp is not None:
            dims = read_image_dimensions(fp)
        else:
            pak_hit = self._find_in_paks(key)
            if pak_hit is not None:
                pak, rel, ext = pak_hit
                hdr = pak.read_bytes(rel, max_bytes=65536 if ext in (".jpg", ".jpeg") else 64)
                if hdr:
                    dims = read_image_dimensions_from_bytes(hdr, ext)

        out = dims if dims is not None else self.default_size
        self._size_cache[key] = out
        return out

    def _ensure_cache_dir(self) -> Path:
        if self._cache_dir is None:
            tag = hashlib.md5(str(self.gamedir or "default").encode("utf-8")).hexdigest()[:10]
            self._cache_dir = Path(tempfile.gettempdir()) / f"mapmodeltools_texcache_{tag}"
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        return self._cache_dir

    def get_displayable_image(self, texture_name: str) -> Optional[Path]:
        """Return a Blender/OBJ-readable image file (.tga/.png/.jpg), extracting from .pak or decoding .wal if needed."""
        key = self._norm_key(texture_name)
        if key in self._display_cache:
            return self._display_cache[key]

        out: Optional[Path] = None
        fp = self.find_file(key)
        if fp is not None:
            if fp.suffix.lower() in self.BLENDER_NATIVE_EXTS:
                out = fp
            elif fp.suffix.lower() == ".wal":
                tga_bytes = wal_bytes_to_tga_bytes(fp.read_bytes(), self._get_palette())
                if tga_bytes:
                    dst = self._ensure_cache_dir() / f"{key}.tga"
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(tga_bytes)
                    out = dst
        else:
            pak_hit = self._find_in_paks(key)
            if pak_hit is not None:
                pak, rel, ext = pak_hit
                raw = pak.read_bytes(rel)
                if raw:
                    if ext in self.BLENDER_NATIVE_EXTS:
                        dst = self._ensure_cache_dir() / f"{key}{ext}"
                        dst.parent.mkdir(parents=True, exist_ok=True)
                        dst.write_bytes(raw)
                        out = dst
                    elif ext == ".wal":
                        tga_bytes = wal_bytes_to_tga_bytes(raw, self._get_palette())
                        if tga_bytes:
                            dst = self._ensure_cache_dir() / f"{key}.tga"
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            dst.write_bytes(tga_bytes)
                            out = dst

        self._display_cache[key] = out
        return out

    def list_available_textures(self, query: str = "", limit: int = 500) -> List[str]:
        """List normalized lowercase texture names across loose textures/ folders and pak*.pak archives."""
        q = (query or "").strip().lower()
        found: set[str] = set()
        exts = set(self.SEARCH_EXTS)

        for root in self.roots:
            if not root.is_dir():
                continue
            try:
                for fp in root.rglob("*"):
                    if not fp.is_file():
                        continue
                    if fp.suffix.lower() not in exts:
                        continue
                    rel = fp.relative_to(root).as_posix().lower()
                    stem = rel[: -len(fp.suffix)]
                    if stem.endswith("_n"):
                        continue
                    if not q or q in stem:
                        found.add(stem)
            except OSError:
                continue

        for pak in self.paks:
            for rel in pak.entries:
                if not rel.startswith("textures/"):
                    continue
                sub = rel[len("textures/") :]
                dot = sub.rfind(".")
                if dot <= 0:
                    continue
                ext = sub[dot:].lower()
                if ext not in exts:
                    continue
                stem = sub[:dot].lower()
                if stem.endswith("_n"):
                    continue
                if not q or q in stem:
                    found.add(stem)

        return sorted(found)[: max(1, int(limit))]

    def copy_textures_to(self, texture_names: Sequence[str], dest_textures_root: Path) -> Dict[str, Path]:
        """Copy/extract referenced textures into a portable output textures/ folder (returns name -> dest Path)."""
        copied: Dict[str, Path] = {}
        dest_textures_root.mkdir(parents=True, exist_ok=True)
        for tname in sorted({self._norm_key(t) for t in texture_names if t}):
            src = self.get_displayable_image(tname)
            if src is None or not src.is_file():
                continue
            dst = dest_textures_root / f"{tname}{src.suffix.lower()}"
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            copied[tname] = dst
        return copied
