# -*- coding: utf-8 -*-
"""Core layers (core.model.Layer) -> QGIS memory layers -> files in any GDAL/OGR format."""

import os

from qgis.core import (Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsFeature, QgsGeometry,
                       QgsPointXY, QgsVectorFileWriter, QgsVectorLayer)

from . import compat, formats
from .core.model import GEOM_OF

CRS_5514 = "EPSG:5514"
WKB_OF = {"polygon": compat.WKB_MULTIPOLYGON, "line": compat.WKB_LINESTRING, "point": compat.WKB_POINT}
_URI_GEOM = {"polygon": "MultiPolygon", "line": "LineString", "point": "Point"}
_GEOS_ENGINE = compat._pick(lambda: Qgis.GeometryValidationEngine.Geos, lambda: QgsGeometry.ValidatorGeos)


def _geometry(kind, g):
    if kind == "point":
        return QgsGeometry.fromPointXY(QgsPointXY(g[0], g[1]))
    if kind == "line":
        return QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in g])
    parts = []
    for outer, holes in g:
        rings = []
        for r in [outer] + list(holes):
            pts = [QgsPointXY(x, y) for x, y in r]
            if pts and pts[0] != pts[-1]:
                pts.append(QgsPointXY(pts[0]))
            rings.append(pts)
        parts.append(rings)
    return QgsGeometry.fromMultiPolygonXY(parts)


def invalid_reason(geom):
    """Reason why GEOS considers the geometry invalid, or None if it is valid."""
    if geom.isGeosValid():
        return None
    errs = geom.validateGeometry(_GEOS_ENGINE)
    if not errs:
        return "invalid geometry"
    e = errs[0]
    return "%s (%.2f, %.2f)" % (e.what(), e.where().x(), e.where().y()) if e.hasWhere() else e.what()


def memory_layer(layer, name, fixed_width=False, invalid_out=None):
    """
    core.model.Layer -> QgsVectorLayer (memory) in EPSG:5514.
    Areas that GEOS considers invalid are written unchanged; the reason is added to field note and to invalid_out.
    """
    kind = GEOM_OF[layer.name]
    ql = QgsVectorLayer("%s?crs=%s" % (_URI_GEOM[kind], CRS_5514), name, "memory")
    pr = ql.dataProvider()
    fields = layer.fields()
    qfields = []
    for fname, ftyp in fields:
        length = 0
        if ftyp == "str" and fixed_width:
            longest = max([len(str(a.get(fname))) for _g, a in layer.features if a.get(fname) is not None] or [1])
            length = 254 if fname == "note" else max(1, min(254, longest))
        qfields.append(compat.make_field(fname, compat.TYPE_MAP[ftyp], length))
    pr.addAttributes(qfields)
    ql.updateFields()
    names = [f for f, _t in fields]
    feats = []
    for g, a in layer.features:
        f = QgsFeature(ql.fields())
        geom = _geometry(kind, g)
        f.setGeometry(geom)
        vals = [a.get(n) for n in names]
        if kind == "polygon" and "note" in names:
            why = invalid_reason(geom)
            if why:
                i = names.index("note")
                vals[i] = "; ".join(x for x in (vals[i], "invalid geometry: " + why) if x)
                if invalid_out is not None:
                    invalid_out.append((a.get("source"), a.get("vgi_layer"), a.get("obj_id"), a.get("parcel"), why))
        f.setAttributes(vals)
        feats.append(f)
    pr.addFeatures(feats)
    ql.updateExtents()
    return ql


def write_layer(qlayer, path, fmt, layer_name, append, transform_context, dest_crs=None):
    """
    Write a layer to a file. append=True adds the layer to an existing container (GPKG, GDB ...).
    Returns (ok, message, file path, layer name).
    """
    opts = QgsVectorFileWriter.SaveVectorOptions()
    opts.driverName = fmt.driver
    opts.layerName = layer_name
    opts.fileEncoding = "UTF-8"
    opts.actionOnExistingFile = compat.ACTION_NEW_LAYER if append else compat.ACTION_NEW_FILE
    opts.layerOptions = list(formats.LAYER_OPTIONS.get(fmt.driver, []))
    opts.datasourceOptions = list(formats.DATASOURCE_OPTIONS.get(fmt.driver, []))
    if dest_crs is not None and dest_crs.isValid() and dest_crs.authid() != CRS_5514:
        opts.ct = QgsCoordinateTransform(QgsCoordinateReferenceSystem(CRS_5514), dest_crs, transform_context)
    res = QgsVectorFileWriter.writeAsVectorFormatV3(qlayer, path, transform_context, opts)
    err, msg = res[0], res[1]
    new_path = res[2] if len(res) > 2 and res[2] else path
    new_layer = res[3] if len(res) > 3 and res[3] else layer_name
    return err == compat.WRITER_NO_ERROR, msg, new_path, new_layer


def target_path(folder, base, fmt, layer_name=None):
    """Output path: container <base>.<ext>, single-layer format <base>_<layer>.<ext>."""
    if fmt.multilayer or layer_name is None:
        fname = "%s.%s" % (base, fmt.ext)
    else:
        fname = "%s_%s.%s" % (base, layer_name, fmt.ext)
    return os.path.join(folder, fname)
