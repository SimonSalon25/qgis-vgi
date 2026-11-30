# Slovak Cadastre VGI Converter (QGIS plugin)

[![DOI](https://zenodo.org/badge/1477902527.svg)](https://doi.org/10.5281/zenodo.24693986)
[![tests](https://github.com/SimonSalon25/qgis-vgi/actions/workflows/tests.yml/badge.svg)](https://github.com/SimonSalon25/qgis-vgi/actions/workflows/tests.yml)

A QGIS plugin (Processing provider) that converts **VGI** files of the Slovak cadastre - the exchange format of
the vector cadastral map (KOKEŠ system) - to **every vector format QGIS can write**, several at once, or loads them
into the project.

## Problem, state of the art and solution

**Problem.** Cadastral maps in Slovakia are delivered as VGI files (`KN...` parcels of register C, `UO...` parcels
of register E, `BJ...` soil units BPEJ). QGIS and GDAL have no VGI driver, so the files cannot be opened directly.

**State as of 30 November 2026.** The QGIS plugin *Vgi2Shp* (plugins.qgis.org, ID 500) converts VGI to ESRI
Shapefile only (optionally with SPI attributes). On real exports of 2025-2026 we found properties of the format that a converter has to handle and
that, as far as we know, are not described publicly: texts in cp852 and attributes in cp1250 in the same file;
files that are valid UTF-8 but whose texts were double-encoded by the export (cp852 read as cp1250); attribute
values with spaces; parcel boundaries that touch themselves (GEOS: *Ring self-intersection*); leaders and symbols
of parcel numbers stored in the parcel object; zero-area objects; and file names that differ between exports.

**Solution.** The plugin reads VGI in pure Python (no dependencies), builds parcels as polygons with holes and
parts, keeps lines, symbols, texts and numbered boundary points, checks every area with GEOS and writes a report.
Output goes to any format GDAL can write in your QGIS; DXF keeps VGI layers as DXF layers and texts as TEXT
entities.

**Aim.** Open, reproducible work with Slovak cadastral maps in open software - for forestry, land management and
field surveys.

| algorithm | what it does |
|---|---|
| *Export VGI to vector formats* (`vgi:export_vgi`) | VGI files or a whole folder → one or more formats at once (GeoPackage, Shapefile, GeoJSON, FlatGeobuf, DXF, KML, GML, CSV, File Geodatabase, SpatiaLite, MapInfo, XLSX, ODS, PostgreSQL dump, GPX, Parquet where available ...) |
| *Load VGI into the project* (`vgi:load_vgi`) | VGI → layers (temporary or any Processing output) with styles; texts as labels with height and angle from VGI |

## Verification on real data

Complete export of one cadastral territory (809519, 2026: KN of map quality 1 and 3, SPM, UO, BPEJ; 7,519 objects)
and samples of territory 860018 (2025):

| file | areas | invalid (GEOS) | area | parcel numbers inside their own parcel |
|---|---|---|---|---|
| KN..._1_2 (quality 1) | 3,589 of 3,589 | 0 | 887.87 ha | 3,582 of 3,589 |
| KN..._3_2_T (quality 3) | 1,530 of 1,530 | 0 | 1,673.29 ha | 1,400 of 1,530 |
| UO..._3_2 | 919 objects → 814 parcels (105 parts merged) | 0 | 2,561.16 ha | 919 of 919 |
| BJ... (BPEJ) | 114 (131 objects have no area in the source) | 3 | 2,561.16 ha | - |

The KN parcels of both map qualities add up to 887.87 + 1,673.29 = 2,561.16 ha without overlap - the same area
as the E parcels and the BPEJ units. Parcel numbers outside their own parcel belong almost only to small parcels
(< 100 m²) whose number stands next to them with an arrow symbol. The 3 invalid BPEJ units have crossing edges
in the source. Converting the five files to all 16 formats available in QGIS 3.34 takes about 30 s.
The same five files in QGIS 3.44.12 and 4.4.0 on Windows (30 November 2026): identical counts and areas; all
18 formats offered there written and read back with all 30,881 objects (GPX without areas), DXF with all 7,029
texts.
Details: [docs/VGI_FORMAT.md](docs/VGI_FORMAT.md).

## Install and use

QGIS 3.34 or newer, including QGIS 4 (tested with 3.34.4 on Linux, 3.44.12 and 4.4.0 on Windows). *Plugins → Manage and Install Plugins → Install from ZIP*, then
*Vector → Slovak Cadastre VGI Converter* or the Processing toolbox.

```python
import processing
processing.run("vgi:export_vgi", {
    "FOLDER": r"C:\data\export",               # or "INPUT": [list of .vgi files]
    "FORMAT_DRIVERS": "GPKG,ESRI Shapefile,DXF",
    "MERGE": False,                              # one output per VGI file
    "LOAD": False,
    "OUTPUT": r"C:\data\out",
})
```

Main options: several formats at once; one output for all files or one per file; split by VGI layer
(`KLADPAR_areas`, `ZAPPAR_lines` ...); target CRS (EPSG:5514 default, EPSG:5513 exact; anything else uses the
transformation set in QGIS - for ETRS89 use the plugin *S-JTSK Official Transformation*); overwrite protection.
Advanced: input encoding, areal layers, merging of parcel parts, deduplication of shared boundaries, treatment of
parts after the text and of open boundaries. Every export writes `vgi_report.txt`.

## Output layers

Field names have at most 10 characters (Shapefile). Common fields: `source` (file), `ku` (cadastral territory),
`map` (`&B MAPA`), `vgi_layer` (KLADPAR, UOV, ZAPPAR, KATUZ, POPIS, ZNACKY, LINIE, TARCHY, BODY, BPEJ, NESULAD
...), `obj_id`.

| layer | geometry | fields |
|---|---|---|
| `areas` | MultiPolygon | `register` (C / E), `parcis` (`3979.001`), `parcel` (`3979/1`), `base_no`, `sub_no`, `parts`, `area_m2` (graphical), `text`, `note` (closed boundary, invalid geometry with location), other `&A` attributes (`bj`, `nesulad` ...) |
| `lines` | LineString | `key` (line key K; split where K changes), `parcel`, `after_text` (1 = leader after the parcel number), `length_m`, attributes of the object (`hku`, `vb`, `ppu` ...) and of the first point (`e`, `g` ...) |
| `symbols` | Point | `symbol` (S), `scale` (M), `angle_gon` (U), `rotation` (degrees clockwise for QGIS), `key`, `parcel` |
| `texts` | Point | `text`, `height` (H), `font` (F), `anchor` (D), `angle_gon` (U), `rotation`, `key`, `parcel`, `map_scale` (`&B MIERKA`) |
| `points` (optional) | Point | `point_no` (C), `group_no` (B, carried to the following points of the part), `quality` (T, default from `&V`), `z`, `point_id` (`990464-962`) |

## Formats

The list is read from QGIS/GDAL at run time. Verified in QGIS 3.34 / GDAL 3.8 by writing and reading back every
layer: GeoPackage, ESRI File Geodatabase, SpatiaLite (one file, all layers); Shapefile (UTF-8 `.cpg`, text length
from the data), GeoJSON, GeoJSON Seq, FlatGeobuf, GML, MapInfo TAB, CSV (WKT geometry, UTF-8 with BOM) (one file
per layer); **DXF** (one file; DXF layer = VGI layer, texts as TEXT entities, code page ISO-8859-2 because QGIS
writes no code page for cp1250); KML and GPX (always WGS 84, default QGIS transformation; GPX has no polygons);
XLSX and ODS (attributes only); PostgreSQL SQL dump. Not offered: S-57, INTERLIS, GeoRSS, Geoconcept, DGN (no
attributes).

## Limitations

- Verified on one complete territory and samples of another; other territories, towns and older exports not yet.
- The meaning of the codes K, S, F, D, M is not documented in the data; they are passed on unchanged.
- Angle U is read as gon counter-clockwise and height H as metres (mm at 1:1000). This places parcel numbers
  inside narrow parcels along the parcel and a street name along the street; it affects only the display.
- The `KN..._SPM` file of territory 809519 covers part of `KN..._3_2_T` (625 equal numbers, 287 of them with a
  different shape). Merging all files into one output then gives overlapping areas: convert SPM separately.
- Areas with crossing edges in the source are written unchanged and reported (field `note`, report).
- Descriptive data (SPI: areas, land use, owners) are not joined; `area_m2` is the graphical area.

## Develop and test

```bash
python -m pytest -q tests                                         # core, no QGIS (Python 3.10-3.13)
QT_QPA_PLATFORM=offscreen python3 tests/qgis_smoke.py              # with the Python of QGIS
QGIS_VGI_REAL=/path/to/vgi QT_QPA_PLATFORM=offscreen python3 tests/qgis_smoke.py   # plus real data
python tools/mutations.py --qgis python3.12                        # each deliberate bug must fail the tests
python tools/build.py dist                                         # plugin ZIP for plugins.qgis.org
```

33 mutations (26 core, 7 QGIS) are all caught; the tool first checks that the unmodified suites pass. GitHub
Actions run the core tests on Linux and Windows with Python 3.10 and 3.13, flake8, Bandit (as the security scan
of plugins.qgis.org) and the core mutations. Test files in `tests/data` reproduce the syntax of real exports with
invented coordinates; real cadastral files are not part of the repository.

## Authors and origin

Šimon Saloň, Tomáš Minich, Milan Koreň, František Chudý, Julián Tomaštík, Miroslav Kardoš,
Kristián Bene, Daniel Tunák, Daniel Čurila.
The original VGI reader and the polygon assembly are by Tomáš Minich (plugin *KN Vyrovnanie* 0.6.0). The
analysis of real exports comes from the author's application *VGI_SPI_Kataster*. Developed with an AI assistant
under the direction of the authors: see [AI_DISCLOSURE.md](AI_DISCLOSURE.md) and the decision log
[DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md). Slovak user guide: [docs/sk/README.sk.md](docs/sk/README.sk.md).

## Funding

Developed within the project **APVV-23-0289** *Increasing the operational reliability of linear power structures by using data from remote sensing*, supported by the Slovak Research and Development Agency (APVV).

## Licence

Copyright (C) 2026 the authors listed above. GPL-2.0-or-later (as required by the QGIS plugin repository); full text in [LICENSE](LICENSE).
