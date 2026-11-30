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
- Tests: 29 core tests (Python 3.10-3.13, Linux and Windows in CI), a headless QGIS test, 32 mutations.
