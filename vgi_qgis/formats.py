# -*- coding: utf-8 -*-
"""
Output formats: every vector format that QGIS (GDAL/OGR) can write on this computer.
The list is read at run time, so it depends on the installation (e.g. Parquet only in newer GDAL builds).
"""

from qgis.core import QgsVectorFileWriter

try:
    from osgeo import gdal, ogr
except ImportError:  # pragma: no cover - osgeo ships with every QGIS installation
    gdal = ogr = None

# Formats that cannot store general vector data (they need their own schema or model).
# DGN (MicroStation v7) stores no attributes - creating fields fails (verified, GDAL 3.8).
EXCLUDED = {"S57", "Interlis 1", "Interlis 2", "GeoRSS", "Geoconcept", "DGN"}

# Formats always stored in WGS 84 (QGIS/GDAL reproject on their own).
WGS84_ONLY = {"KML", "LIBKML", "GPX"}

# Formats without geometry (attribute tables).
NO_GEOMETRY = {"XLSX", "ODS"}

# Formats with a limited text field length (dBase, MapInfo) - the length is set from the data.
FIXED_WIDTH = {"ESRI Shapefile", "MapInfo File"}

# GPX stores only points (waypoints) and lines (tracks).
POINT_LINE_ONLY = {"GPX"}

# Recommended order at the top of the list, the rest alphabetically.
PREFERRED = ["GPKG", "ESRI Shapefile", "GeoJSON", "FlatGeobuf", "DXF", "KML", "LIBKML", "GML", "CSV",
             "Parquet", "OpenFileGDB", "SQLite", "MapInfo File", "XLSX", "ODS", "GeoJSONSeq", "PGDUMP", "GPX"]

# GDAL options per format.
LAYER_OPTIONS = {
    "CSV": ["GEOMETRY=AS_WKT", "WRITE_BOM=YES"],
    "GeoJSON": ["RFC7946=NO", "WRITE_BBOX=YES"],
    "GPX": ["FORCE_GPX_TRACK=YES"],
}
DATASOURCE_OPTIONS = {
    "GPX": ["GPX_USE_EXTENSIONS=YES"],
    "SQLite": ["SPATIALITE=YES"],
}


class Format(object):
    __slots__ = ("driver", "label", "ext", "multilayer")

    def __init__(self, driver, label, ext, multilayer):
        self.driver = driver
        self.label = label
        self.ext = ext
        self.multilayer = multilayer

    def __repr__(self):
        return "Format(%s, .%s, multi=%s)" % (self.driver, self.ext, self.multilayer)


def _multilayer(driver):
    if ogr is None:
        return driver in ("GPKG", "SQLite", "OpenFileGDB", "FileGDB")
    d = ogr.GetDriverByName(driver)
    if d is None:
        return False
    if driver in ("DXF", "GPX", "GML", "LIBKML", "KML", "XLSX", "ODS"):
        # these formats declare several layers, but the layers have no names/schema of their own or the writer
        # cannot add a layer to an existing file -> one layer = one file
        return False
    return (d.GetMetadataItem("DCAP_MULTIPLE_VECTOR_LAYERS") == "YES"
            and d.GetMetadataItem("DCAP_CREATE_LAYER") == "YES")


def _extension(driver, globs):
    """Extension that QGIS really uses when writing (driverMetadata), else the first one of the filter."""
    fallback = globs[0][2:] if globs else driver.lower()
    try:
        md = QgsVectorFileWriter.MetaData()
        ok = QgsVectorFileWriter.driverMetadata(driver, md)
    except (AttributeError, TypeError):  # older API -> extension from the filter
        return fallback
    if ok and md.ext:
        # QGIS 4.4 gives several extensions for some drivers (GeoJSONSeq: "geojsonl geojsons json")
        return md.ext.split()[0].lstrip(".")
    return fallback


def find_format(value, fmts):
    """Format by GDAL driver name (GPKG), label ('GeoPackage [GPKG]') or extension (gpkg)."""
    low = str(value).strip().lower()
    for f in fmts:
        if low in (f.driver.lower(), f.label.lower(), f.ext.lower()):
            return f
    return None


def available_formats():
    """Format objects for all writable vector formats, the recommended ones first."""
    out = []
    seen = set()
    for f in QgsVectorFileWriter.supportedFiltersAndFormats():
        drv = f.driverName
        if drv in EXCLUDED or drv in seen:
            continue
        seen.add(drv)
        ext = _extension(drv, f.globs)
        label = f.filterString.split(" (")[0].strip() or drv
        out.append(Format(drv, "%s [%s]" % (label, drv), ext, _multilayer(drv)))

    def order(fm):
        return (PREFERRED.index(fm.driver) if fm.driver in PREFERRED else len(PREFERRED), fm.label.lower())
    out.sort(key=order)
    return out


def gdal_version():
    if gdal is None:
        return "?"
    return gdal.__version__
