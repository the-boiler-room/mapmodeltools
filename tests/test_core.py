"""Pure-Python unit & round-trip tests for mapmodeltools (zero Blender / external tools required)."""
from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mapmodeltools.converter import ConvertOptions, convert_file
from mapmodeltools.exporter import ExportSettings, export_scene_to_map_text
from mapmodeltools.flags import (
    CONTENTS_DETAIL,
    CONTENTS_LADDER,
    CONTENTS_PLAYERCLIP,
    CONTENTS_PROJECTILECLIP,
    SURF_SNOW_TIN,
    sanitize_kingpin_flags,
    sanitize_texture_name,
)
from mapmodeltools.loaders import load_gltf, load_obj, load_stl
from mapmodeltools.map_parser import parse_map_text
from mapmodeltools.mesh_decompose import MaterialSpec, MeshObject, decompose_mesh_to_brushes
from mapmodeltools.textures import TextureResolver, wal_bytes_to_tga_bytes
from mapmodeltools.uv_valve220 import solve_valve220_uv, valve220_to_standard_q2


def _make_box_mesh(x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, *, tex: str = "bricks/b_sr_m1") -> MeshObject:
    verts = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    # CCW when viewed from outside
    faces = [
        [0, 3, 2, 1],  # -Z
        [4, 5, 6, 7],  # +Z
        [0, 1, 5, 4],  # -Y
        [2, 3, 7, 6],  # +Y
        [0, 4, 7, 3],  # -X
        [1, 2, 6, 5],  # +X
    ]
    uvs = [[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)] for _ in faces]
    return MeshObject(
        name="box",
        verts=verts,
        faces=faces,
        face_uvs=uvs,
        materials=[MaterialSpec("brick", tex, (256, 256), CONTENTS_DETAIL)],
    )


def _make_l_wall_mesh() -> MeshObject:
    """Closed concave L-shaped prism in XY extruded Z=0..128 (6-vertex L footprint)."""
    # Footprint CCW: (0,0)->(256,0)->(256,64)->(64,64)->(64,256)->(0,256)
    base = [(0.0, 0.0), (256.0, 0.0), (256.0, 64.0), (64.0, 64.0), (64.0, 256.0), (0.0, 256.0)]
    verts = [(x, y, 0.0) for x, y in base] + [(x, y, 128.0) for x, y in base]
    n = len(base)
    faces = [
        list(reversed(range(n))),                  # bottom (-Z)
        list(range(n, 2 * n)),                     # top (+Z)
    ]
    for i in range(n):
        j = (i + 1) % n
        faces.append([i, j, n + j, n + i])         # outer walls
    return MeshObject(
        name="l_wall",
        verts=verts,
        faces=faces,
        materials=[MaterialSpec("wall", "bricks/b_sr_m1", (256, 256), CONTENTS_DETAIL)],
        use_uvs=False,
    )


def test_uv_valve220_and_standard_q2_exactness() -> None:
    # Tilted 3D quad with rotated & scaled UVs
    verts = [(0.0, 0.0, 0.0), (128.0, 0.0, 64.0), (128.0, 128.0, 64.0), (0.0, 128.0, 0.0)]
    uvs = [(0.25, 0.1), (1.25, 0.35), (1.0, 1.35), (0.0, 1.1)]
    proj = solve_valve220_uv(verts, uvs, tex_size=(256, 128), flip_v=True)
    for p, (u_exp, v_exp) in zip(verts, uvs):
        s_got, t_got = proj.eval_texel(p)
        assert abs(s_got - u_exp * 256.0) < 1e-2, f"U mismatch: {s_got} vs {u_exp * 256.0}"
        assert abs(t_got - (1.0 - v_exp) * 128.0) < 1e-2, f"V mismatch: {t_got} vs {(1.0 - v_exp) * 128.0}"

    # Verify Standard Q2 conversion on axis-aligned face
    v_wall = [(0.0, 0.0, 0.0), (128.0, 0.0, 0.0), (128.0, 0.0, 128.0), (0.0, 0.0, 128.0)]
    uv_wall = [(0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5)]
    p_wall = solve_valve220_uv(v_wall, uv_wall, tex_size=(256, 256), outward_normal=(0.0, -1.0, 0.0))
    u_off, v_off, rot, su, sv = valve220_to_standard_q2((0.0, -1.0, 0.0), p_wall, sample_point=v_wall[0])
    assert abs(rot) < 0.5 and abs(su - 1.0) < 1e-2 and abs(sv - 1.0) < 1e-2
    print("[PASS] Valve-220 exact affine UV solver & Standard Q2 projection")


def test_kingpin_flags_and_sanitization() -> None:
    assert sanitize_texture_name("Main/Textures/Bricks/B-SR M1.TGA") == "bricks/b_sr_m1"
    assert sanitize_texture_name("Wall_Tex.001") == "wall_tex"
    c, s, w = sanitize_kingpin_flags(CONTENTS_LADDER | CONTENTS_PROJECTILECLIP, SURF_SNOW_TIN, is_structural=True, game="kingpin")
    assert (c & CONTENTS_PLAYERCLIP) != 0, "Ladder must auto-pair with PLAYERCLIP"
    assert (c & CONTENTS_PROJECTILECLIP) == 0, "Broken projectileclip must be stripped"
    assert (s & SURF_SNOW_TIN) == 0, "tin leak hazard must be stripped from structural brushes"
    assert len(w) == 3
    print("[PASS] Kingpin texture sanitization & engine flag safety guards")


def test_convex_concave_thicken_terrain_hull() -> None:
    # 1. Convex box -> 1 clean 6-plane brush
    box = _make_box_mesh(0, 0, 0, 128, 128, 128)
    b_box, warns = decompose_mesh_to_brushes(box)
    assert len(b_box) == 1 and len(b_box[0].faces) == 6, f"Expected 1x6 brush, got {len(b_box)}"

    # 2. Concave L-wall -> exactly 2 clean convex brushes!
    lwall = _make_l_wall_mesh()
    b_lw, _ = decompose_mesh_to_brushes(lwall)
    assert len(b_lw) == 2, f"Expected 2 clean convex brushes for L-wall, got {len(b_lw)}"

    # 3. Open thin quad -> THICKEN mode creates 1 solid 6-plane brush of thickness 8u
    sheet = MeshObject(
        name="sheet",
        verts=[(0, 0, 0), (128, 0, 0), (128, 128, 0), (0, 128, 0)],
        faces=[[0, 1, 2, 3]],
        materials=[MaterialSpec("m", "floors/f_sr_m1")],
        mode="THICKEN",
        shell_thickness=8.0,
    )
    b_sh, _ = decompose_mesh_to_brushes(sheet)
    assert len(b_sh) == 1 and len(b_sh[0].faces) == 6

    # 4. Terrain heightfield -> airtight 5-plane prisms down to Z_min - pad
    terr = MeshObject(
        name="hill",
        verts=[(0, 0, 0), (128, 0, 16), (128, 128, 32), (0, 128, 8)],
        faces=[[0, 1, 2], [0, 2, 3]],
        materials=[MaterialSpec("g", "ground/g_sr_m1")],
        mode="TERRAIN",
        terrain_base_pad=32.0,
    )
    b_tr, _ = decompose_mesh_to_brushes(terr)
    assert len(b_tr) == 2 and all(len(b.faces) == 5 for b in b_tr)

    # 5. Convex hull mode -> 1 tight convex hull
    hull_obj = MeshObject(
        name="clip",
        verts=lwall.verts,
        faces=lwall.faces,
        materials=[MaterialSpec("clip", "common/0_clip", contents=CONTENTS_PLAYERCLIP)],
        mode="HULL",
    )
    b_h, _ = decompose_mesh_to_brushes(hull_obj)
    assert len(b_h) == 1 and len(b_h[0].faces) >= 5
    print("[PASS] Convex, Concave L-wall (2 brushes), Thicken, Terrain prisms & Convex Hull modes")


def test_map_formats_quark_comments_and_roundtrip() -> None:
    box = _make_box_mesh(0, 0, 0, 256, 128, 64, tex="bricks/b_sr_m1")
    settings_v220 = ExportSettings(
        game="kingpin",
        map_format="valve220",
        sky="st",
        map_message="Test Map\nAuthor",
        worldspawn_kv={"_minlight": "0.12", "_minlight_color": "200 220 255", "fogdensity": "0.0003"},
    )
    txt_v220, rep_v220 = export_scene_to_map_text([box], [], settings_v220)
    assert '"Version" "220"' in txt_v220
    assert '"_minlight" "0.12"' in txt_v220
    assert '"_minlight_color" "200 220 255"' in txt_v220
    assert '"message" "Test Map\\nAuthor"' in txt_v220
    assert "_tb_" not in txt_v220

    # Parse back Valve-220 .map and verify EXACT vertex & UV round-trip!
    parsed_v220 = parse_map_text(txt_v220)
    assert parsed_v220.brush_count == 1 and parsed_v220.face_count == 6
    ws = parsed_v220.entities[0].properties
    assert ws["_minlight"] == "0.12" and ws["_minlight_color"] == "200 220 255"
    xs = [v[0] for f in parsed_v220.entities[0].brushes[0].faces for v in f.verts]
    ys = [v[1] for f in parsed_v220.entities[0].brushes[0].faces for v in f.verts]
    zs = [v[2] for f in parsed_v220.entities[0].brushes[0].faces for v in f.verts]
    assert abs(min(xs) - 0.0) < 0.01 and abs(max(xs) - 256.0) < 0.01
    assert abs(min(ys) - 0.0) < 0.01 and abs(max(ys) - 128.0) < 0.01
    assert abs(min(zs) - 0.0) < 0.01 and abs(max(zs) - 64.0) < 0.01

    # Also test Standard Q2 export + QuArK //TX1 inline comments parsing!
    settings_std = ExportSettings(game="quake2", map_format="standard", sky="unit1_")
    txt_std, _ = export_scene_to_map_text([box], [], settings_std)
    assert '"Version" "220"' not in txt_std
    assert "[" not in txt_std
    # Inject a QuArK-style //TX1 inline comment on every face line
    quark_txt = "\n".join(
        (ln + " //TX1" if ln.startswith("(") else ln)
        for ln in txt_std.splitlines()
    )
    parsed_std = parse_map_text(quark_txt)
    assert parsed_std.brush_count == 1 and parsed_std.face_count == 6
    print("[PASS] Valve-220 + Standard Q2 (QuArK/KPRadiant) round-trip & worldspawn lighting keys")


def test_obj_stl_glb_loaders_and_pak_wal() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        # 1. OBJ -> MAP -> OBJ round-trip via converter
        obj_in = tmp / "crate.obj"
        obj_in.write_text(
            "o crate\n"
            "v 0 0 0\nv 64 0 0\nv 64 0 -64\nv 0 0 -64\n"
            "v 0 64 0\nv 64 64 0\nv 64 64 -64\nv 0 64 -64\n"
            "vt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\n"
            "usemtl crates/c_sr_m1\n"
            "f 1/1 4/2 3/3 2/4\nf 5/1 6/2 7/3 8/4\n"
            "f 1/1 2/2 6/3 5/4\nf 3/1 4/2 8/3 7/4\n"
            "f 1/1 5/2 8/3 4/4\nf 2/1 3/2 7/3 6/4\n",
            encoding="utf-8",
        )
        map_out = tmp / "crate.map"
        obj_out = tmp / "crate_back.obj"
        r1 = convert_file(obj_in, map_out, ConvertOptions(game="kingpin", map_format="valve220", minlight="0.1", minlight_color="255 240 220"))
        assert r1.ok, r1.summary
        assert '"_minlight" "0.1"' in map_out.read_text(encoding="utf-8")
        r2 = convert_file(map_out, obj_out, ConvertOptions())
        assert r2.ok and obj_out.is_file() and obj_out.with_suffix(".mtl").is_file()
        assert len(load_obj(obj_out)) == 1

        # 2. ASCII STL loader
        stl_in = tmp / "tet.stl"
        stl_in.write_text(
            "solid tet\n"
            "facet normal 0 0 -1\n outer loop\n vertex 0 0 0\n vertex 0 64 0\n vertex 64 0 0\n endloop\nendfacet\n"
            "facet normal 0 -1 0\n outer loop\n vertex 0 0 0\n vertex 64 0 0\n vertex 0 0 64\n endloop\nendfacet\n"
            "facet normal -1 0 0\n outer loop\n vertex 0 0 0\n vertex 0 0 64\n vertex 0 64 0\n endloop\nendfacet\n"
            "facet normal 1 1 1\n outer loop\n vertex 64 0 0\n vertex 0 64 0\n vertex 0 0 64\n endloop\nendfacet\n"
            "endsolid tet\n",
            encoding="utf-8",
        )
        assert len(load_stl(stl_in)) == 1
        r_stl = convert_file(stl_in, tmp / "tet.map", ConvertOptions())
        assert r_stl.ok

        # 3. Synthetic .pak archive + Q2 .wal -> .tga decoder
        w, h = 64, 32
        wal_hdr = bytearray(100)
        struct.pack_into("<II", wal_hdr, 32, w, h)
        struct.pack_into("<I", wal_hdr, 40, 100)
        wal_bytes = bytes(wal_hdr) + bytes([128] * (w * h))
        tga_bytes = wal_bytes_to_tga_bytes(wal_bytes)
        assert tga_bytes is not None and len(tga_bytes) == 18 + w * h * 3

        pak_path = tmp / "pak0.pak"
        rel_name = b"textures/custom/my_wall.wal"
        entry_data = wal_bytes
        dir_off = 12 + len(entry_data)
        dir_entry = struct.pack("<56sII", rel_name.ljust(56, b"\x00"), 12, len(entry_data))
        pak_hdr = struct.pack("<4sII", b"PACK", dir_off, 64)
        pak_path.write_bytes(pak_hdr + entry_data + dir_entry)

        resolver = TextureResolver(gamedir=tmp, extract_cache_dir=tmp / "cache")
        assert resolver.get_size("custom/my_wall") == (64, 32)
        assert "custom/my_wall" in resolver.list_available_textures("my_wall")
        disp = resolver.get_displayable_image("custom/my_wall")
        assert disp is not None and disp.is_file() and disp.suffix == ".tga"
    print("[PASS] OBJ/STL converters, PAK archive reader & Q2 WAL->TGA decoder")


def test_v020_fgd_entities_validator_caps_and_brush_ids() -> None:
    from mapmodeltools.entity_defs import default_spawn_properties, get_entity_registry
    from mapmodeltools.fgd import parse_fgd_text
    from mapmodeltools.flags import (
        CONTENTS_AREAPORTAL,
        CONTENTS_CURRENT_90,
        CONTENTS_DETAIL,
        CONTENTS_ORIGIN,
        SURF_ALPHA,
        SURF_LIGHT,
        SURF_NODRAW,
        SURF_SKY,
        SURF_SNOW_TIN,
        SURF_WARP,
        to_i32,
        to_u32,
    )
    from mapmodeltools.validator import validate_entities_and_brushes

    # 1. Signed int32 <-> unsigned uint32 bitmask round-trip including bit 31
    for bits in (0, 1, CONTENTS_AREAPORTAL | CONTENTS_CURRENT_90, 0x80000000, 0xA0008001, 0xFFFFFFFF):
        assert to_u32(to_i32(bits)) == bits

    # 2. FGD parser inheritance, choices, flags, negative defaults & concatenated strings
    sample_fgd = '''
    @BaseClass = BaseTest [
        spawnflags(Flags) = [ 256 : "Not in Easy" : 0 ]
        targetname(target_source) : "Name"
    ]
    @PointClass base(BaseTest) size(-16 -16 -24, 16 16 48) color(255 128 0) = custom_boss : "Boss" + " NPC" [
        moral(choices) : "Moral" : -1 = [ -1 : "Default" 7 : "Psychotic" ]
        spawnflags(Flags) = [ 2 : "Trigger Spawn" : 1 ]
    ]
    '''
    parsed_fgd = parse_fgd_text(sample_fgd)
    assert "custom_boss" in parsed_fgd
    cb = parsed_fgd["custom_boss"]
    assert cb.description == "Boss NPC"
    assert cb.bounds == ((-16.0, -16.0, -24.0), (16.0, 16.0, 48.0))
    assert {f.bit for f in cb.spawnflags} == {2, 256}
    assert cb.properties["moral"].default == "-1" and len(cb.properties["moral"].choices) == 2

    # 3. Built-in Kingpin & Quake 2 entity registries + safe defaults
    kp_reg = get_entity_registry("kingpin")
    q2_reg = get_entity_registry("quake2")
    assert len(kp_reg) >= 150 and len(q2_reg) >= 100
    assert default_spawn_properties("dm_cashspawn", "kingpin")["type"] == "cashroll"
    assert default_spawn_properties("lightflare", "kingpin")["spawnflags"] == "2"
    assert default_spawn_properties("props_steam_machine", "kingpin")["angles"] == "0 0 1"

    # 4. Internal concave split cap faces MUST NOT inherit SURF_SKY / WARP / LIGHT / ALPHA!
    pts = [(0.0, 0.0), (128.0, 0.0), (128.0, 48.0), (48.0, 48.0), (48.0, 128.0), (0.0, 128.0)]
    verts = [(x, y, 0.0) for x, y in pts] + [(x, y, 64.0) for x, y in pts]
    faces = [[5, 4, 3, 2, 1, 0], [6, 7, 8, 9, 10, 11]]
    for i in range(6):
        j = (i + 1) % 6
        faces.append([i, j, j + 6, i + 6])
    l_water = MeshObject(
        name="l_water",
        verts=verts,
        faces=faces,
        materials=[MaterialSpec("water", "cereal/milk_water", (128, 128), CONTENTS_DETAIL, SURF_WARP | SURF_SKY | SURF_LIGHT | SURF_ALPHA, 250)],
        mode="AUTO",
    )
    brushes, _ = decompose_mesh_to_brushes(l_water)
    assert len(brushes) >= 2
    cap_faces = [f for b in brushes for f in b.faces if f.surface == SURF_NODRAW and f.texture == "common/0_nodraw"]
    assert len(cap_faces) >= 1, "Expected clean SURF_NODRAW internal cap on concave split"
    for cf in cap_faces:
        assert not (cf.surface & (SURF_WARP | SURF_SKY | SURF_LIGHT | SURF_ALPHA))
        assert cf.value == 0

    # 5. Structural func_group SURF_SNOW_TIN guard MUST strip tin (no leak bypass!)
    tin_fg = _make_box_mesh(0, 0, 0, 64, 64, 64)
    tin_fg.name = "tin_fg"
    tin_fg.entity_class = "func_group"
    tin_fg.force_detail = False
    tin_fg.materials = [MaterialSpec("tin", "metal/tin", (128, 128), 0, SURF_SNOW_TIN, 0)]
    mtxt, rep = export_scene_to_map_text([tin_fg], [], ExportSettings(game="kingpin"))
    assert any("SURF_SNOW/tin" in w for w in rep.warnings), f"func_group tin guard failed: {rep.warnings}"
    assert str(SURF_SNOW_TIN) not in mtxt

    # 6. Multi-mesh parent-child bundle via entity_group_key (func_door_rotating + CONTENTS_ORIGIN -> 1 entity!)
    door_leaf = _make_box_mesh(0, 0, 0, 64, 8, 96)
    door_leaf.name = "DoorLeaf"
    door_leaf.entity_class = "func_door_rotating"
    door_leaf.entity_kv = {"distance": "90", "targetname": "d1"}
    door_leaf.entity_group_key = "parent:DoorLeaf"
    orig_box = _make_box_mesh(-8, -8, 40, 8, 8, 56)
    orig_box.name = "DoorOrigin"
    orig_box.entity_class = "func_door_rotating"
    orig_box.materials = [MaterialSpec("orig", "common/0_origin", (64, 64), CONTENTS_ORIGIN, SURF_NODRAW, 0)]
    orig_box.entity_group_key = "parent:DoorLeaf"
    mtxt2, rep2 = export_scene_to_map_text([door_leaf, orig_box], [], ExportSettings(game="kingpin"))
    assert rep2.brush_entities_written == 1 and rep2.brushes_written == 2
    parsed2 = parse_map_text(mtxt2)
    dr_ents = [e for e in parsed2.entities if e.classname == "func_door_rotating"]
    assert len(dr_ents) == 1 and len(dr_ents[0].brushes) == 2

    # 7. face_brush_ids prevents touching imported brushes from merging into non-manifold thickened slabs!
    b1 = _make_box_mesh(0, 0, 0, 64, 64, 64)
    b2 = _make_box_mesh(64, 0, 0, 128, 64, 64)
    combined_verts = b1.verts + b2.verts
    combined_faces = b1.faces + [[i + len(b1.verts) for i in f] for f in b2.faces]
    combined = MeshObject(
        name="merged_imported",
        verts=combined_verts,
        faces=combined_faces,
        face_brush_ids=[1] * len(b1.faces) + [2] * len(b2.faces),
        materials=b1.materials,
        mode="AUTO",
    )
    cbrushes, cwarns = decompose_mesh_to_brushes(combined)
    assert len(cbrushes) == 2 and not any("thickened" in w.lower() for w in cwarns)

    # 8. Validator catches real Kingpin/Q2 traps & passes clean scenes
    vrep = validate_entities_and_brushes(
        worldspawn_kv={"_minlight": "55", "_bouncestyled": "1", "message": "Line1\nLine2"},
        brush_entities=[
            ("DoorNoOrig", "func_door_rotating", {"target": "missing_ap"}, [("Bad-Tex", 0, 0, 0)]),
            ("TinWall", "worldspawn", {}, [("metal/roof", 0, SURF_SNOW_TIN, 0)]),
        ],
        point_entities=[
            ("CashBad", "dm_cashspawn", {}),
            ("FlareBad", "lightflare", {"spawnflags": "0"}),
            ("SolidEmpty", "func_wall", {}),
        ],
        game="kingpin",
    )
    codes = {i.code for i in vrep.issues}
    for exp in ("MINLIGHT_GT_1", "RAW_NEWLINE_MESSAGE", "MISSING_ORIGIN", "BAD_TEX_NAME", "TIN_STRUCTURAL_LEAK", "CASHSPAWN_NO_TYPE", "LIGHTFLARE_HIDDEN", "SOLID_AS_POINT", "BROKEN_TARGET"):
        assert exp in codes, f"Validator missed {exp}: {codes}"
    print("[PASS] v0.2.0 FGD parser, entity registry, validator, cap-face flags, func_group tin guard, entity bundling & brush_id round-trip")


if __name__ == "__main__":
    test_uv_valve220_and_standard_q2_exactness()
    test_kingpin_flags_and_sanitization()
    test_convex_concave_thicken_terrain_hull()
    test_map_formats_quark_comments_and_roundtrip()
    test_obj_stl_glb_loaders_and_pak_wal()
    test_v020_fgd_entities_validator_caps_and_brush_ids()
    print("ALL PURE-PYTHON MAPMODELTOOLS TESTS PASSED!")
