# -*- coding: utf-8 -*-
"""
Tests of the core (no QGIS needed):  python -m pytest tests/test_core.py

Test files in tests/data:
- KN999999_1_1.vgi, UO999999_4_8.vgi: verbatim samples of the export of cadastral territory 860018 (2025),
  plus artificial cases (hole NL, multi-part parcel, open boundary);
- KN777777_1_2.vgi: constructs of the 2026 export of territory 809519 (double-encoded texts, attributes on their
  own line, point numbers B/C, quality T from &V, hole touching the boundary, zero-area BPEJ, NESULAD);
  coordinates and numbers are invented.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "vgi_qgis"))

from core.model import Options, extract, gon_to_qgis_rotation  # noqa: E402
from core.vgi import (ERR_IDENTICAL, ERR_THERE_AND_BACK, NOTE_CLOSED, build_polygons_ex, decode_bytes,  # noqa: E402
                      parcis_to_label, parse_kv_rest, parse_vgi, parse_vgi_text, polygon_area)

KN = os.path.join(HERE, "data", "KN999999_1_1.vgi")
UO = os.path.join(HERE, "data", "UO999999_4_8.vgi")
R26 = os.path.join(HERE, "data", "KN777777_1_2.vgi")


def obj(vf, typ, oid):
    return [o for o in vf.objects if o.typ == typ and o.oid == oid][0]


def texts_of(vf):
    return [t[2] for o in vf.objects for t in o.texts]


# --- records ------------------------------------------------------------------

def test_header():
    vf = parse_vgi(KN)
    assert vf.name == "KN860018" and vf.order == "YX" and vf.default_quality == "4"
    assert vf.meta["MAPA"] == "KN" and vf.meta["MIERKA"] == "1000"
    assert vf.meta["AKTUAL"] == "30.12.2025   13:08:29"       # spaces inside the value are kept
    assert vf.meta["VYHLAS"] == "18. 10. 2013"
    assert vf.extent == (-439980.78, -1145802.34, -433760.94, -1140852.02)


def test_attr_values_with_spaces():
    vf = parse_vgi(KN)
    assert obj(vf, "KATUZ", "7645").attrs == {"KU": "860018", "HKU": "CESKA REPUBLIKA"}
    assert obj(vf, "TARCHY", "12").attrs["VB"] == "Z 2898/15"
    assert parse_kv_rest("A=1 B=two words C='x y'") == {"A": "1", "B": "two words", "C": "x y"}


def test_point_attributes_and_symbols():
    vf = parse_vgi(KN)
    k = obj(vf, "KLADPAR", "1097")
    assert len(k.paths) == 1 and k.paths[0][0][3] == {"K": "1"}
    assert k.symbols == [(-437528.5, -1141124.68, {"K": "1", "S": "479"})]
    assert obj(vf, "ZNACKY", "6705").symbols[0][2] == {"K": "1", "S": "69", "U": "72.96"}
    assert obj(vf, "KATUZ", "7645").paths[0][0][3] == {"E": "CACZSV", "K": "325"}


def test_body_continuation_p_is_new_point():
    vf = parse_vgi(KN)
    b = obj(vf, "BODY", "9608")
    assert b.paths == [] and len(b.symbols) == 3
    assert all(s[2]["S"] == "1310" for s in b.symbols)


def test_texts():
    t = obj(parse_vgi(UO), "UOV", "49043").texts[0]
    assert t[:3] == (-435595.06, -1144464.81, "3979/1")
    assert t[3] == {"D": "1", "F": "2", "H": "1.5", "K": "1", "U": "291.00"}


def test_coordinates_5514():
    vf = parse_vgi_text("&V X YX\n&O A 1\n&L P 437552.44 1141116.89 K=1\n   L 437518.85 1141105.22\n&K\n")
    assert vf.objects[0].paths[0][0][:2] == (-437552.44, -1141116.89)
    vf = parse_vgi_text("&V X XY\n&O A 1\n&L P 1141116.89 437552.44\n   L 1141105.22 437518.85\n&K\n")
    assert vf.objects[0].paths[0][0][:2] == (-437552.44, -1141116.89)
    vf = parse_vgi_text("&V X YX\n&O A 1\n&L P 0 10\n   L 10 10\n&K\n")      # zero is positive
    assert vf.objects[0].paths[0][0][:2] == (0, -10)


def test_amp_l_continuation_variant():
    vf = parse_vgi_text("&V X YX\n&O A 1\n&L P 1 1\n&L 2 1\n&L 2 2\n&K\n")
    assert [p[:3] for p in vf.objects[0].paths[0]] == [(-1, -1, "P"), (-2, -1, "L"), (-2, -2, "L")]


def test_tab_continuation_of_text_attrs():
    t = obj(parse_vgi(R26), "POPIS", "3815").texts[0]
    assert t[3] == {"D": "1", "F": "2", "H": "2.2", "K": "1"}


# --- encoding -----------------------------------------------------------------

def test_mixed_encoding_per_line():
    vf = parse_vgi(KN)
    assert "zdravotné stredisko" in texts_of(vf) and "pošta" in texts_of(vf)
    assert obj(vf, "OBVODPPU", "77").attrs["PPU"] == "Svrčinovec"
    assert set(vf.encoding_stats) == {"cp852", "cp1250"}


def test_utf8_file_untouched():
    vf = parse_vgi(UO)
    assert vf.encoding == "utf-8" and "Kôprová lúka" in texts_of(vf)


def test_forced_encoding():
    raw = b"&V X YX\r\n&O POPIS 1\r\n&T 1 1 'Svr\xe8inovec' D=1\r\n&K\r\n"
    assert "Svrčinovec" in decode_bytes(raw, "cp1250")[0]
    assert "SvrŔinovec" in decode_bytes(raw, "cp852")[0]
    assert "Svrčinovec" in decode_bytes(raw)[0]       # automatic: upper case inside a word is suspicious


def test_utf8_mojibake_repaired():
    vf = parse_vgi(R26)
    t = texts_of(vf)
    assert "Chránené vtáčie územie Strážovské vrchy" in t and "Lazčekova úbočka" in t
    assert "Vyhňany" in t          # an ambiguous line follows the majority
    assert vf.encoding.startswith("utf-8 (texts repaired")


# --- polygons -----------------------------------------------------------------

def test_simple_parcel():
    polys, errors, notes = build_polygons_ex(obj(parse_vgi(KN), "KLADPAR", "1097"))
    assert len(polys) == 1 and not errors and not notes
    assert round(polygon_area(polys[0]), 2) == 1206.06


def test_hole_and_leader_after_text():
    o = obj(parse_vgi(KN), "KLADPAR", "2000")
    assert o.after_text == [False, True]
    polys, errors, _n = build_polygons_ex(o)
    assert len(polys) == 1 and len(polys[0][1]) == 1 and not errors
    assert polygon_area(polys[0]) == 100 * 100 - 20 * 20
    assert build_polygons_ex(o, skip_after_text=False)[1]     # with the leader the boundary breaks


def test_open_ring_closed_with_note():
    o = obj(parse_vgi(KN), "KLADPAR", "2001")
    polys, errors, notes = build_polygons_ex(o)
    assert len(polys) == 1 and not errors and notes == [NOTE_CLOSED]
    assert build_polygons_ex(o, close_open=False)[1]


def test_hole_touching_boundary_is_split():
    polys, errors, _n = build_polygons_ex(obj(parse_vgi(R26), "KLADPAR", "1"))
    assert not errors and len(polys) == 1 and len(polys[0][1]) == 1
    assert polygon_area(polys[0]) == 400 - 10      # triangular hole 4 x 5 / 2


def test_zero_area_objects():
    vf = parse_vgi(R26)
    assert build_polygons_ex(obj(vf, "BPEJ", "1"))[0]
    assert build_polygons_ex(obj(vf, "BPEJ", "2"))[1] == [ERR_THERE_AND_BACK]
    assert build_polygons_ex(obj(vf, "BPEJ", "5"))[1] == [ERR_IDENTICAL]
    res = extract([vf])
    assert res.stats["areas_zero"] == 2 and res.stats["areas_failed"] == 0


def test_parcis_label():
    assert parcis_to_label("3122.000") == "3122"
    assert parcis_to_label("3979.001") == "3979/1"
    assert parcis_to_label("0.000") == "0"
    assert parcis_to_label("abc") == "abc"


# --- layers -------------------------------------------------------------------

def test_extract_layers():
    res = extract([parse_vgi(KN), parse_vgi(UO)])
    pl = res.layers["areas"].features
    assert len(pl) == 8
    by = dict((a["parcel"] + a["register"], a) for _g, a in pl if a["base_no"])
    assert by["3555E"]["parts"] == 2 and by["3555E"]["obj_id"] == "49044,49045"
    assert by["3122C"]["area_m2"] == 1206.06 and by["600C"]["note"] == NOTE_CLOSED
    # null objects 0.000 are not merged
    assert len([a for _g, a in pl if a["parcis"] == "0.000" and a["register"] == "E"]) == 2
    assert res.stats["texts"] == 8 and res.stats["symbols"] == 5


def test_line_key_changes_and_flags():
    res = extract([parse_vgi(KN)])
    lines = res.layers["lines"].features
    assert [a["key"] for _g, a in lines if a["vgi_layer"] == "ZAPPAR"] == [1, 460]
    assert len([a for _g, a in lines if a["obj_id"] == "2000" and a["after_text"] == 1]) == 1
    assert [a["hku"] for _g, a in lines if a["vgi_layer"] == "KATUZ"] == ["CESKA REPUBLIKA"]


def test_dedupe_shared_boundary():
    text = ("&V X YX\n&O KLADPAR 1\n&A PARCIS=1.000\n&L P 0 0\n   L 10 0\n   L 10 10\n   L 0 10\n   L 0 0\n"
            "&O KLADPAR 2\n&A PARCIS=2.000\n&L P 10 0\n   L 20 0\n   L 20 10\n   L 10 10\n   L 10 0\n&K\n")
    res = extract([parse_vgi_text(text)], Options(dedupe_lines=True))
    assert res.stats["segments_duplicate"] == 1 and len(res.layers["areas"].features) == 2
    assert extract([parse_vgi_text(text)], Options(dedupe_lines=False)).stats["segments_duplicate"] == 0


def test_points_layer():
    res = extract([parse_vgi(R26)])
    pts = dict((a["point_no"], a) for _g, a in res.layers["points"].features if a["vgi_layer"] == "KLADPAR")
    assert sorted(pts) == [1, 2, 3, 4, 5, 6, 7]            # vertex 2 is in two parts, stored once
    assert pts[2]["group_no"] == 990001 and pts[2]["point_id"] == "990001-2"   # B carried from the previous point
    assert pts[3]["group_no"] == 990002
    assert pts[4]["quality"] == 1 and pts[5]["quality"] == 3   # T of the point, otherwise from &V
    assert all("c" not in a and "b" not in a for _g, a in res.layers["lines"].features)


def test_nesulad_is_areal():
    nes = [a for _g, a in extract([parse_vgi(R26)]).layers["areas"].features if a["vgi_layer"] == "NESULAD"]
    assert len(nes) == 1 and nes[0]["area_m2"] == 50.0 and nes[0]["nesulad"] == "1"


def test_field_names_fit_shapefile():
    res = extract([parse_vgi(KN), parse_vgi(UO), parse_vgi(R26)])
    for lay in res.layers.values():
        for name, _t in lay.fields():
            assert len(name) <= 10 and name == name.lower()


def test_rotation():
    assert gon_to_qgis_rotation(0) == 0
    assert gon_to_qgis_rotation(100) == 270.0     # 100 gon counter-clockwise = 90 deg ccw = 270 deg clockwise
    assert gon_to_qgis_rotation(291) == 98.1


def test_split_at_repeats():
    from core.vgi import _split_at_repeats
    assert _split_at_repeats(list("ABCDA")) == [list("ABCDA")]
    assert _split_at_repeats(list("ABCAEFA")) == [list("ABCA"), list("AEFA")]          # figure eight
    assert _split_at_repeats(list("ABVXYVCA")) == [list("VXYV"), list("ABVCA")]        # hole touching the ring


def test_self_touching_ring_drawn_in_one_stroke():
    # one stroke A-B-V-hole-V-C-A, walked from A: without splitting it is one invalid ring
    polys, errors, _n = build_polygons_ex(obj(parse_vgi(R26), "KLADPAR", "3"))
    assert not errors and len(polys) == 1 and len(polys[0][1]) == 1
    assert polygon_area(polys[0]) == 60 * 20 - 10


def test_symbol_part_before_text_not_in_boundary():
    o = obj(parse_vgi(R26), "KLADPAR", "3")
    assert o.after_text[-1] is False and "S" in o.paths[-1][0][3]      # 2-point part with S= before &T
    assert build_polygons_ex(o)[0] and not build_polygons_ex(o)[1]


def test_line_key_change_mid_part():
    # K on a point belongs to the connection that ends in that point (like the connection type L; STU textbook)
    lines = extract([parse_vgi(R26)]).layers["lines"].features
    z = [(a["key"], round(a["length_m"], 2)) for _g, a in lines if a["vgi_layer"] == "ZAPPAR"]
    assert z == [(1, 10.0), (460, 20.0)]
