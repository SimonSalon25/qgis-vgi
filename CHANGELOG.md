# Changelog

## 0.1.0 - unreleased

First version.

- Export of VGI to every vector format QGIS/GDAL can write, several at once (16 formats verified in QGIS 3.34 /
  GDAL 3.8 by writing and reading back every layer).
- DXF through the native QGIS export: DXF layer = VGI layer, texts as TEXT entities.
- Loading of VGI into the project with styles and labels.
- VGI reader extended from *KN Vyrovnanie* 0.6.0: encoding per line (cp852 / cp1250), repair of double-encoded
  UTF-8 texts, values with spaces, point attributes, continuation lines, parts after the text, closing of open
  rings, splitting of self-touching rings, merging of parcel parts, zero-area objects.
- Optional layer of numbered boundary points (B, C, T, Z).
- GEOS validity check of areas with the reason in field `note`; report `vgi_report.txt` for every export.
- Tests: 29 core tests (Python 3.10-3.13, Linux and Windows in CI), a headless QGIS test, 33 mutations.
- QGIS 4: `qgisMaximumVersion=4.99`. Tested on Windows in QGIS 3.44.12 and 4.4.0 (real files of territory
  809519, all 18 formats). This test found and fixed: the DXF export failed in QGIS 4 (parameter
  `EXPORT_LINES_WITH_ZERO_WIDTH` has no default value there); GeoJSON Seq files got the extension
  "geojsonl geojsons json" in QGIS 4.4; colliding texts were dropped by the label engine in the map and in the DXF
  (634 of 7,029 texts), in every QGIS version.
