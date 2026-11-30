# -*- coding: utf-8 -*-
"""
The plugin inside a headless QGIS (run with the Python of QGIS, e.g. python3.12 on Debian/Ubuntu):

    QT_QPA_PLATFORM=offscreen python3 tests/qgis_smoke.py [--keep]
    QGIS_VGI_REAL=<folder with real VGI files> QT_QPA_PLATFORM=offscreen python3 tests/qgis_smoke.py

On Windows: OSGeo4W Shell, python-qgis tests\\qgis_smoke.py
Checks: plugin start/unload, loading with styles, export to every available format with read-back of every file,
DXF layers / TEXT entities / code page, KML in WGS 84, EPSG:5513, one output per file, split by VGI layer,
protection against overwriting; optionally real data (areas, invalid geometries, hectares).
"""

import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
for p in ("/usr/share/qgis/python/plugins", os.path.join(sys.prefix, "share", "qgis", "python", "plugins")):
    if os.path.isdir(p):
        sys.path.insert(0, p)

from qgis.core import (QgsApplication, QgsPalLayerSettings, QgsProcessingContext, QgsProcessingFeedback,  # noqa
                       QgsProject, QgsPropertyCollection, QgsVectorLayer)

app = QgsApplication([], True)
app.initQgis()

from processing.core.Processing import Processing  # noqa: E402
import processing  # noqa: E402

Processing.initialize()

import vgi_qgis  # noqa: E402
from vgi_qgis import formats as formats_mod  # noqa: E402
from vgi_qgis import styles as styles_mod  # noqa: E402
from vgi_qgis.alg_export import REPORT_NAME  # noqa: E402

DATA = os.path.join(HERE, "data")
VGI = [os.path.join(DATA, f) for f in ("KN999999_1_1.vgi", "UO999999_4_8.vgi")]
fails = []


ERRORS = []


class Feedback(QgsProcessingFeedback):
    def reportError(self, error, fatalError=False):
        ERRORS.append(error)
        print("   [!]", error)

    def pushInfo(self, info):
        print("   ", info)


class FakeIface(object):
    def __init__(self):
        from qgis.PyQt.QtWidgets import QMainWindow
        self.window = QMainWindow()
        self.menu = []
        self.toolbar = []

    def mainWindow(self):
        return self.window

    def addPluginToVectorMenu(self, menu, action):
        self.menu.append((menu, action.text()))

    def removePluginVectorMenu(self, menu, action):
        self.menu.remove((menu, action.text()))

    def addToolBarIcon(self, action):
        self.toolbar.append(action)

    def removeToolBarIcon(self, action):
        self.toolbar.remove(action)


def check(cond, msg):
    print(("OK   " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


def layer_of(ctx, value):
    return value if isinstance(value, QgsVectorLayer) else ctx.getMapLayer(value)


# 0) plugin start and unload
iface = FakeIface()
plugin = vgi_qgis.classFactory(iface)
plugin.initGui()
algs = [a.id() for a in QgsApplication.processingRegistry().providerById("vgi").algorithms()]
check(algs == ["vgi:export_vgi", "vgi:load_vgi"] and len(iface.menu) == 2 and len(iface.toolbar) == 1,
      "plugin started: %s" % algs)
plugin.unload()
check(QgsApplication.processingRegistry().providerById("vgi") is None and not iface.menu and not iface.toolbar,
      "plugin unloaded")
plugin.initGui()   # keep it loaded for the tests below

out = tempfile.mkdtemp(prefix="vgi_test_")
try:
    # 1) loading into memory layers
    ctx = QgsProcessingContext()
    ctx.setProject(QgsProject.instance())
    res = processing.run("vgi:load_vgi", {"INPUT": VGI, "AREAS": "TEMPORARY_OUTPUT", "LINES": "TEMPORARY_OUTPUT",
                                          "SYMBOLS": "TEMPORARY_OUTPUT", "TEXTS": "TEMPORARY_OUTPUT",
                                          "POINTS": "TEMPORARY_OUTPUT"}, context=ctx, feedback=Feedback())
    pl = layer_of(ctx, res["AREAS"])
    check(pl is not None and pl.featureCount() == 8, "load_vgi: 8 areas (%s)" % (pl and pl.featureCount()))
    feats = dict((f["parcel"] + "|" + f["register"], f) for f in pl.getFeatures())
    check(abs(feats["3122|C"]["area_m2"] - 1206.06) < 0.01, "area of parcel 3122")
    check(feats["500/2|C"].geometry().constGet().geometryN(0).numInteriorRings() == 1, "parcel 500/2 has a hole")
    check(feats["3555|E"]["parts"] == 2, "E parcel 3555 merged from 2 parts")
    check(all(f.geometry().isGeosValid() for f in pl.getFeatures()), "all areas valid (GEOS)")
    tx = layer_of(ctx, res["TEXTS"])
    check({"zdravotné stredisko", "pošta", "Kôprová lúka"} <= set(f["text"] for f in tx.getFeatures()),
          "diacritics of texts (cp852 and UTF-8)")
    ln = layer_of(ctx, res["LINES"])
    check([f["hku"] for f in ln.getFeatures() if f["vgi_layer"] == "KATUZ"] == ["CESKA REPUBLIKA"],
          "attribute with a space (HKU)")
    check([f["ppu"] for f in ln.getFeatures() if f["vgi_layer"] == "OBVODPPU"] == ["Svrčinovec"],
          "cp1250 attribute in a file with cp852 texts")
    c = feats["3122|C"].geometry().centroid().asPoint()
    check(-437560 < c.x() < -437500 and -1141160 < c.y() < -1141100, "coordinates in EPSG:5514 (negative)")
    check("POINTS" in res, "points layer created on request")

    styles_mod.apply_style(tx, "texts")
    styles_mod.apply_style(pl, "areas")
    check(tx.labelsEnabled() and tx.labeling().settings().fieldName == "text", "style: texts as labels")
    labeling = tx.labeling()            # keep references: settings() of a temporary object crashes PyQGIS
    settings = QgsPalLayerSettings(labeling.settings())
    props = QgsPropertyCollection(settings.dataDefinedProperties())
    rot = props.property(styles_mod._P_ROT).expressionString()
    size = props.property(styles_mod._P_SIZE).expressionString()
    check('"rotation"' in rot and '"height"' in size, "style: label rotation and height from VGI (%s; %s)"
          % (rot, size))
    check(pl.renderer().type() == "categorizedSymbol" and len(pl.renderer().categories()) == 2,
          "style: areas by VGI layer")

    # 2) export to every available format at once, read back every file
    fmts = formats_mod.available_formats()
    print("Available formats (%d): %s" % (len(fmts), ", ".join(f.driver for f in fmts)))
    check("DGN" not in [f.driver for f in fmts] and "S57" not in [f.driver for f in fmts],
          "formats without attributes or with a fixed schema are not offered")
    del ERRORS[:]
    ctx2 = QgsProcessingContext()
    ctx2.setProject(QgsProject.instance())
    res = processing.run("vgi:export_vgi", {"INPUT": VGI, "FORMATS": [f.label for f in fmts], "MERGE": True,
                                            "LOAD": True, "OUTPUT": out}, context=ctx2, feedback=Feedback())
    check(res["N_FILES"] > len(fmts), "export to all formats: %d files" % res["N_FILES"])
    failed = [e for e in ERRORS if "failed" in e]
    check(not failed, "no format failed to write %s" % failed[:3])
    from osgeo import ogr
    ogr.UseExceptions()
    expected = {"areas": 8, "lines": 16, "symbols": 5, "texts": 8}
    for path in res["FILES"].split(";"):
        name = os.path.relpath(path, out)
        if path.endswith(".sql"):   # PGDUMP is write-only
            with open(path, encoding="utf-8") as fh:
                sql = fh.read()
            check("CREATE TABLE" in sql and ("COPY" in sql or "INSERT" in sql), "PGDUMP %s" % name)
            continue
        ds = ogr.Open(path)
        counts = {}
        for i in range(ds.GetLayerCount()):
            lyr = ds.GetLayer(i)
            counts[lyr.GetName()] = lyr.GetFeatureCount()
        total = sum(counts.values())
        lname = [k for k in expected if os.path.splitext(name)[0].endswith("_" + k)]
        if name.endswith(".gpx"):   # GPX: fixed layers waypoints / tracks
            got = counts.get("tracks", 0) if lname == ["lines"] else counts.get("waypoints", 0)
            ok = bool(lname) and got == expected[lname[0]]
        elif name.endswith(".dxf"):
            ok = total >= sum(expected.values())
        elif len(counts) > 1:
            ok = all(counts.get(k) == v for k, v in expected.items())
        else:
            ok = bool(lname) and total == expected[lname[0]]
        check(ok, "read back %-36s %s" % (name, counts))
        ds = None
    kml = ogr.Open(os.path.join(out, "KML", "VGI_areas.kml"))
    env = kml.GetLayer(0).GetExtent()
    check(16 < env[0] < 23 and 47 < env[2] < 50, "KML in WGS 84 (longitude %.4f, latitude %.4f)" % (env[0], env[2]))
    kml = None
    shp = QgsVectorLayer(os.path.join(out, "ESRI_Shapefile", "VGI_areas.shp"), "s", "ogr")
    check(all(len(f.name()) <= 10 for f in shp.fields()), "SHP: field names of at most 10 characters")
    gj = QgsVectorLayer(os.path.join(out, "GeoJSON", "VGI_texts.geojson"), "g", "ogr")
    check("zdravotné stredisko" in [f["text"] for f in gj.getFeatures()], "GeoJSON: UTF-8 diacritics")
    raw = b""
    dxf = os.path.join(out, "DXF", "VGI.dxf")
    if os.path.exists(dxf):
        with open(dxf, "rb") as fh:
            raw = fh.read()
    check(raw.count(b"\nTEXT\n") == 8, "DXF: 8 TEXT entities (%d)" % raw.count(b"\nTEXT\n"))
    check(b"KLADPAR_AREAS" in raw and b"\nZAPPAR\n" in raw and b"POPIS_TEXTS" in raw, "DXF: layers by VGI layer")
    check("pošta".encode("iso8859_2") in raw and b"8859_2" in raw, "DXF: diacritics and code page ISO-8859-2")
    check(os.path.exists(os.path.join(out, REPORT_NAME)), "report written")
    check(len(ctx2.layersToLoadOnCompletion()) == 4, "first format queued for loading")

    # 3) one output per VGI file, split by VGI layer, EPSG:5513
    out3 = os.path.join(out, "split")
    processing.run("vgi:export_vgi", {"INPUT": VGI, "FORMAT_DRIVERS": "GPKG", "MERGE": False,
                                      "SPLIT_BY_VGI_LAYER": True, "CRS": "EPSG:5513", "LOAD": False,
                                      "OUTPUT": out3}, context=QgsProcessingContext(), feedback=Feedback())
    check(sorted(os.listdir(out3)) == ["KN999999_1_1.gpkg", "UO999999_4_8.gpkg", REPORT_NAME],
          "one output per VGI file: %s" % sorted(os.listdir(out3)))
    vl = QgsVectorLayer(os.path.join(out3, "KN999999_1_1.gpkg") + "|layername=KLADPAR_areas", "k", "ogr")
    pt = next(vl.getFeatures()).geometry().centroid().asPoint()
    check(vl.crs().authid() == "EPSG:5513" and pt.x() > 0 and pt.y() > 0, "EPSG:5513 positive coordinates")

    # 4) existing output without overwriting -> error
    try:
        processing.run("vgi:export_vgi", {"INPUT": VGI, "FORMAT_DRIVERS": "gpkg", "MERGE": False, "LOAD": False,
                                          "OUTPUT": out3}, context=QgsProcessingContext(), feedback=Feedback())
        check(False, "must fail without overwriting")
    except Exception as e:  # QgsProcessingException
        check("already exists" in str(e), "existing output reported")

    # 4b) two texts on the same spot: both must reach the DXF (the label engine must not drop one)
    tdir = os.path.join(out, "overlap")
    os.makedirs(tdir)
    tvgi = os.path.join(tdir, "KN999998_1_1.vgi")
    with open(tvgi, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("&V KN999998 YX CM 0 0 4\n&R 436000 1143000 436100 1143100 1000\n&B MIERKA=1000\n"
                 "&O KLADPAR 1\n&A PARCIS=1.000\n&L P 436000.00 1143000.00 K=1\n   L 436100.00 1143000.00\n"
                 "   L 436100.00 1143100.00\n   L 436000.00 1143100.00\n   L 436000.00 1143000.00\n"
                 "&T 436050.00 1143050.00 '111' D=5 F=1 H=1.6 K=1\n&T 436050.00 1143050.00 '222' D=5 F=1 H=1.6 K=1\n")
    res = processing.run("vgi:export_vgi", {"INPUT": [tvgi], "FORMAT_DRIVERS": "DXF", "LOAD": False,
                                            "OUTPUT": os.path.join(tdir, "out")},
                         context=QgsProcessingContext(), feedback=Feedback())
    with open(res["FILES"].split(";")[0], "rb") as fh:
        raw = fh.read()
    check(raw.count(b"\nTEXT\n") == 2 and b"\n111\n" in raw and b"\n222\n" in raw,
          "DXF: both overlapping texts written (%d TEXT)" % raw.count(b"\nTEXT\n"))

    # 5) optional real data: QGIS_VGI_REAL=<folder with VGI files>
    real = os.environ.get("QGIS_VGI_REAL")
    if real:
        res = processing.run("vgi:export_vgi", {"FOLDER": real, "FORMAT_DRIVERS": "GPKG", "MERGE": False,
                                                "LAYERS": [0, 1, 2, 3, 4], "LOAD": False,
                                                "OUTPUT": os.path.join(out, "real")},
                             context=QgsProcessingContext(), feedback=QgsProcessingFeedback())
        for path in res["FILES"].split(";"):
            vl = QgsVectorLayer(path + "|layername=areas", "a", "ogr")
            inv = sum(1 for f in vl.getFeatures() if not f.geometry().isGeosValid())
            ha = sum(f.geometry().area() for f in vl.getFeatures()) / 1e4
            print("     %-28s areas %5d, invalid %d, %.2f ha" % (os.path.basename(path), vl.featureCount(), inv, ha))
finally:
    if "--keep" not in sys.argv:
        shutil.rmtree(out, ignore_errors=True)
    else:
        print("Outputs:", out)

print("\nRESULT:", "OK" if not fails else "FAILED %d: %s" % (len(fails), fails))
sys.exit(1 if fails else 0)
