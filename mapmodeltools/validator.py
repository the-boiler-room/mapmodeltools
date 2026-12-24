"""Pure-Python Kingpin & Quake 2 pre-flight map validator (usable from Blender, CLI, and GUI)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .entity_defs import get_entity_registry
from .flags import (
    CONTENTS_DETAIL,
    CONTENTS_LADDER,
    CONTENTS_MIST,
    CONTENTS_ORIGIN,
    CONTENTS_PLAYERCLIP,
    CONTENTS_PROJECTILECLIP,
    CONTENTS_SOLID,
    SURF_ALPHA,
    SURF_NODRAW,
    SURF_SKIP,
    SURF_SKY,
    SURF_SNOW_TIN,
)
from .map_parser import ParsedMapScene, parse_map_file


@dataclass
class ValidationIssue:
    severity: str  # "ERROR" | "WARNING" | "INFO"
    code: str
    message: str
    object_name: str = ""


@dataclass
class ValidationReport:
    issues: List[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity == "ERROR"]

    @property
    def warnings(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity == "WARNING"]

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0

    def summary(self) -> str:
        return f"Validation: {len(self.errors)} error(s), {len(self.warnings)} warning(s)"


_UPPER_OR_BAD_TEX_RE = re.compile(r"[A-Z\s\-]")
_TARGET_REF_KEYS = ("target", "killtarget", "pathtarget", "combattarget", "deathtarget", "guard_target", "leader_target")


def validate_entities_and_brushes(
    *,
    worldspawn_kv: Dict[str, str],
    brush_entities: Sequence[Tuple[str, str, Dict[str, str], Sequence[Tuple[str, int, int, int]]]],
    point_entities: Sequence[Tuple[str, str, Dict[str, str]]],
    game: str = "kingpin",
    map_filename: str = "",
    extra_fgd_path: Optional[Path] = None,
) -> ValidationReport:
    """Validate structured scene data (Blender live scene or parsed .map).

    `brush_entities`: sequence of `(object_name, classname, kv, faces[(tex, contents, surface, value)])`
    `point_entities`: sequence of `(object_name, classname, kv)`
    """
    rep = ValidationReport()
    is_kp = (game or "kingpin").lower() == "kingpin"
    reg = get_entity_registry(game=game, extra_fgd_path=extra_fgd_path)

    def _add(sev: str, code: str, msg: str, obj: str = "") -> None:
        rep.issues.append(ValidationIssue(sev, code, msg, obj))

    # 1. Filename prefix alerts (Kingpin engine-enforced prefixes)
    if is_kp and map_filename:
        low_fn = Path(map_filename).stem.lower()
        if _UPPER_OR_BAD_TEX_RE.search(Path(map_filename).stem):
            _add("ERROR", "BAD_MAP_NAME", f"Map filename '{map_filename}' must be strictly lowercase with underscores (no spaces/hyphens).")
        for pfx, reason in (("bar_", "disables weapons"), ("office_", "disables weapons"), ("pawn_", "forces Pawn-O-Matic mode")):
            if low_fn.startswith(pfx):
                _add("WARNING", "KP_PREFIX", f"Kingpin map prefix '{pfx}' {reason} automatically.")

    # 2. Worldspawn checks
    ws_msg = worldspawn_kv.get("message", "")
    if "\n" in ws_msg or "\r" in ws_msg:
        _add("ERROR", "RAW_NEWLINE_MESSAGE", "worldspawn 'message' contains a raw newline; use literal '\\n' instead.")
    if is_kp and len(ws_msg.encode("utf-8", errors="ignore")) > 22 and "\\n" not in ws_msg:
        _add("INFO", "SP_TITLE_LEN", f"worldspawn 'message' ({len(ws_msg)}B) exceeds Kingpin SP 22B autosave note (fine for MP).")

    minlight_raw = str(worldspawn_kv.get("_minlight", "") or "").strip()
    if minlight_raw:
        try:
            ml = float(minlight_raw)
            if ml > 1.0:
                _add("ERROR", "MINLIGHT_GT_1", f"worldspawn '_minlight'={ml} > 1.0! In Q2/Kingpin mode ericw-tools uses 0..1 (e.g. 0.08).")
        except ValueError:
            _add("WARNING", "MINLIGHT_NAN", f"worldspawn '_minlight'={minlight_raw!r} is not numeric.")

    if is_kp and str(worldspawn_kv.get("_bouncestyled", "0")).strip() == "1":
        _add("WARNING", "BOUNCESTYLED", "worldspawn '_bouncestyled' is '1'; set to '0' to avoid severe FPS drops in Kingpin.")

    # Token length checks (COM_Parse 127-byte cap)
    for k, v in worldspawn_kv.items():
        if k.startswith("_tb_"):
            _add("WARNING", "TB_KEY", f"Unstripped TrenchBroom key '{k}' on worldspawn.")
        if len(str(v).encode("utf-8", errors="ignore")) > 127:
            _add("ERROR", "TOKEN_OVERFLOW", f"worldspawn '{k}' exceeds Quake2/Kingpin 127-byte COM_Parse limit.")

    # 3. Collect targetnames, spawns, textures, and per-entity checks
    targetnames: Set[str] = set()
    target_refs: List[Tuple[str, str, str]] = []  # (obj_name, key, ref_value)
    has_sp_spawn = False
    has_mp_spawn = False
    flare_count = 0
    tex_alpha_state: Dict[str, Set[bool]] = {}
    warned_tex: Set[str] = set()

    # Brush entities
    for obj_name, cls, kv, faces in brush_entities:
        cls_low = (cls or "worldspawn").lower()
        tname = (kv.get("targetname") or "").strip()
        if tname:
            targetnames.add(tname)
        for rk in _TARGET_REF_KEYS:
            if cls_low == "target_spawner" and rk == "target":
                continue
            rv = (kv.get(rk) or "").strip()
            if rv:
                target_refs.append((obj_name, rk, rv))

        for k, v in kv.items():
            if len(str(v).encode("utf-8", errors="ignore")) > 127:
                _add("ERROR", "TOKEN_OVERFLOW", f"'{obj_name}' key '{k}' exceeds 127-byte COM_Parse limit.", obj_name)

        if cls_low != "worldspawn" and not faces:
            _add("ERROR", "EMPTY_BMODEL", f"Brush entity '{cls}' on '{obj_name}' has 0 faces (causes PF_setmodel: NULL crash!).", obj_name)

        has_origin = any((c & CONTENTS_ORIGIN) for _, c, _, _ in faces) or bool((kv.get("origin") or "").strip())
        if cls_low in ("func_door_rotating", "func_rotating", "func_train_rotating") and not has_origin:
            _add("ERROR", "MISSING_ORIGIN", f"'{cls}' ('{obj_name}') has no CONTENTS_ORIGIN pivot brush!", obj_name)

        is_structural_ent = cls_low in ("worldspawn", "func_group")
        all_detail = all(bool(c & CONTENTS_DETAIL) for _, c, _, _ in faces) if faces else False
        if cls_low == "func_group" and str(kv.get("_phong", "0")).strip() not in ("", "0") and not all_detail:
            _add("WARNING", "PHONG_STRUCTURAL_VIS", f"Smooth _phong func_group '{obj_name}' lacks CONTENTS_DETAIL — can explode VIS times; use func_detail or Detail flag.", obj_name)

        # Mixed face contents check (Q2/Kingpin contents are per-brush)
        c_set = {c for _, c, s, _ in faces if not (s & (SURF_NODRAW | SURF_SKIP))}
        if len(c_set) > 1 and cls_low != "worldspawn":
            # Only warn for single-entity non-origin mixes
            non_orig = {c for c in c_set if not (c & CONTENTS_ORIGIN)}
            if len(non_orig) > 1:
                _add("INFO", "MIXED_CONTENTS", f"'{obj_name}' mixes multiple content bitmasks across visible faces; qbsp merges contents per brush.", obj_name)

        for tex, c, s, _val in faces:
            tl = (tex or "").strip()
            if is_kp and tl and tl not in warned_tex and _UPPER_OR_BAD_TEX_RE.search(tl):
                warned_tex.add(tl)
                _add("ERROR", "BAD_TEX_NAME", f"Texture '{tl}' on '{obj_name}' has uppercase/spaces/hyphens (breaks vanilla Kingpin).", obj_name)

            if is_kp and not (s & (SURF_NODRAW | SURF_SKIP)) and tl:
                tex_alpha_state.setdefault(tl.lower(), set()).add(bool(s & SURF_ALPHA))

            if is_kp and (c & CONTENTS_PROJECTILECLIP):
                _add("WARNING", "PROJECTILECLIP", f"'{obj_name}' uses CONTENTS_PROJECTILECLIP (0x4000), which causes HOM in Kingpin (auto-stripped on export).", obj_name)

            if is_kp and (c & CONTENTS_LADDER) and not (c & (CONTENTS_PLAYERCLIP | CONTENTS_SOLID | CONTENTS_MIST)):
                _add("WARNING", "BARE_LADDER", f"'{obj_name}' has CONTENTS_LADDER without PLAYERCLIP/SOLID/MIST (auto-paired on export).", obj_name)

            if is_kp and is_structural_ent and not (c & CONTENTS_DETAIL) and (s & SURF_SNOW_TIN):
                _add("ERROR", "TIN_STRUCTURAL_LEAK", f"Structural '{obj_name}' uses SURF_TIN (0x02000000), which breaks hull sealing in ericw-tools 2.0!", obj_name)

    # Point entities
    for obj_name, cls, kv in point_entities:
        cls_low = (cls or "").lower()
        tname = (kv.get("targetname") or "").strip()
        if tname:
            targetnames.add(tname)
        for rk in _TARGET_REF_KEYS:
            if cls_low == "target_spawner" and rk == "target":
                continue
            rv = (kv.get(rk) or "").strip()
            if rv:
                target_refs.append((obj_name, rk, rv))

        edef = reg.get(cls) or reg.get(cls_low)
        if edef is not None and edef.kind == "solid":
            _add("ERROR", "SOLID_AS_POINT", f"'{obj_name}' uses solid brush class '{cls}' on a point Empty with 0 brushes (causes PF_setmodel: NULL!).", obj_name)

        if cls_low == "info_player_start":
            has_sp_spawn = True
        elif cls_low in ("info_player_deathmatch", "info_gang_start", "info_crash_start", "info_vip_start"):
            has_mp_spawn = True

        if is_kp and cls_low == "dm_cashspawn":
            ct = (kv.get("type") or "").strip().lower()
            if ct not in ("cashroll", "cashbag"):
                _add("ERROR", "CASHSPAWN_NO_TYPE", f"dm_cashspawn '{obj_name}' is missing required 'type' ('cashroll' or 'cashbag') — crashes Kingpin!", obj_name)

        if is_kp and cls_low == "lightflare":
            flare_count += 1
            try:
                sf = int(float(kv.get("spawnflags", "0") or 0))
            except ValueError:
                sf = 0
            if not (sf & 2):
                _add("WARNING", "LIGHTFLARE_HIDDEN", f"lightflare '{obj_name}' lacks spawnflag 2 (flare sprite won't render).", obj_name)

        if is_kp and cls_low == "props_steam_machine":
            for sk in ("thudsurf", "thudsnd"):
                if sk in kv:
                    try:
                        sv = int(float(kv[sk]))
                        if sv < 1 or sv > 10:
                            _add("WARNING", "STEAM_RANGE", f"props_steam_machine '{obj_name}' has {sk}={sv} outside valid 1..10 range.", obj_name)
                    except ValueError:
                        pass

        if is_kp and cls_low.startswith("item_cash"):
            if not str(kv.get("currentcash", "") or "").strip():
                _add("WARNING", "CASH_NO_VALUE", f"{cls_low} '{obj_name}' has no 'currentcash' (prints 'Counterfeit money! 0 dollars').", obj_name)

        if is_kp and cls_low.startswith("cast_"):
            if str(kv.get("cast_group", "0")).strip() == "1" and not str(kv.get("name", "") or "").strip():
                _add("WARNING", "UNNAMED_FRIENDLY", f"Friendly {cls_low} '{obj_name}' (cast_group 1) is missing a 'name' key.", obj_name)

    if not has_sp_spawn and not has_mp_spawn:
        _add("WARNING", "NO_SPAWN", "Scene has no info_player_start or multiplayer spawn points.")
    elif not has_sp_spawn:
        _add("INFO", "NO_SP_SPAWN", "Scene has MP spawns but no info_player_start (needed for solo 'map <name>' testing).")

    if is_kp and flare_count > 127:
        _add("ERROR", "FLARE_CAP", f"Scene has {flare_count} lightflare entities (Kingpin renderer cap is 127).")

    for tl, states in tex_alpha_state.items():
        if len(states) > 1:
            _add("ERROR", "MIXED_ALPHA_TEX", f"Texture '{tl}' is used BOTH with and without SURF_ALPHA (breaks Kingpin GL texture cache).")

    for obj_name, rk, rv in target_refs:
        if rv not in targetnames:
            _add("WARNING", "BROKEN_TARGET", f"'{obj_name}' {rk}='{rv}' does not match any entity targetname in the scene.", obj_name)

    return rep


def validate_map_file(path: Path, *, game: str = "kingpin", extra_fgd_path: Optional[Path] = None) -> ValidationReport:
    """Parse and validate a .map file on disk."""
    parsed: ParsedMapScene = parse_map_file(Path(path))
    ws_kv: Dict[str, str] = {}
    brush_ents: List[Tuple[str, str, Dict[str, str], List[Tuple[str, int, int, int]]]] = []
    point_ents: List[Tuple[str, str, Dict[str, str]]] = []

    for idx, ent in enumerate(parsed.entities):
        if ent.classname == "worldspawn" and not ws_kv:
            ws_kv = dict(ent.properties)
        label = ent.properties.get("targetname") or f"{ent.classname}#{idx}"
        if ent.brushes:
            flist = [(f.texture, f.contents, f.surface, f.value) for br in ent.brushes for f in br.faces]
            brush_ents.append((label, ent.classname, ent.properties, flist))
        elif ent.classname != "worldspawn":
            point_ents.append((label, ent.classname, ent.properties))

    return validate_entities_and_brushes(
        worldspawn_kv=ws_kv,
        brush_entities=brush_ents,
        point_entities=point_ents,
        game=game,
        map_filename=Path(path).name,
        extra_fgd_path=extra_fgd_path,
    )
