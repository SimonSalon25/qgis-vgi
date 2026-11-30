# -*- coding: utf-8 -*-
"""
Reader of the VGI exchange format (vector cadastral map of Slovakia, KOKEŠ system), without QGIS.

Original reader: Tomáš Minich (QGIS plugin KN Vyrovnanie 0.6.0, core/vgi.py).
Extended for this plugin: point attributes (K, S, B, C, T ...), texts with height, font, anchor and angle,
values with spaces, encoding detection per line, repair of double-encoded texts, extent &R, &B points,
splitting of self-touching rings, zero-area objects and a list of warnings.

VGI structure (STU textbook and real cadastral exports):
    &V <name> YX CM 0 0 q      header (coordinate order YX/XY; q = default quality code T)
    &R ymin xmin ymax xmax     extent
    &B KEY=value               file metadata (MAPA, KVALITA, POPIS, MIERKA, AKTUAL ...)
    &O LAYER id                start of an object (KLADPAR, UOV, ZAPPAR, KATUZ, BPEJ ...)
    &A KEY=value               object attribute (PARCIS, UO, KU, BJ ...)
    &L P y x K=..              start of a part (P = pen down at the first point)
       L y x                   visible segment
      NL y x                   invisible move (to an inner ring)
       P y x                   new single point (layer BODY)
    &T y x 'text' H= F= D= U=  text (parcel number, place name)
    &K                         end of file

VGI coordinates are positive S-JTSK (Y, X). EPSG:5514 (Krovak East-North) has E = -Y, N = -X.
All coordinates in a VgiFile are in EPSG:5514.
"""

import re

ENCODING_LABELS = {
    "utf-8": "UTF-8",
    "cp1250": "Windows-1250",
    "cp852": "CP852 (DOS Latin 2)",
    "iso8859_2": "ISO-8859-2",
}
_SK_LETTERS = set("áäčďéíĺľňóôŕšťúýžÁÄČĎÉÍĹĽŇÓÔŔŠŤÚÝŽ")

_KV_RE = re.compile(r"""([A-Za-z_][A-Za-z0-9_]*)=("[^"]*"|'[^']*'|\S+)""")
_KV_START_RE = re.compile(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=")
_TEXT_RE = re.compile(r"""^&T\s+(\S+)\s+(\S+)\s+(['"])(.*)\3(.*)$""")
_POINT_CODES = ("P", "L", "NL", "N")
MOJIBAKE_KEY = "cp852->utf-8"


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
        return v[1:-1]
    return v


def parse_kv(text):
    """KEY=value pairs of a point or text (value up to the next space, or quoted)."""
    return dict((k.upper(), _unquote(v)) for k, v in _KV_RE.findall(text or ""))


def parse_kv_rest(text):
    """
    KEY=value pairs of an &A / &B record: the value runs to the next KEY= or to the end of the line,
    so it may contain spaces ('HKU=CESKA REPUBLIKA', 'VB=Z 2898/15', 'AKTUAL=30.12.2025   13:08:29').
    """
    text = text or ""
    starts = list(_KV_START_RE.finditer(text))
    out = {}
    for i, m in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        out[m.group(1).upper()] = _unquote(text[m.end():end])
    return out


class VgiObject(object):
    __slots__ = ("typ", "oid", "attrs", "paths", "after_text", "texts", "symbols", "line_no")

    def __init__(self, typ, oid, line_no=0):
        self.typ = typ
        self.oid = oid
        self.line_no = line_no
        self.attrs = {}
        # paths: list of parts; part = list of (x, y, flag, attrs) in EPSG:5514
        # flag: 'P' start, 'L' visible segment, 'N' invisible move
        self.paths = []
        self.after_text = []  # per part: did it start after an &T record (symbols, number leaders)?
        self.texts = []       # (x, y, text, attrs)
        self.symbols = []     # (x, y, attrs) - single-point parts (map symbols)


class VgiFile(object):
    def __init__(self):
        self.path = ""
        self.name = ""
        self.order = "YX"
        self.header = []              # remaining items of &V
        self.default_quality = None   # last item of &V (quality code T for points without T)
        self.extent = None            # (xmin, ymin, xmax, ymax) in EPSG:5514
        self.meta = {}
        self.objects = []
        self.points = []              # (x, y, attrs) from &B records without KEY=value
        self.encoding = ""
        self.encoding_stats = {}
        self.warnings = []

    def types(self):
        out = {}
        for o in self.objects:
            out[o.typ] = out.get(o.typ, 0) + 1
        return out


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------

def _score(text):
    """
    Plausibility of Slovak text: letters of the Slovak alphabet score plus, other non-ASCII characters
    minus. An upper-case letter between lower-case ones ('SvrŔinovec' from cp852 instead of
    'Svrčinovec' from cp1250) is penalised too.
    """
    sc = 0
    n = len(text)
    for i, ch in enumerate(text):
        if ord(ch) < 128:
            continue
        if ch in _SK_LETTERS:
            sc += 2
            if ch.isupper():
                prev_low = i > 0 and text[i - 1].isalpha() and text[i - 1].islower()
                next_low = i + 1 < n and text[i + 1].isalpha() and text[i + 1].islower()
                if prev_low and next_low:
                    sc -= 4
        elif ch.isalpha():
            sc -= 1
        else:
            sc -= 3
    return sc


def decode_line(raw_line):
    """
    Encoding of one line that is neither ASCII nor UTF-8.
    A KN export may hold &T texts in cp852 and attributes in cp1250 in the same file (verified on
    KN860018_1_1.vgi), so the decision is made per line. On a tie the record type decides:
    &T -> cp852, other records -> cp1250.
    """
    prefer = "cp852" if raw_line.lstrip()[:2].upper() == b"&T" else "cp1250"
    cands = []
    for enc in ("cp1250", "cp852"):
        try:
            txt = raw_line.decode(enc)
        except UnicodeDecodeError:
            continue
        cands.append((_score(txt), 1 if enc == prefer else 0, enc, txt))
    if not cands:
        return raw_line.decode("cp1250", errors="replace"), "cp1250"
    cands.sort(reverse=True)
    return cands[0][3], cands[0][2]


def _remojibake(line):
    """'Lazźekova Łboźka' -> 'Lazčekova úbočka': cp852 bytes read as cp1250 and stored as UTF-8."""
    try:
        return line.encode("cp1250").decode("cp852")
    except UnicodeError:
        return None


def repair_mojibake(text):
    """
    Repair of double-encoded texts in files that are valid UTF-8.
    Verified on KN809519_1_2.vgi and KN809519_3_2_T.vgi (2026 export): every &T text with diacritics was
    cp852 -> (read as cp1250) -> UTF-8. The decision is made for the whole file, separately for &T records
    and other lines, by the sum of Slovak-letter scores, so that single ambiguous lines
    ('Vyhĺany' / 'Vyhňany') follow the majority. Returns (text, number of repaired lines).
    """
    lines = text.split("\n")
    groups = {True: [], False: []}   # is it an &T record?
    for i, ln in enumerate(lines):
        if any(ord(ch) > 127 for ch in ln):
            fixed = _remojibake(ln)
            if fixed is not None:
                groups[ln.lstrip()[:2].upper() == "&T"].append((i, ln, fixed))
    n = 0
    for items in groups.values():
        if not items:
            continue
        before = sum(_score(ln) for _i, ln, _f in items)
        after = sum(_score(f) for _i, _ln, f in items)
        if after > before:
            for i, _ln, fixed in items:
                lines[i] = fixed
                n += 1
    return "\n".join(lines), n


def read_text(path, encoding=None):
    """
    Read a VGI file as text. encoding=None -> automatic detection.
    Returns (text, description of the encoding, statistics {encoding: number of non-ASCII lines}).
    """
    with open(path, "rb") as f:
        raw = f.read()
    return decode_bytes(raw, encoding)


def decode_bytes(raw, encoding=None):
    if encoding:
        return raw.decode(encoding, errors="replace"), encoding, {}
    try:
        return raw.decode("ascii"), "ASCII", {}
    except UnicodeDecodeError:
        pass
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        text, n_fixed = repair_mojibake(text)
        if n_fixed:
            return (text, "utf-8 (texts repaired from cp852: %d lines)" % n_fixed,
                    {"utf-8": 0, MOJIBAKE_KEY: n_fixed})
        return text, "utf-8", {}
    stats = {}
    out = []
    for raw_line in raw.split(b"\n"):
        try:
            out.append(raw_line.decode("ascii"))
            continue
        except UnicodeDecodeError:
            pass
        txt, enc = decode_line(raw_line)
        stats[enc] = stats.get(enc, 0) + 1
        out.append(txt)
    desc = " + ".join("%s (%d lines)" % (ENCODING_LABELS.get(k, k), v)
                      for k, v in sorted(stats.items(), key=lambda kv: -kv[1]))
    return "\n".join(out), desc or "cp1250", stats


def _to5514(a, b, order):
    """VGI coordinates -> EPSG:5514."""
    if order == "XY":
        y, x = b, a
    else:
        y, x = a, b
    # VGI has positive Y, X; negative values are already EPSG:5514 (zero counts as positive)
    if y >= 0 and x >= 0:
        return -y, -x
    return y, x


def _float(s):
    return float(s.replace(",", "."))


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def _parse_points(tokens):
    """
    Points of a line from its tokens: [code, y, x, KEY=value ...]*.
    Returns a list of (code, a, b, attrs). A line may hold several points.
    """
    out = []
    i = 0
    n = len(tokens)
    while i < n:
        code = tokens[i].upper()
        if code not in _POINT_CODES or i + 2 >= n:
            i += 1
            continue
        try:
            a = _float(tokens[i + 1])
            b = _float(tokens[i + 2])
        except ValueError:
            i += 1
            continue
        i += 3
        attrs = {}
        while i < n and tokens[i].upper() not in _POINT_CODES:
            m = _KV_RE.fullmatch(tokens[i])
            if m:
                attrs[m.group(1).upper()] = _unquote(m.group(2))
            i += 1
        out.append((code, a, b, attrs))
    return out


def parse_vgi_text(text, path=""):
    """Parse VGI text and return a VgiFile with coordinates in EPSG:5514."""
    vf = VgiFile()
    vf.path = path
    cur = None
    cur_path = None
    last = None   # last record (&A, &B, &L, &T ...) for continuation lines
    n_bad = 0

    for line_no, line in enumerate(text.splitlines(), 1):
        s = line.strip().strip("\x1a")
        if not s:
            continue
        if s.startswith("&"):
            tag = s[:2].upper()
            last = tag
            rest = s[2:].strip()
            if tag == "&V":
                parts = rest.split()
                if parts:
                    vf.name = parts[0]
                if len(parts) > 1 and parts[1].upper() in ("YX", "XY"):
                    vf.order = parts[1].upper()
                vf.header = parts[1:]
                if len(parts) > 2 and parts[-1].isdigit():
                    vf.default_quality = parts[-1]
                cur_path = None
            elif tag == "&R":
                parts = rest.split()
                try:
                    v = [_float(p) for p in parts[:4]]
                    x1, y1 = _to5514(v[0], v[1], vf.order)
                    x2, y2 = _to5514(v[2], v[3], vf.order)
                    vf.extent = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
                except (ValueError, IndexError):
                    vf.warnings.append("line %d: unreadable extent &R" % line_no)
            elif tag == "&B":
                kv = parse_kv_rest(rest)
                if kv:
                    vf.meta.update(kv)
                else:
                    parts = rest.split()
                    try:
                        x, y = _to5514(_float(parts[0]), _float(parts[1]), vf.order)
                        vf.points.append((x, y, {"RAW": " ".join(parts[2:])}))
                    except (ValueError, IndexError):
                        vf.warnings.append("line %d: unreadable record &B" % line_no)
            elif tag == "&O":
                parts = rest.split()
                typ = parts[0].upper() if parts else "?"
                oid = parts[1] if len(parts) > 1 else str(len(vf.objects) + 1)
                cur = VgiObject(typ, oid, line_no)
                vf.objects.append(cur)
                cur_path = None
            elif tag == "&A":
                if cur is not None:
                    cur.attrs.update(parse_kv_rest(rest))
            elif tag == "&L":
                if cur is None:
                    continue
                toks = rest.split()
                if toks and toks[0].upper() not in _POINT_CODES and cur_path is not None:
                    # variant '&L y x' as a continuation of the part (not seen in real exports)
                    pts = _parse_points(["L"] + toks)
                    for code, a, b, attrs in pts:
                        cur_path = _add_point(cur, cur_path, code, a, b, attrs, vf.order, first=False)
                    if not pts:
                        n_bad += 1
                    continue
                pts = _parse_points(toks)
                if not pts:
                    n_bad += 1
                    cur_path = None
                    continue
                cur_path = None
                for code, a, b, attrs in pts:
                    cur_path = _add_point(cur, cur_path, code, a, b, attrs, vf.order, first=cur_path is None)
            elif tag == "&T":
                cur_path = None
                if cur is None:
                    continue
                m = _TEXT_RE.match(s)
                if m:
                    try:
                        x, y = _to5514(_float(m.group(1)), _float(m.group(2)), vf.order)
                        cur.texts.append((x, y, m.group(4).strip(), parse_kv(m.group(5))))
                    except ValueError:
                        n_bad += 1
                else:
                    n_bad += 1
            elif tag == "&K":
                break
            continue

        # continuation line
        first_tok = s.split(None, 1)[0].upper()
        if cur_path is not None and cur is not None and first_tok in _POINT_CODES:
            pts = _parse_points(s.split())
            if not pts:
                n_bad += 1
            for code, a, b, attrs in pts:
                cur_path = _add_point(cur, cur_path, code, a, b, attrs, vf.order, first=False)
            continue
        if last == "&A" and cur is not None:
            cur.attrs.update(parse_kv_rest(s))
            continue
        if last == "&B":
            vf.meta.update(parse_kv_rest(s))
            continue
        if last == "&T" and cur is not None and cur.texts:
            # attributes of a text on their own line, e.g. '\tK=1' (KN809519_1_2.vgi)
            cur.texts[-1][3].update(parse_kv(s))
            continue
        n_bad += 1

    if n_bad:
        vf.warnings.append("unreadable lines: %d" % n_bad)

    # single-point parts are map symbols, not boundaries
    for o in vf.objects:
        keep = []
        keep_after = []
        for p, after in zip(o.paths, o.after_text):
            if len(p) == 1:
                x, y, _fl, attrs = p[0]
                o.symbols.append((x, y, attrs))
            else:
                keep.append(p)
                keep_after.append(after)
        o.paths = keep
        o.after_text = keep_after
    return vf


def _add_point(obj, cur_path, code, a, b, attrs, order, first):
    """
    Add a point. 'P' always starts a new part, also on a continuation line
    (layer BODY: '   P y x K=1 S=1310', verified on KN860018_1_1.vgi).
    'NL'/'N' is an invisible move within the part, 'L' a visible segment.
    """
    x, y = _to5514(a, b, order)
    if first or code == "P" or cur_path is None:
        cur_path = [(x, y, "P", attrs)]
        obj.paths.append(cur_path)
        obj.after_text.append(bool(obj.texts))
        return cur_path
    flag = "N" if code in ("NL", "N") else "L"
    cur_path.append((x, y, flag, attrs))
    return cur_path


def parse_vgi(path, encoding=None):
    """Read a VGI file and return a VgiFile with objects in EPSG:5514."""
    text, enc, stats = read_text(path, encoding)
    vf = parse_vgi_text(text, path)
    vf.encoding = enc
    vf.encoding_stats = stats
    if len(stats) > 1 and MOJIBAKE_KEY not in stats:
        vf.warnings.append("mixed encodings in one file: %s" % enc)
    if stats.get(MOJIBAKE_KEY):
        vf.warnings.append("texts were double-encoded by the export (cp852 read as cp1250, stored as UTF-8) - "
                           "repaired lines: %d" % stats[MOJIBAKE_KEY])
    return vf


# ---------------------------------------------------------------------------
# Polygons
# ---------------------------------------------------------------------------

MIN_RING_AREA = 0.0001   # m2 (1 cm2); a smaller ring is degenerate (spike, edge drawn there and back)

ERR_NO_EDGES = "no edges"
ERR_IDENTICAL = "zero area (all points identical)"
ERR_THERE_AND_BACK = "zero area (boundary drawn there and back)"
ERR_ZERO_RING = "zero area (ring without area)"
ERR_NOT_CLOSED = "boundary not closed (%d points)"
ERR_NO_RING = "no closed ring"
ERR_HOLE = "hole without an outer ring"
NOTE_CLOSED = "ring closed by an added edge"
NOTE_SMALL = "zero-area rings dropped: %d"
ZERO_AREA_PREFIX = "zero area"


def _key(x, y):
    return (int(round(x * 100.0)), int(round(y * 100.0)))


def ring_area(ring):
    """Signed area (shoelace); ring is a list of (x, y), closed or not."""
    n = len(ring)
    if n < 3:
        return 0.0
    a = 0.0
    x0, y0 = ring[0][0], ring[0][1]
    for i in range(1, n - 1):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[i + 1][0], ring[i + 1][1]
        a += (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    return a / 2.0


def point_in_ring(x, y, ring):
    """Ray casting. Points on an edge may give either result."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if (yi > y) != (yj > y):
            xc = xi + (y - yi) * (xj - xi) / (yj - yi)
            if x < xc:
                inside = not inside
        j = i
    return inside


def _ring_inside(inner, outer):
    """Is ring inner inside ring outer? Majority vote of the vertices that are not on outer."""
    okeys = set(_key(p[0], p[1]) for p in outer)
    votes_in = votes_out = 0
    pts = inner[:-1] if len(inner) > 1 and inner[0] == inner[-1] else inner
    for x, y in pts:
        if _key(x, y) in okeys:
            continue
        if point_in_ring(x, y, outer):
            votes_in += 1
        else:
            votes_out += 1
        if votes_in + votes_out >= 7:
            break
    if votes_in + votes_out == 0:
        # all vertices lie on outer - test the midpoint of the first edge
        (x1, y1), (x2, y2) = pts[0], pts[1 % len(pts)]
        return point_in_ring((x1 + x2) / 2.0, (y1 + y2) / 2.0, outer)
    return votes_in > votes_out


def boundary_paths(obj, skip_after_text=True):
    """
    Parts of an object that form the boundary of its area.
    Parts with a symbol (S= on the first point) are left out, and with skip_after_text also parts after the
    &T record (leaders and symbols of the parcel number), if the object has a boundary before &T.
    """
    cand = []
    for p, after in zip(obj.paths, obj.after_text or [False] * len(obj.paths)):
        if "S" in p[0][3]:
            continue
        cand.append((p, after))
    if skip_after_text and any(not a for _p, a in cand):
        cand = [(p, a) for p, a in cand if not a]
    return [p for p, _a in cand]


def drawn_edges(obj, paths=None):
    """Visible segments of the object (or of the given parts) as ((x1, y1), (x2, y2))."""
    edges = []
    for p in (obj.paths if paths is None else paths):
        for i in range(1, len(p)):
            if p[i][2] == "L":
                a = (p[i - 1][0], p[i - 1][1])
                b = (p[i][0], p[i][1])
                if _key(*a) != _key(*b):
                    edges.append((a, b))
    return edges


def drawn_lines(obj, split_on_key=True, paths=None):
    """
    Visible parts as a list of (polyline, attrs).
    polyline = list of (x, y); attrs = attributes of the first point with the valid line key K.
    With split_on_key=True the line is split where the line key K changes.
    """
    out = []
    for p in (obj.paths if paths is None else paths):
        cur = []
        cur_attrs = {}
        key = None
        for i, (x, y, fl, attrs) in enumerate(p):
            new_key = attrs.get("K", key)
            if fl == "L" and i > 0:
                if split_on_key and cur and new_key != key and "K" in attrs:
                    # the new key applies from this segment on
                    if len(cur) >= 2:
                        out.append((cur, cur_attrs))
                    cur = [cur[-1]]
                    cur_attrs = dict(cur_attrs)
                    cur_attrs["K"] = new_key
                if not cur:
                    cur = [(p[i - 1][0], p[i - 1][1])]
                    cur_attrs = dict(p[i - 1][3])
                    if new_key is not None:
                        cur_attrs["K"] = new_key
                cur.append((x, y))
            else:
                if len(cur) >= 2:
                    out.append((cur, cur_attrs))
                cur = []
            key = new_key
        if len(cur) >= 2:
            out.append((cur, cur_attrs))
    return out


def _split_at_repeats(ring):
    """
    Split a closed ring (list of keys, first = last) that passes the same vertex more than once into simple
    rings. Handles a hole touching the outer boundary and two parts joined in one point (otherwise GEOS
    reports 'Ring self-intersection' - verified on KN/UO 809519).
    """
    out = []
    stack = []
    pos = {}
    for k in ring[:-1]:
        if k in pos:
            j = pos[k]
            loop = stack[j:] + [k]
            for q in stack[j + 1:]:
                pos.pop(q, None)
            del stack[j + 1:]
            out.append(loop)
        else:
            pos[k] = len(stack)
            stack.append(k)
    if len(stack) >= 3:
        out.append(stack + [stack[0]])
    return out


def build_polygons(obj):
    """
    Build polygons from the visible edges of an object.
    Returns (polygons, errors); polygon = (outer, [holes]); ring = closed list of (x, y).
    """
    polys, errors, _notes = build_polygons_ex(obj)
    return polys, errors


def build_polygons_ex(obj, skip_after_text=True, close_open=True):
    """Like build_polygons, also returns notes (e.g. a ring closed by an added edge): (polygons, errors, notes)."""
    notes = []
    paths = boundary_paths(obj, skip_after_text)
    edges = drawn_edges(obj, paths)
    if not edges:
        if paths:
            # e.g. BPEJ 5 in BJ809519.vgi: four identical points
            return [], [ERR_IDENTICAL], notes
        return [], [ERR_NO_EDGES], notes

    # edges drawn an even number of times (there and back) cancel out
    count = {}
    coord = {}
    for a, b in edges:
        ka, kb = _key(*a), _key(*b)
        coord[ka] = a
        coord[kb] = b
        k = (ka, kb) if ka < kb else (kb, ka)
        count[k] = count.get(k, 0) + 1

    if close_open:
        # an open part whose both ends dangle (degree 1) gets a closing edge
        deg = {}
        for (ka, kb), c in count.items():
            if c % 2 == 1:
                deg[ka] = deg.get(ka, 0) + 1
                deg[kb] = deg.get(kb, 0) + 1
        for p in paths:
            vis = [i for i in range(1, len(p)) if p[i][2] == "L"]
            if len(vis) < 2:
                continue
            k0 = _key(p[0][0], p[0][1])
            k1 = _key(p[-1][0], p[-1][1])
            if k0 == k1 or deg.get(k0) != 1 or deg.get(k1) != 1:
                continue
            k = (k0, k1) if k0 < k1 else (k1, k0)
            count[k] = count.get(k, 0) + 1
            deg[k0] = deg[k1] = 2
            notes.append(NOTE_CLOSED)

    uedges = [k for k, c in count.items() if c % 2 == 1]
    if not uedges:
        # all edges cancelled - the object has no area (e.g. degenerate BPEJ objects in BJ809519.vgi)
        return [], [ERR_THERE_AND_BACK], notes

    adj = {}
    for idx, (ka, kb) in enumerate(uedges):
        adj.setdefault(ka, []).append(idx)
        adj.setdefault(kb, []).append(idx)

    used = [False] * len(uedges)
    rings = []
    errors = []
    for start_idx in range(len(uedges)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        ka, kb = uedges[start_idx]
        ring = [ka, kb]
        cur = kb
        ok = False
        guard = 0
        while guard < len(uedges) + 2:
            guard += 1
            if cur == ka:
                ok = True
                break
            nxt = None
            for e in adj.get(cur, ()):
                if not used[e]:
                    nxt = e
                    break
            if nxt is None:
                break
            used[nxt] = True
            a, b = uedges[nxt]
            cur = b if a == cur else a
            ring.append(cur)
        if ok and len(ring) >= 4:
            for sub in _split_at_repeats(ring):
                if len(sub) >= 4:
                    rings.append([coord[k] for k in sub])
        else:
            errors.append(ERR_NOT_CLOSED % len(ring))

    small = [r for r in rings if abs(ring_area(r)) < MIN_RING_AREA]
    if small:
        rings = [r for r in rings if abs(ring_area(r)) >= MIN_RING_AREA]
        if rings:
            notes.append(NOTE_SMALL % len(small))
    if not rings:
        if small:
            return [], [ERR_ZERO_RING], notes
        return [], errors or [ERR_NO_RING], notes

    rings.sort(key=lambda r: -abs(ring_area(r)))
    # nesting depth: even = outer ring, odd = hole
    info = []  # (ring, depth, parent_idx)
    for i, r in enumerate(rings):
        depth = 0
        parent = None
        for j in range(i):
            if abs(ring_area(rings[j])) <= abs(ring_area(r)):
                continue
            if _ring_inside(r, rings[j]):
                depth += 1
                if parent is None or abs(ring_area(rings[j])) < abs(ring_area(rings[parent])):
                    parent = j
        info.append((r, depth, parent))

    polys = {}
    order = []
    for i, (r, depth, parent) in enumerate(info):
        if depth % 2 == 0:
            outer = r if ring_area(r) > 0 else list(reversed(r))  # counter-clockwise
            polys[i] = (outer, [])
            order.append(i)
    for i, (r, depth, parent) in enumerate(info):
        if depth % 2 == 1:
            hole = r if ring_area(r) < 0 else list(reversed(r))  # clockwise
            if parent in polys:
                polys[parent][1].append(hole)
            else:
                errors.append(ERR_HOLE)
    return [polys[i] for i in order], errors, notes


# ---------------------------------------------------------------------------
# Parcel numbers
# ---------------------------------------------------------------------------

def split_parcis(parcis):
    """'3440.001' -> (3440, 1); '3438' -> (3438, 0); unreadable -> None."""
    s = (parcis or "").strip()
    if not s:
        return None
    a, _sep, b = s.partition(".")
    try:
        base = int(a)
        sub = int(b) if b.strip() else 0
    except ValueError:
        return None
    return base, sub


def parcis_to_label(parcis):
    """'3440.001' -> '3440/1', '3438.000' -> '3438'."""
    s = (parcis or "").strip()
    k = split_parcis(s)
    if k is None:
        return s
    return "%d/%d" % k if k[1] else "%d" % k[0]


def polygon_area(poly):
    outer, holes = poly
    return abs(ring_area(outer)) - sum(abs(ring_area(h)) for h in holes)
