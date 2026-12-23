"""Standalone zero-Blender mesh loaders (.obj/.mtl, .stl ASCII & binary, .glb/.gltf 2.0)."""
from __future__ import annotations

import base64
import json
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .flags import CONTENTS_DETAIL, sanitize_texture_name
from .math3d import Vec2, Vec3, vscale
from .mesh_decompose import MaterialSpec, MeshObject


def _parse_mtl(mtl_path: Path) -> Dict[str, Tuple[str, Tuple[int, int]]]:
    """Parse Wavefront .mtl material -> (sanitized texture path, (w, h)) map."""
    out: Dict[str, Tuple[str, Tuple[int, int]]] = {}
    if not mtl_path.is_file():
        return out
    cur_name: Optional[str] = None
    for raw in mtl_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        tag, rest = parts[0].lower(), parts[1].strip()
        if tag == "newmtl":
            cur_name = rest
            out.setdefault(cur_name, (sanitize_texture_name(cur_name), (256, 256)))
        elif tag == "map_kd" and cur_name is not None:
            # Strip optional MTL flags (-o, -s, etc.) and take filename
            tokens = rest.split()
            tex_file = tokens[-1] if tokens else rest
            out[cur_name] = (sanitize_texture_name(tex_file), (256, 256))
    return out


def load_obj(
    path: Path,
    *,
    scale: float = 1.0,
    y_up_to_z_up: bool = True,
    default_texture: str = "common/0_default",
    default_tex_size: Tuple[int, int] = (256, 256),
) -> List[MeshObject]:
    """Load a Wavefront .obj file (preserving objects/groups, materials, smooth shading & UVs)."""
    verts: List[Vec3] = []
    uvs: List[Vec2] = []
    mtl_map: Dict[str, Tuple[str, Tuple[int, int]]] = {}

    obj_data: Dict[str, Dict] = {}
    cur_obj = path.stem
    cur_mat = default_texture
    cur_smooth = False

    def _get_bucket(name: str) -> Dict:
        b = obj_data.get(name)
        if b is None:
            b = {"faces": [], "uvs": [], "mat_idx": [], "smooth": [], "mats": {}, "mat_list": []}
            obj_data[name] = b
        return b

    def _mat_index(bucket: Dict, mat_name: str) -> int:
        idx = bucket["mats"].get(mat_name)
        if idx is not None:
            return idx
        tex, tsz = mtl_map.get(mat_name, (sanitize_texture_name(mat_name, default_texture), default_tex_size))
        idx = len(bucket["mat_list"])
        bucket["mats"][mat_name] = idx
        bucket["mat_list"].append(MaterialSpec(name=mat_name, texture=tex, tex_size=tsz, contents=CONTENTS_DETAIL))
        return idx

    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        tag = parts[0]
        if tag == "mtllib" and len(parts) >= 2:
            mtl_file = path.parent / " ".join(parts[1:])
            mtl_map.update(_parse_mtl(mtl_file))
        elif tag == "v" and len(parts) >= 4:
            x, y, z = float(parts[1]) * scale, float(parts[2]) * scale, float(parts[3]) * scale
            if y_up_to_z_up:
                # Standard OBJ Y-up (-Z forward) -> Quake/Blender Z-up (+Y forward)
                verts.append((x, -z, y))
            else:
                verts.append((x, y, z))
        elif tag == "vt" and len(parts) >= 3:
            uvs.append((float(parts[1]), float(parts[2])))
        elif tag in ("o", "g") and len(parts) >= 2:
            cur_obj = " ".join(parts[1:]).strip() or path.stem
        elif tag == "usemtl" and len(parts) >= 2:
            cur_mat = " ".join(parts[1:]).strip() or default_texture
        elif tag == "s" and len(parts) >= 2:
            cur_smooth = parts[1].lower() not in ("0", "off")
        elif tag == "f" and len(parts) >= 4:
            bucket = _get_bucket(cur_obj)
            f_v: List[int] = []
            f_uv: List[Vec2] = []
            has_all_uv = True
            for tok in parts[1:]:
                segs = tok.split("/")
                vi = int(segs[0])
                vi = vi - 1 if vi > 0 else len(verts) + vi
                f_v.append(vi)
                if len(segs) >= 2 and segs[1]:
                    ti = int(segs[1])
                    ti = ti - 1 if ti > 0 else len(uvs) + ti
                    if 0 <= ti < len(uvs):
                        f_uv.append(uvs[ti])
                    else:
                        has_all_uv = False
                else:
                    has_all_uv = False
            if len(f_v) >= 3:
                bucket["faces"].append(f_v)
                bucket["uvs"].append(f_uv if has_all_uv else None)
                bucket["mat_idx"].append(_mat_index(bucket, cur_mat))
                bucket["smooth"].append(cur_smooth)

    meshes: List[MeshObject] = []
    for name, b in obj_data.items():
        if not b["faces"]:
            continue
        # Remap vertices to compact per-object array
        used_map: Dict[int, int] = {}
        local_v: List[Vec3] = []
        local_f: List[List[int]] = []
        for f in b["faces"]:
            lf = []
            for gi in f:
                if gi < 0 or gi >= len(verts):
                    continue
                li = used_map.get(gi)
                if li is None:
                    li = len(local_v)
                    used_map[gi] = li
                    local_v.append(verts[gi])
                lf.append(li)
            if len(lf) >= 3:
                local_f.append(lf)
        if local_f:
            meshes.append(
                MeshObject(
                    name=name,
                    verts=local_v,
                    faces=local_f,
                    face_uvs=b["uvs"],
                    face_mat_indices=b["mat_idx"],
                    face_smooth=b["smooth"],
                    materials=b["mat_list"] or [MaterialSpec("default", sanitize_texture_name(default_texture), default_tex_size)],
                )
            )
    return meshes


def load_stl(
    path: Path,
    *,
    scale: float = 1.0,
    default_texture: str = "common/0_default",
) -> List[MeshObject]:
    """Load binary or ASCII STL file as a MeshObject."""
    raw = path.read_bytes()
    verts: List[Vec3] = []
    faces: List[List[int]] = []

    is_binary = False
    if len(raw) >= 84:
        tri_count = struct.unpack_from("<I", raw, 80)[0]
        if 84 + tri_count * 50 == len(raw):
            is_binary = True

    if is_binary:
        tri_count = struct.unpack_from("<I", raw, 80)[0]
        off = 84
        for _ in range(tri_count):
            # 3 normal floats + 9 vertex floats + 2-byte attr
            vals = struct.unpack_from("<12fH", raw, off)
            off += 50
            base = len(verts)
            verts.append((vals[3] * scale, vals[4] * scale, vals[5] * scale))
            verts.append((vals[6] * scale, vals[7] * scale, vals[8] * scale))
            verts.append((vals[9] * scale, vals[10] * scale, vals[11] * scale))
            faces.append([base, base + 1, base + 2])
    else:
        cur_tri: List[Vec3] = []
        for line in raw.decode("utf-8", errors="replace").splitlines():
            s = line.strip()
            if s.lower().startswith("vertex "):
                parts = s.split()
                if len(parts) >= 4:
                    cur_tri.append((float(parts[1]) * scale, float(parts[2]) * scale, float(parts[3]) * scale))
                    if len(cur_tri) == 3:
                        base = len(verts)
                        verts.extend(cur_tri)
                        faces.append([base, base + 1, base + 2])
                        cur_tri = []

    if not faces:
        return []
    return [
        MeshObject(
            name=path.stem,
            verts=verts,
            faces=faces,
            materials=[MaterialSpec("default", sanitize_texture_name(default_texture), (256, 256), contents=CONTENTS_DETAIL)],
            use_uvs=False,
        )
    ]


def _read_gltf_accessor(gltf: dict, buffers: List[bytes], acc_idx: int) -> List[Tuple[float, ...]]:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    buf = buffers[bv.get("buffer", 0)]
    comp_map = {5120: ("b", 1), 5121: ("B", 1), 5122: ("h", 2), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
    type_counts = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    fmt_c, sz_c = comp_map[acc["componentType"]]
    n_comp = type_counts[acc["type"]]
    count = int(acc["count"])
    stride = int(bv.get("byteStride") or (sz_c * n_comp))
    base_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    struct_fmt = "<" + fmt_c * n_comp
    out: List[Tuple[float, ...]] = []
    for i in range(count):
        out.append(struct.unpack_from(struct_fmt, buf, base_off + i * stride))
    return out


def load_gltf(
    path: Path,
    *,
    scale: float = 1.0,
    y_up_to_z_up: bool = True,
    default_texture: str = "common/0_default",
    default_tex_size: Tuple[int, int] = (256, 256),
) -> List[MeshObject]:
    """Load glTF 2.0 (.glb binary or .gltf JSON) preserving meshes, material names, and TEXCOORD_0 UVs."""
    ext = path.suffix.lower()
    buffers: List[bytes] = []
    if ext == ".glb":
        data = path.read_bytes()
        magic, _ver, _length = struct.unpack_from("<4sII", data, 0)
        if magic != b"glTF":
            raise ValueError(f"Invalid GLB header in {path}")
        off = 12
        gltf = {}
        while off + 8 <= len(data):
            clen, ctype = struct.unpack_from("<II", data, off)
            chunk = data[off + 8 : off + 8 + clen]
            off += 8 + clen
            if ctype == 0x4E4F534A:  # JSON
                gltf = json.loads(chunk.decode("utf-8"))
            elif ctype == 0x004E4942:  # BIN
                buffers.append(chunk)
    else:
        gltf = json.loads(path.read_text(encoding="utf-8"))
        for bdef in gltf.get("buffers", []):
            uri = str(bdef.get("uri") or "")
            if uri.startswith("data:"):
                _, b64 = uri.split(",", 1)
                buffers.append(base64.b64decode(b64))
            elif uri:
                buffers.append((path.parent / uri).read_bytes())

    gltf_mats = gltf.get("materials", [])
    meshes_out: List[MeshObject] = []

    for mi, mdef in enumerate(gltf.get("meshes", [])):
        mname = str(mdef.get("name") or f"{path.stem}_{mi}")
        all_verts: List[Vec3] = []
        all_faces: List[List[int]] = []
        all_uvs: List[Optional[List[Vec2]]] = []
        all_mat_idx: List[int] = []
        mat_specs: List[MaterialSpec] = []
        mat_map: Dict[int, int] = {}

        for prim in mdef.get("primitives", []):
            if prim.get("mode", 4) != 4:  # TRIANGLES only
                continue
            attrs = prim.get("attributes", {})
            if "POSITION" not in attrs:
                continue
            raw_pos = _read_gltf_accessor(gltf, buffers, attrs["POSITION"])
            raw_uv = _read_gltf_accessor(gltf, buffers, attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else None
            base_v = len(all_verts)
            for p in raw_pos:
                x, y, z = float(p[0]) * scale, float(p[1]) * scale, float(p[2]) * scale
                if y_up_to_z_up:
                    all_verts.append((x, -z, y))
                else:
                    all_verts.append((x, y, z))

            g_mat_i = int(prim.get("material", -1))
            if g_mat_i not in mat_map:
                if 0 <= g_mat_i < len(gltf_mats):
                    raw_mname = str(gltf_mats[g_mat_i].get("name") or default_texture)
                else:
                    raw_mname = default_texture
                mat_map[g_mat_i] = len(mat_specs)
                mat_specs.append(
                    MaterialSpec(
                        name=raw_mname,
                        texture=sanitize_texture_name(raw_mname, default_texture),
                        tex_size=default_tex_size,
                        contents=CONTENTS_DETAIL,
                    )
                )
            loc_mi = mat_map[g_mat_i]

            if "indices" in prim:
                idxs = [int(r[0]) for r in _read_gltf_accessor(gltf, buffers, prim["indices"])]
            else:
                idxs = list(range(len(raw_pos)))

            for k in range(0, len(idxs) - 2, 3):
                a, b, c = idxs[k], idxs[k + 1], idxs[k + 2]
                all_faces.append([base_v + a, base_v + b, base_v + c])
                all_mat_idx.append(loc_mi)
                if raw_uv is not None:
                    # glTF UV (0,0) is top-left; convert to Blender convention (0,0)=bottom-left for uniform solver
                    all_uvs.append(
                        [
                            (float(raw_uv[a][0]), 1.0 - float(raw_uv[a][1])),
                            (float(raw_uv[b][0]), 1.0 - float(raw_uv[b][1])),
                            (float(raw_uv[c][0]), 1.0 - float(raw_uv[c][1])),
                        ]
                    )
                else:
                    all_uvs.append(None)

        if all_faces:
            meshes_out.append(
                MeshObject(
                    name=mname,
                    verts=all_verts,
                    faces=all_faces,
                    face_uvs=all_uvs,
                    face_mat_indices=all_mat_idx,
                    materials=mat_specs or [MaterialSpec("default", sanitize_texture_name(default_texture), default_tex_size)],
                )
            )
    return meshes_out


def load_mesh_file(
    path: Path,
    *,
    scale: float = 1.0,
    y_up_to_z_up: bool = True,
    default_texture: str = "common/0_default",
    default_tex_size: Tuple[int, int] = (256, 256),
) -> List[MeshObject]:
    ext = path.suffix.lower()
    if ext == ".obj":
        return load_obj(path, scale=scale, y_up_to_z_up=y_up_to_z_up, default_texture=default_texture, default_tex_size=default_tex_size)
    if ext == ".stl":
        return load_stl(path, scale=scale, default_texture=default_texture)
    if ext in (".glb", ".gltf"):
        return load_gltf(path, scale=scale, y_up_to_z_up=y_up_to_z_up, default_texture=default_texture, default_tex_size=default_tex_size)
    raise ValueError(f"Unsupported standalone mesh format '{ext}'. Supported: .obj, .stl, .glb, .gltf (and .blend via Blender).")
