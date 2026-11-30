# -*- coding: utf-8 -*-
"""
Parsed VGI files -> feature tables (layers), without QGIS.

Output layers:
    areas    polygons of areal VGI layers (KLADPAR, UOV, BPEJ, NESULAD); one parcel = one feature
    lines    visible lines of all objects, split where the line key K changes
    symbols  single-point parts (map symbols, layer BODY, symbols next to parcel numbers)
    texts    &T texts (parcel numbers, place names) with height, font, anchor and angle
    points   boundary vertices that carry a point number (B, C) or height (Z); optional

Geometries are in EPSG:5514:
    polygon: [(outer, [holes]), ...]   ring = [(x, y), ...] closed
    line:    [(x, y), ...]
    point:   (x, y)
"""

import os
import re

from .vgi import (ZERO_AREA_PREFIX, build_polygons_ex, drawn_lines, parcis_to_label, polygon_area,
                  split_parcis)

LAYER_POLY = "areas"
LAYER_LINE = "lines"
LAYER_SYM = "symbols"
LAYER_TEXT = "texts"
LAYER_PT = "points"
LAYER_ORDER = (LAYER_POLY, LAYER_LINE, LAYER_SYM, LAYER_TEXT, LAYER_PT)
DEFAULT_LAYERS = (LAYER_POLY, LAYER_LINE, LAYER_SYM, LAYER_TEXT)
GEOM_OF = {LAYER_POLY: "polygon", LAYER_LINE: "line", LAYER_SYM: "point", LAYER_TEXT: "point",
           LAYER_PT: "point"}
LAYER_TITLES = {
    LAYER_POLY: "Areas (parcels)",
    LAYER_LINE: "Lines",
    LAYER_SYM: "Symbols",
    LAYER_TEXT: "Texts",
    LAYER_PT: "Numbered boundary points (B, C, T)",
}

# Areal layers verified on real exports: KLADPAR, UOV (KN/UO 860018 and 809519), BPEJ (BJ809519),
# NESULAD (KN809519_SPM).
DEFAULT_AREAL = ("KLADPAR", "UOV", "BPEJ", "NESULAD")

# attributes of a single vertex - not copied to lines, they are in the points layer
VERTEX_KEYS = ("B", "C", "T", "Z")
REGISTER = {"KLADPAR": "C", "UOV": "E"}
PARCEL_ATTR = {"KLADPAR": "PARCIS", "UOV": "UO"}

# Field types: 'str', 'int', 'float'. Codes (key, symbol, font, anchor ...) are integers when every value in
# the layer is an integer, otherwise text.
_INT_OR_STR = "int?"

_COMMON = [("source", "str"), ("ku", "str"), ("map", "str"), ("vgi_layer", "str"), ("obj_id", "str")]
_FIXED = {
    LAYER_POLY: _COMMON + [("register", "str"), ("parcis", "str"), ("parcel", "str"), ("base_no", "int"),
                           ("sub_no", "int"), ("parts", "int"), ("area_m2", "float"), ("text", "str"),
                           ("note", "str")],
    LAYER_LINE: _COMMON + [("key", _INT_OR_STR), ("parcel", "str"), ("after_text", "int"),
                           ("length_m", "float")],
    LAYER_SYM: _COMMON + [("symbol", _INT_OR_STR), ("scale", "float"), ("angle_gon", "float"),
                          ("rotation", "float"), ("key", _INT_OR_STR), ("parcel", "str")],
    LAYER_TEXT: _COMMON + [("text", "str"), ("height", "float"), ("font", _INT_OR_STR), ("anchor", _INT_OR_STR),
                           ("angle_gon", "float"), ("rotation", "float"), ("key", _INT_OR_STR), ("parcel", "str"),
                           ("map_scale", "int")],
    LAYER_PT: _COMMON + [("point_no", _INT_OR_STR), ("group_no", _INT_OR_STR), ("quality", _INT_OR_STR),
                         ("z", "float"), ("point_id", "str")],
}
# point / text attributes that have their own field
_POINT_KEYS = {
    LAYER_LINE: {"K": "key"},
    LAYER_SYM: {"S": "symbol", "M": "scale", "U": "angle_gon", "K": "key"},
    LAYER_TEXT: {"H": "height", "F": "font", "D": "anchor", "U": "angle_gon", "K": "key"},
}

STAT_KEYS = ("objects", "areas", "areas_failed", "areas_zero", "parts_merged", "rings_closed", "lines",
             "segments_duplicate", "symbols", "texts", "points")

_KU_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")


class Options(object):
    def __init__(self, areal=DEFAULT_AREAL, merge_parts=True, dedupe_lines=True,
                 skip_after_text=True, close_open=True):
        self.areal = tuple(t.upper() for t in areal)
        self.merge_parts = merge_parts
        self.dedupe_lines = dedupe_lines
        self.skip_after_text = skip_after_text
        self.close_open = close_open


class Layer(object):
    """Feature table of one geometry type. features = [(geometry, {field: value})]."""

    def __init__(self, name):
        self.name = name
        self.geom = GEOM_OF[name]
        self.features = []
        self._extra = []        # dynamic fields in the order of appearance

    def add(self, geom, attrs):
        fixed = dict(_FIXED[self.name])
        for k in attrs:
            if k not in self._extra and k not in fixed:
                self._extra.append(k)
        self.features.append((geom, attrs))

    def fields(self):
        """List of (name, type) with types 'str' / 'int' / 'float'."""
        out = []
        for name, typ in _FIXED[self.name] + [(k, "str") for k in self._extra]:
            if typ == _INT_OR_STR:
                typ = "int"
                for _g, a in self.features:
                    v = a.get(name)
                    if v is not None and not isinstance(v, int):
                        typ = "str"
                        break
            out.append((name, typ))
        return out

    def subset(self, vgi_layer):
        lay = Layer(self.name)
        for g, a in self.features:
            if a.get("vgi_layer") == vgi_layer:
                lay.add(g, a)
        return lay

    def vgi_layers(self):
        seen = []
        for _g, a in self.features:
            v = a.get("vgi_layer")
            if v not in seen:
                seen.append(v)
        return seen


def gon_to_qgis_rotation(u):
    """VGI angle in gon, counter-clockwise -> QGIS rotation in degrees, clockwise."""
    if u is None:
        return None
    return round((-u * 0.9) % 360.0, 4)


def _num(v, cast):
    if v is None:
        return None
    try:
        return cast(str(v).replace(",", "."))
    except ValueError:
        return None


def _code(v):
    """A code (K, S, F, D ...): an integer when possible, otherwise the original text."""
    if v is None:
        return None
    try:
        return int(str(v))
    except ValueError:
        return str(v)


def _field_name(key, taken):
    name = re.sub(r"[^a-z0-9_]", "_", key.lower())[:10] or "attr"
    if name in taken:
        name = ("a_" + name)[:10]
    return name


def ku_of(vf, obj=None):
    """Code of the cadastral territory: attribute KU of the object, else 6 digits of the &V name or file name."""
    if obj is not None and obj.attrs.get("KU"):
        return obj.attrs["KU"]
    for s in (vf.name, os.path.basename(vf.path)):
        m = _KU_RE.search(s or "")
        if m:
            return m.group(1)
    return ""


def _obj_attrs(obj, layer):
    """&A attributes of the object as dynamic fields (the parcel number has its own fields)."""
    fixed = dict(_FIXED[layer])
    out = {}
    skip = {"KU"}   # the territory code is in field ku
    if layer == LAYER_POLY:
        skip.update(PARCEL_ATTR.values())
    for k, v in obj.attrs.items():
        if k in skip:
            continue
        out[_field_name(k, fixed)] = v
    return out


def _point_attrs(attrs, layer, taken):
    """Point attributes: known keys go to fixed fields, the others (E, G, P ...) to dynamic fields."""
    out = {}
    known = _POINT_KEYS.get(layer, {})
    for k, v in attrs.items():
        if k in known or (layer == LAYER_LINE and k in VERTEX_KEYS):
            continue
        name = _field_name(k, taken)
        if name in taken:
            name = _field_name("b_" + k, taken)
        out[name] = v
    return out


def _parcel(obj):
    attr = PARCEL_ATTR.get(obj.typ)
    if attr is None:
        for a in ("PARCIS", "UO"):
            if a in obj.attrs:
                attr = a
                break
    if attr is None or attr not in obj.attrs:
        return None, None
    raw = obj.attrs[attr]
    return raw, split_parcis(raw)


def _base(vf, obj):
    return {
        "source": os.path.basename(vf.path) if vf.path else vf.name,
        "ku": ku_of(vf, obj),
        "map": vf.meta.get("MAPA", ""),
        "vgi_layer": obj.typ,
        "obj_id": obj.oid,
    }


def _line_length(pts):
    s = 0.0
    for i in range(1, len(pts)):
        s += ((pts[i][0] - pts[i - 1][0]) ** 2 + (pts[i][1] - pts[i - 1][1]) ** 2) ** 0.5
    return s


def _seg_key(a, b):
    ka = (int(round(a[0] * 100)), int(round(a[1] * 100)))
    kb = (int(round(b[0] * 100)), int(round(b[1] * 100)))
    return (ka, kb) if ka < kb else (kb, ka)


class Result(object):
    def __init__(self):
        self.layers = dict((n, Layer(n)) for n in LAYER_ORDER)
        self.log = []        # lines for the report (information)
        self.warnings = []   # warnings
        self.stats = dict((k, 0) for k in STAT_KEYS)


def extract(vgi_files, options=None):
    """VgiFile[] -> Result with the layers areas, lines, symbols, texts and points."""
    opt = options or Options()
    res = Result()
    st = res.stats

    for vf in vgi_files:
        fname = os.path.basename(vf.path) if vf.path else vf.name
        types = vf.types()
        res.log.append("%s: %s, MAPA=%s, KVALITA=%s, encoding %s, objects %d (%s)" % (
            fname, vf.name, vf.meta.get("MAPA", "?"), vf.meta.get("KVALITA", "?"), vf.encoding or "?",
            len(vf.objects), ", ".join("%s %d" % kv for kv in sorted(types.items()))))
        for w in vf.warnings:
            res.warnings.append("%s: %s" % (fname, w))
        st["objects"] += len(vf.objects)

        merged = {}           # (vgi_layer, parcis) -> index of the feature in areas
        seen_points = {}      # coordinate key -> index of the feature in points
        seen_segments = {}    # vgi_layer -> set of segments (removal of duplicate edges)

        for obj in vf.objects:
            base = _base(vf, obj)
            oattr_line = _obj_attrs(obj, LAYER_LINE)
            raw, kp = _parcel(obj)
            label = parcis_to_label(raw) if raw is not None else None

            # --- areas ---
            if obj.typ in opt.areal:
                polys, errors, notes = build_polygons_ex(obj, opt.skip_after_text, opt.close_open)
                st["rings_closed"] += sum(1 for n in notes if n.startswith("ring closed"))
                if not polys:
                    zero = any(e.startswith(ZERO_AREA_PREFIX) for e in errors)
                    st["areas_zero" if zero else "areas_failed"] += 1
                    res.warnings.append("%s: %s %s (%s) - %s: %s" % (
                        fname, obj.typ, obj.oid, label or _first_attr(obj) or "-",
                        "object without area" if zero else "area not built", "; ".join(errors)))
                else:
                    a = dict(base)
                    a.update({
                        "register": REGISTER.get(obj.typ, ""),
                        "parcis": raw,
                        "parcel": label,
                        "base_no": kp[0] if kp else None,
                        "sub_no": kp[1] if kp else None,
                        "parts": 1,
                        "area_m2": round(sum(polygon_area(p) for p in polys), 2),
                        "text": obj.texts[0][2] if obj.texts else None,
                        "note": "; ".join(notes + errors) or None,
                    })
                    a.update(_obj_attrs(obj, LAYER_POLY))
                    lay = res.layers[LAYER_POLY]
                    key = (obj.typ, raw)
                    # only numbered parcels are registered for merging (not the null object 0.000)
                    if opt.merge_parts and key in merged:
                        g, prev = lay.features[merged[key]]
                        g.extend(polys)
                        prev["parts"] += 1
                        prev["obj_id"] = "%s,%s" % (prev["obj_id"], obj.oid)
                        prev["area_m2"] = round(prev["area_m2"] + a["area_m2"], 2)
                        if a["note"]:
                            prev["note"] = "; ".join(x for x in (prev["note"], a["note"]) if x)
                        st["parts_merged"] += 1
                    else:
                        if raw is not None and kp and kp[0] != 0:
                            merged[key] = len(lay.features)
                        lay.add(list(polys), a)
                        st["areas"] += 1

            # --- lines ---
            seg_seen = seen_segments.setdefault(obj.typ, set())
            for pts, pattrs, after in _lines_of(obj):
                runs = [pts]
                if opt.dedupe_lines:
                    runs = []
                    cur = []
                    for i in range(1, len(pts)):
                        k = _seg_key(pts[i - 1], pts[i])
                        if k in seg_seen:
                            st["segments_duplicate"] += 1
                            if len(cur) >= 2:
                                runs.append(cur)
                            cur = []
                            continue
                        seg_seen.add(k)
                        if not cur:
                            cur = [pts[i - 1]]
                        cur.append(pts[i])
                    if len(cur) >= 2:
                        runs.append(cur)
                for run in runs:
                    a = dict(base)
                    a.update({"key": _code(pattrs.get("K")), "parcel": label,
                              "after_text": 1 if after else 0, "length_m": round(_line_length(run), 2)})
                    a.update(oattr_line)
                    a.update(_point_attrs(pattrs, LAYER_LINE, set(a)))
                    res.layers[LAYER_LINE].add(run, a)
                    st["lines"] += 1

            # --- numbered boundary points ---
            for p in obj.paths:
                group = None
                for x, y, _fl, pattrs in p:
                    group = pattrs.get("B", group)
                    if not any(k in pattrs for k in ("B", "C", "Z")):
                        continue
                    key = (int(round(x * 100)), int(round(y * 100)))
                    c = _code(pattrs.get("C"))
                    if key in seen_points:
                        prev = res.layers[LAYER_PT].features[seen_points[key]][1]
                        if prev["point_no"] is None and c is not None:
                            prev.update({"point_no": c, "group_no": _code(group),
                                         "point_id": _full_number(group, c)})
                        continue
                    a = dict(base)
                    a.update({"point_no": c, "group_no": _code(group),
                              "quality": _code(pattrs.get("T", vf.default_quality)),
                              "z": _num(pattrs.get("Z"), float),
                              "point_id": _full_number(group, c)})
                    seen_points[key] = len(res.layers[LAYER_PT].features)
                    res.layers[LAYER_PT].add((x, y), a)
                    st["points"] += 1

            # --- symbols ---
            for x, y, sattrs in obj.symbols:
                u = _num(sattrs.get("U"), float)
                a = dict(base)
                a.update({"symbol": _code(sattrs.get("S")), "scale": _num(sattrs.get("M"), float),
                          "angle_gon": u, "rotation": gon_to_qgis_rotation(u),
                          "key": _code(sattrs.get("K")), "parcel": label})
                a.update(_obj_attrs(obj, LAYER_SYM))
                a.update(_point_attrs(sattrs, LAYER_SYM, set(a)))
                res.layers[LAYER_SYM].add((x, y), a)
                st["symbols"] += 1

            # --- texts ---
            for x, y, text, tattrs in obj.texts:
                u = _num(tattrs.get("U"), float)
                a = dict(base)
                a.update({"text": text, "height": _num(tattrs.get("H"), float), "font": _code(tattrs.get("F")),
                          "anchor": _code(tattrs.get("D")), "angle_gon": u, "rotation": gon_to_qgis_rotation(u),
                          "key": _code(tattrs.get("K")), "parcel": label,
                          "map_scale": _num(vf.meta.get("MIERKA"), int)})
                a.update(_obj_attrs(obj, LAYER_TEXT))
                a.update(_point_attrs(tattrs, LAYER_TEXT, set(a)))
                res.layers[LAYER_TEXT].add((x, y), a)
                st["texts"] += 1

        for p in vf.points:
            # points from &B records (not seen in the verified exports)
            a = {"source": fname, "ku": ku_of(vf), "map": vf.meta.get("MAPA", ""), "vgi_layer": "&B",
                 "obj_id": None}
            res.layers[LAYER_SYM].add((p[0], p[1]), a)
            st["symbols"] += 1
    return res


def _first_attr(obj):
    for k, v in obj.attrs.items():
        return "%s=%s" % (k, v)
    return None


def _full_number(group, num):
    """Full point number: group (B) and number (C), e.g. 990464-962."""
    if num is None:
        return None
    return "%s-%s" % (group, num) if group is not None else str(num)


def _lines_of(obj):
    """(line, attributes, after_text) for every visible line of the object."""
    after_text = obj.after_text or [False] * len(obj.paths)
    for p, after in zip(obj.paths, after_text):
        for pts, pattrs in drawn_lines(obj, paths=[p]):
            yield pts, pattrs, after
