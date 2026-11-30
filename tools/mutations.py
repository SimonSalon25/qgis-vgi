"""Mutation check: break the code on purpose, one change at a time; the test suite must fail every time.

    python tools/mutations.py                      # core mutations (pytest, no QGIS needed)
    python tools/mutations.py "encoding"           # only mutations whose name contains the text
    python tools/mutations.py --qgis python3.12    # also QGIS mutations (tests/qgis_smoke.py, Python of QGIS)
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
V = "vgi_qgis/core/vgi.py"
M = "vgi_qgis/core/model.py"
MUTATIONS = [
    ("coordinates: sign not flipped to EPSG:5514", V,
     "    if y >= 0 and x >= 0:\n        return -y, -x", "    if y >= 0 and x >= 0:\n        return y, x"),
    ("coordinates: zero not treated as positive", V,
     "    if y >= 0 and x >= 0:", "    if y > 0 and x > 0:"),
    ("coordinates: XY order ignored", V,
     '    if order == "XY":\n        y, x = b, a', '    if order == "XY":\n        y, x = a, b'),
    ("&A value cut at the first space", V,
     "                    cur.attrs.update(parse_kv_rest(rest))", "                    cur.attrs.update(parse_kv(rest))"),
    ("encoding: no per-line decision (everything cp1250)", V,
     "        txt, enc = decode_line(raw_line)", '        txt, enc = raw_line.decode("cp1250"), "cp1250"'),
    ("encoding: upper case inside a word not penalised", V,
     "                if prev_low and next_low:\n                    sc -= 4", "                if prev_low and next_low:\n                    sc -= 0"),
    ("encoding: double-encoded UTF-8 not repaired", V,
     "        text, n_fixed = repair_mojibake(text)", "        n_fixed = 0"),
    ("encoding: mojibake decided per line, not per file", V,
     "        if after > before:\n            for i, _ln, fixed in items:\n                lines[i] = fixed\n                n += 1",
     "        for i, ln, fixed in items:\n            if _score(fixed) > _score(ln):\n                lines[i] = fixed\n                n += 1"),
    ("continuation 'P' not a new point", V,
     '    if first or code == "P" or cur_path is None:', "    if first or cur_path is None:"),
    ("attributes on their own line after &T ignored", V,
     "            cur.texts[-1][3].update(parse_kv(s))\n            continue", "            continue"),
    ("parts after the text kept in the boundary", V,
     "    if skip_after_text and any(not a for _p, a in cand):", "    if False:"),
    ("parts with a symbol kept in the boundary", V,
     '        if "S" in p[0][3]:\n            continue', '        if False:\n            continue'),
    ("edges drawn there and back not cancelled", V,
     "    uedges = [k for k, c in count.items() if c % 2 == 1]", "    uedges = [k for k, c in count.items() if c >= 1]"),
    ("open boundary not closed", V,
     "            notes.append(NOTE_CLOSED)", "            count[k] -= 1"),
    ("self-touching ring not split", V,
     "            for sub in _split_at_repeats(ring):", "            for sub in [ring]:"),
    ("hole orientation / nesting ignored", V,
     "        if depth % 2 == 0:", "        if True:"),
    ("identical points not a zero-area object", V,
     "            return [], [ERR_IDENTICAL], notes", "            return [], [ERR_NO_EDGES], notes"),
    ("parcel label: sub-number dropped", V,
     '    return "%d/%d" % k if k[1] else "%d" % k[0]', '    return "%d" % k[0]'),
    ("parts of a parcel not merged", M,
     "                    if opt.merge_parts and key in merged:", "                    if False:"),
    ("null object 0.000 merged", M,
     "                        if raw is not None and kp and kp[0] != 0:\n                            merged[key]",
     "                        if raw is not None and kp:\n                            merged[key]"),
    ("shared boundaries not deduplicated", M,
     "                        if k in seg_seen:", "                        if False:"),
    ("line key change does not split the line", V,
     "                if split_on_key and cur and new_key != key", "                if False and cur and new_key != key"),
    ("group number B not carried to the next point", M,
     '                    group = pattrs.get("B", group)', '                    group = pattrs.get("B")'),
    ("quality T not taken from &V", M,
     '"quality": _code(pattrs.get("T", vf.default_quality))', '"quality": _code(pattrs.get("T"))'),
    ("rotation: gon not converted to degrees clockwise", M,
     "    return round((-u * 0.9) % 360.0, 4)", "    return round((u * 0.9) % 360.0, 4)"),
    ("vertex keys copied to lines", M,
     "        if k in known or (layer == LAYER_LINE and k in VERTEX_KEYS):", "        if k in known:"),
]
Q = "vgi_qgis/"
QGIS_MUTATIONS = [
    ("QGIS: DXF code page cp1250 (QGIS leaves $DWGCODEPAGE empty)", Q + "alg_export.py",
     'DXF_ENCODING = "ISO-8859-2"', 'DXF_ENCODING = "cp1250"'),
    ("QGIS: DXF layer from the output layer, not the VGI layer", Q + "alg_export.py",
     '            iv = ql.fields().indexOf("vgi_layer")', '            iv = ql.fields().indexOf("source")'),
    ("QGIS: polygons written to GPX", Q + "formats.py", 'POINT_LINE_ONLY = {"GPX"}', "POINT_LINE_ONLY = set()"),
    ("QGIS: DGN offered (no attributes)", Q + "formats.py", '"Geoconcept", "DGN"}', '"Geoconcept"}'),
    ("QGIS: existing files overwritten silently", Q + "alg_export.py",
     "        if existing and not overwrite:", "        if False:"),
    ("QGIS: text labels without rotation", Q + "styles.py",
     "    props.setProperty(_P_ROT,", "    (lambda *a: None)(_P_ROT,"),
    ("QGIS: colliding texts dropped by the label engine", Q + "styles.py",
     "    placement.setOverlapHandling(_OVERLAP)", "    pass"),
]

args = sys.argv[1:]
qgis_python = None
if "--qgis" in args:
    i = args.index("--qgis")
    qgis_python = args[i + 1]
    del args[i:i + 2]
only = args[0] if args else ""
runs = [(m, [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", "tests"]) for m in MUTATIONS]
if qgis_python:
    runs += [(m, [qgis_python, "tests/qgis_smoke.py"]) for m in QGIS_MUTATIONS]
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")

# baseline: without a mutation every suite must pass, otherwise "caught" means nothing
for cmd in {tuple(c) for _m, c in runs}:
    r = subprocess.run(list(cmd), cwd=ROOT, capture_output=True, text=True, env=env)
    if r.returncode != 0:
        print("BASELINE FAILS: %s\n%s" % (" ".join(cmd), (r.stdout + r.stderr)[-2000:]))
        sys.exit(2)
print("baseline passes")

survived = 0
for (name, file, old, new), cmd in runs:
    if only not in name:
        continue
    d = Path(tempfile.mkdtemp()) / "k"
    shutil.copytree(ROOT, d, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", ".git"))
    p = d / file
    text = p.read_text(encoding="utf-8")
    assert text.count(old) == 1, (name, text.count(old))
    p.write_text(text.replace(old, new), encoding="utf-8")
    r = subprocess.run(cmd, cwd=d, capture_output=True, text=True, env=env)
    caught = r.returncode != 0
    survived += not caught
    print(("CAUGHT   " if caught else "SURVIVED ") + name, flush=True)
    shutil.rmtree(d.parent, ignore_errors=True)
sys.exit(1 if survived else 0)
