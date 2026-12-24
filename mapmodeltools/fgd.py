"""Pure-Python Forge Game Data (.fgd) parser for TrenchBroom / Quake 2 / Kingpin entity definitions.

Supports @BaseClass, @SolidClass, @PointClass, base(...) inheritance, size(...), color(...),
studio(...)/model(...), typed properties, choices tables, and bitmask flags (spawnflags, aiflags, etc.).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass
class FlagBit:
    bit: int
    label: str
    default: bool = False
    description: str = ""


@dataclass
class ChoiceItem:
    value: str
    label: str


@dataclass
class PropertyDef:
    name: str
    prop_type: str = "string"  # string | integer | float | angle | color | choices | flags | target_source | target_destination | sound | model | texture
    label: str = ""
    default: str = ""
    description: str = ""
    choices: List[ChoiceItem] = field(default_factory=list)
    flags: List[FlagBit] = field(default_factory=list)


@dataclass
class EntityClassDef:
    classname: str
    kind: str  # "solid" | "point" | "base"
    category: str = "General"
    description: str = ""
    bases: List[str] = field(default_factory=list)
    bounds: Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = None
    color: Tuple[float, float, float] = (0.6, 0.6, 0.6)
    model_hint: str = ""
    properties: Dict[str, PropertyDef] = field(default_factory=dict)
    spawnflags: List[FlagBit] = field(default_factory=list)

    def spawnflag_map(self) -> Dict[int, FlagBit]:
        return {f.bit: f for f in self.spawnflags}


# ---------------------------------------------------------------------------
# Recursive-descent tokenizer & parser for standard TrenchBroom / Hammer .fgd
# ---------------------------------------------------------------------------

def _tokenize_fgd(text: str) -> List[Tuple[str, str]]:
    """Tokenize FGD source while stripping // comments and preserving quoted strings & punctuation."""
    tokens: List[Tuple[str, str]] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "/":
            nl = text.find("\n", i + 2)
            i = n if nl < 0 else nl + 1
            continue
        if ch == '"':
            j = i + 1
            buf: List[str] = []
            while j < n:
                cj = text[j]
                if cj == "\\" and j + 1 < n:
                    nxt = text[j + 1]
                    if nxt == "n":
                        buf.append("\n")
                    elif nxt == '"':
                        buf.append('"')
                    elif nxt == "\\":
                        buf.append("\\")
                    else:
                        buf.append(cj)
                        buf.append(nxt)
                    j += 2
                    continue
                if cj == '"':
                    j += 1
                    break
                buf.append(cj)
                j += 1
            # Handle Hammer/TrenchBroom adjacent concatenated strings ("a" + "b")
            s_val = "".join(buf)
            tokens.append(("STR", s_val))
            i = j
            continue
        if ch in "[]():=,+-{}":
            tokens.append(("SYM", ch))
            i += 1
            continue
        if ch == "@":
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            tokens.append(("AT", text[i:j]))
            i = j
            continue
        j = i
        while j < n and (not text[j].isspace()) and text[j] not in '[]():=,+"{}':
            j += 1
        tokens.append(("WORD", text[i:j]))
        i = j

    # Merge ("STR", a) ("SYM", "+") ("STR", b) concatenations cleanly
    merged: List[Tuple[str, str]] = []
    idx = 0
    m = len(tokens)
    while idx < m:
        if (
            tokens[idx][0] == "STR"
            and idx + 2 < m
            and tokens[idx + 1] == ("SYM", "+")
            and tokens[idx + 2][0] == "STR"
        ):
            combined = tokens[idx][1]
            idx += 1
            while idx + 1 < m and tokens[idx] == ("SYM", "+") and tokens[idx + 1][0] == "STR":
                combined += tokens[idx + 1][1]
                idx += 2
            merged.append(("STR", combined))
        else:
            merged.append(tokens[idx])
            idx += 1
    return merged


class _TokStream:
    def __init__(self, tokens: Sequence[Tuple[str, str]]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.n = len(tokens)

    def eof(self) -> bool:
        return self.pos >= self.n

    def peek(self, offset: int = 0) -> Optional[Tuple[str, str]]:
        idx = self.pos + offset
        return self.tokens[idx] if 0 <= idx < self.n else None

    def pop(self) -> Tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def match_sym(self, sym: str) -> bool:
        p = self.peek()
        if p == ("SYM", sym):
            self.pos += 1
            return True
        return False

    def skip_balanced(self, open_sym: str, close_sym: str) -> List[Tuple[str, str]]:
        out: List[Tuple[str, str]] = []
        if not self.match_sym(open_sym):
            return out
        depth = 1
        while not self.eof() and depth > 0:
            t = self.pop()
            if t == ("SYM", open_sym):
                depth += 1
                out.append(t)
            elif t == ("SYM", close_sym):
                depth -= 1
                if depth > 0:
                    out.append(t)
            else:
                out.append(t)
        return out


def _read_number_token(st: _TokStream) -> Optional[float]:
    sign = 1.0
    if st.match_sym("-"):
        sign = -1.0
    elif st.match_sym("+"):
        sign = 1.0
    p = st.peek()
    if p is None or p[0] not in ("WORD", "STR"):
        return None
    try:
        val = float(p[1])
        st.pop()
        return sign * val
    except ValueError:
        return None


def _parse_int_safe(raw: str, default: int = 0) -> int:
    try:
        return int(float(raw.strip()))
    except ValueError:
        return default


def _normalize_prop_type(raw_type: str) -> str:
    t = (raw_type or "string").strip().lower()
    if t in ("integer", "int"):
        return "integer"
    if t in ("float",):
        return "float"
    if t in ("choices",):
        return "choices"
    if t in ("flags",):
        return "flags"
    if t in ("angle",):
        return "angle"
    if t in ("color255", "color1", "color"):
        return "color"
    if t in ("target_source",):
        return "target_source"
    if t in ("target_destination",):
        return "target_destination"
    if t in ("sound",):
        return "sound"
    if t in ("studio", "sprite", "model"):
        return "model"
    return "string"


def _categorize_classname(classname: str, kind: str) -> str:
    low = classname.lower()
    if low in ("worldspawn", "func_group", "func_detail", "func_detail_wall", "func_detail_fence", "func_detail_illusionary"):
        return "World & Detail"
    if low.startswith(("info_player_", "info_gang_", "info_crash_", "info_vip_", "dm_", "ctf_", "power_")):
        return "Spawns & Modes"
    if low.startswith(("light", "junior", "rotating_light", "smoke_", "sfx_")):
        return "Lighting & FX"
    if low.startswith(("func_door", "func_plat", "func_lift", "func_train", "func_rotating", "func_button", "func_conveyor", "func_wall", "func_water", "func_explosive", "func_object", "func_areaportal", "func_killbox")):
        return "Doors & Movers"
    if low.startswith("trigger_"):
        return "Triggers"
    if low.startswith(("target_", "path_", "info_null", "info_notnull", "func_timer", "func_clock")):
        return "Targets & Logic"
    if low.startswith(("weapon_", "ammo_", "item_", "key_", "pistol_mod_", "hmg_mod_")):
        return "Weapons & Items"
    if low.startswith(("cast_", "ai_", "pawn_")):
        return "AI & Cast"
    if low.startswith(("props", "elements_", "misc_")):
        return "Props & World FX"
    if low.startswith(("monster_", "turret_")):
        return "Quake 2 Monsters"
    return "Brush Entities" if kind == "solid" else "Point Entities"


def parse_fgd_text(text: str) -> Dict[str, EntityClassDef]:
    """Parse an FGD text buffer and resolve all @BaseClass inheritance chains."""
    tokens = _tokenize_fgd(text)
    st = _TokStream(tokens)
    raw_defs: Dict[str, EntityClassDef] = {}
    order: List[str] = []

    while not st.eof():
        tok = st.peek()
        if tok is None or tok[0] != "AT":
            st.pop()
            continue
        directive = st.pop()[1].lower()
        if directive == "@include":
            if not st.eof():
                st.pop()
            continue
        if directive == "@mapsize":
            st.skip_balanced("(", ")")
            continue
        if directive not in ("@baseclass", "@solidclass", "@pointclass", "@npcclass", "@keyframeclass", "@moveclass", "@filterclass"):
            continue

        kind = "base" if directive == "@baseclass" else ("solid" if directive == "@solidclass" else "point")
        bases: List[str] = []
        bounds: Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]] = None
        color: Tuple[float, float, float] = (0.6, 0.6, 0.6)
        model_hint = ""

        # Parse class attributes until '='
        while not st.eof() and st.peek() != ("SYM", "="):
            p = st.peek()
            if p is None:
                break
            if p[0] == "WORD":
                attr_name = st.pop()[1].lower()
                if st.peek() == ("SYM", "("):
                    inner = st.skip_balanced("(", ")")
                    if attr_name == "base":
                        bases.extend(v for k, v in inner if k in ("WORD", "STR"))
                    elif attr_name == "size":
                        nums: List[float] = []
                        sub = _TokStream(inner)
                        while not sub.eof():
                            nv = _read_number_token(sub)
                            if nv is not None:
                                nums.append(nv)
                            else:
                                sub.pop()
                        if len(nums) >= 6:
                            bounds = ((nums[0], nums[1], nums[2]), (nums[3], nums[4], nums[5]))
                    elif attr_name == "color":
                        nums = []
                        sub = _TokStream(inner)
                        while not sub.eof():
                            nv = _read_number_token(sub)
                            if nv is not None:
                                nums.append(nv)
                            else:
                                sub.pop()
                        if len(nums) >= 3:
                            if max(nums[:3]) > 1.5:
                                color = (nums[0] / 255.0, nums[1] / 255.0, nums[2] / 255.0)
                            else:
                                color = (nums[0], nums[1], nums[2])
                    elif attr_name in ("studio", "model", "sprite"):
                        for k, v in inner:
                            if k == "STR" and (".md" in v.lower() or "/" in v or "\\" in v):
                                model_hint = v.lstrip(":")
                                break
            else:
                st.pop()

        if not st.match_sym("="):
            continue
        if st.eof():
            break
        cls_tok = st.pop()
        classname = cls_tok[1].strip()
        if not classname:
            continue

        desc = ""
        if st.match_sym(":"):
            if not st.eof() and st.peek()[0] in ("STR", "WORD"):
                desc = st.pop()[1].strip()

        props: Dict[str, PropertyDef] = {}
        sflags: List[FlagBit] = []

        if st.peek() == ("SYM", "["):
            body_toks = st.skip_balanced("[", "]")
            bst = _TokStream(body_toks)
            while not bst.eof():
                pt = bst.peek()
                if pt is None or pt[0] not in ("WORD", "STR"):
                    bst.pop()
                    continue
                pname = bst.pop()[1].strip()
                if not bst.match_sym("("):
                    continue
                ptype_toks = bst.skip_balanced("(", ")") if False else []
                # We already consumed '('; read until ')'
                pt_raw_parts: List[str] = []
                while not bst.eof() and bst.peek() != ("SYM", ")"):
                    pt_raw_parts.append(bst.pop()[1])
                bst.match_sym(")")
                ptype = _normalize_prop_type(" ".join(pt_raw_parts))

                # Optional readonly/report tokens before ':' or '='
                while not bst.eof() and bst.peek() not in (("SYM", ":"), ("SYM", "=")):
                    if bst.peek() and bst.peek()[0] == "WORD" and bst.peek()[1].lower() in ("readonly", "report"):
                        bst.pop()
                    else:
                        break

                plabel = pname
                pdefault = ""
                pdesc = ""
                if bst.match_sym(":"):
                    if not bst.eof() and bst.peek()[0] in ("STR", "WORD"):
                        plabel = bst.pop()[1].strip()
                    if bst.match_sym(":"):
                        if not bst.eof() and bst.peek() not in (("SYM", ":"), ("SYM", "=")):
                            if bst.peek() == ("SYM", "-"):
                                bst.pop()
                                if not bst.eof():
                                    pdefault = "-" + bst.pop()[1].strip()
                            else:
                                pdefault = bst.pop()[1].strip()
                        if bst.match_sym(":"):
                            if not bst.eof() and bst.peek()[0] in ("STR", "WORD"):
                                pdesc = bst.pop()[1].strip()

                choices: List[ChoiceItem] = []
                flags_list: List[FlagBit] = []
                if bst.match_sym("="):
                    if bst.peek() == ("SYM", "["):
                        inner_block = bst.skip_balanced("[", "]")
                        ist = _TokStream(inner_block)
                        while not ist.eof():
                            # Entry: <key> : "Label" [: <0|1>]
                            neg = ist.match_sym("-")
                            kt = ist.peek()
                            if kt is None or kt[0] not in ("WORD", "STR"):
                                ist.pop()
                                continue
                            kval = ("-" if neg else "") + ist.pop()[1].strip()
                            if not ist.match_sym(":"):
                                continue
                            lbl = ""
                            if not ist.eof() and ist.peek()[0] in ("STR", "WORD"):
                                lbl = ist.pop()[1].strip()
                            def_flag = False
                            if ist.match_sym(":"):
                                if not ist.eof():
                                    def_flag = _parse_int_safe(ist.pop()[1], 0) != 0
                                if ist.match_sym(":"):
                                    if not ist.eof():
                                        ist.pop()
                            if ptype == "flags":
                                bit_i = _parse_int_safe(kval, 0)
                                if bit_i > 0:
                                    flags_list.append(FlagBit(bit=bit_i, label=lbl, default=def_flag))
                            else:
                                choices.append(ChoiceItem(value=kval, label=lbl))

                if pname.lower() == "spawnflags" and ptype == "flags":
                    sflags.extend(flags_list)
                else:
                    props[pname] = PropertyDef(
                        name=pname,
                        prop_type=ptype,
                        label=plabel or pname,
                        default=pdefault,
                        description=pdesc,
                        choices=choices,
                        flags=flags_list,
                    )

        edef = EntityClassDef(
            classname=classname,
            kind=kind,
            category=_categorize_classname(classname, kind),
            description=desc,
            bases=bases,
            bounds=bounds,
            color=color,
            model_hint=model_hint,
            properties=props,
            spawnflags=sflags,
        )
        raw_defs[classname] = edef
        order.append(classname)

    # Resolve @BaseClass inheritance cleanly (supporting case-insensitive base lookup as TrenchBroom does)
    low_map = {k.lower(): k for k in raw_defs}
    resolved: Dict[str, EntityClassDef] = {}

    def _resolve(name: str, visiting: set[str]) -> EntityClassDef:
        if name in resolved:
            return resolved[name]
        cur = raw_defs[name]
        if name.lower() in visiting:
            return cur
        visiting.add(name.lower())

        merged_props: Dict[str, PropertyDef] = {}
        merged_sf: Dict[int, FlagBit] = {}
        eff_bounds = cur.bounds
        eff_color = cur.color
        eff_model = cur.model_hint

        for bname in cur.bases:
            real_b = low_map.get(bname.lower())
            if real_b is None:
                continue
            bdef = _resolve(real_b, visiting)
            for pk, pv in bdef.properties.items():
                merged_props[pk] = pv
            for sf in bdef.spawnflags:
                merged_sf[sf.bit] = sf
            if eff_bounds is None and bdef.bounds is not None:
                eff_bounds = bdef.bounds
            if eff_color == (0.6, 0.6, 0.6) and bdef.color != (0.6, 0.6, 0.6):
                eff_color = bdef.color
            if not eff_model and bdef.model_hint:
                eff_model = bdef.model_hint

        for pk, pv in cur.properties.items():
            merged_props[pk] = pv
        for sf in cur.spawnflags:
            merged_sf[sf.bit] = sf

        visiting.discard(name.lower())
        out = EntityClassDef(
            classname=cur.classname,
            kind=cur.kind,
            category=cur.category,
            description=cur.description,
            bases=list(cur.bases),
            bounds=eff_bounds,
            color=eff_color,
            model_hint=eff_model,
            properties=merged_props,
            spawnflags=sorted(merged_sf.values(), key=lambda f: f.bit),
        )
        resolved[name] = out
        return out

    out_public: Dict[str, EntityClassDef] = {}
    for cname in order:
        r = _resolve(cname, set())
        if r.kind != "base":
            out_public[r.classname] = r
    return out_public


def parse_fgd_file(path: Path) -> Dict[str, EntityClassDef]:
    """Load and parse a .fgd file from disk."""
    raw = Path(path).read_text(encoding="latin-1", errors="replace")
    return parse_fgd_text(raw)
