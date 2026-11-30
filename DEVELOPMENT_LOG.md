# Decision log

Numbered decisions and findings of the development (30 November 2026). "AI mistake" marks errors of the AI
assistant that the checks caught; they are kept as material for the paper on AI-assisted development.

1. **Starting point.** The plugin *KN Vyrovnanie* 0.6.0 (Tomáš Minich) contains a VGI reader (`core/vgi.py`) used
   only as a reference for aligning INSPIRE parcels. Decision: a separate plugin for converting VGI, built on that
   reader.
2. **State of the art.** The plugin *Vgi2Shp* (plugins.qgis.org, ID 500) writes ESRI Shapefile only. Decision:
   every format GDAL can write, several at once, Processing algorithms for batch use and models.
3. **Format sources.** STU textbook (ch. 6.1) and the author's analysis of the real export of territory 860018
   (`VGI_FORMAT_1.md`, application VGI_SPI_Kataster). Taken over from the analysis: encoding per line, values with
   spaces, `   P` as a new point, parts after `&T` not in the polygon, closing of open rings, merging of duplicate
   `UO` numbers except `0.000`, no assumption about file names. Tests: `test_mixed_encoding_per_line`,
   `test_attr_values_with_spaces`, `test_body_continuation_p_is_new_point`, `test_hole_and_leader_after_text`,
   `test_open_ring_closed_with_note`, `test_extract_layers`.
4. **Encoding order.** The original reader tried cp1250 before UTF-8; cp1250 decodes almost any bytes, so a UTF-8
   file would have been read wrongly without an error. Now: ASCII, then strict UTF-8, then a per-line decision.
5. **Formats.** The list is read from QGIS at run time. Not offered: S-57, INTERLIS, GeoRSS, Geoconcept (fixed
   schema) and DGN (creating attribute fields fails - found by the format test).
6. **DXF.** *AI mistake:* the first export test only checked that DXF files existed; the GDAL DXF driver cannot
   create custom fields, so the files were empty. The test now reads back every written file and compares feature
   counts. DXF is written by the native QGIS export: DXF layer = VGI layer, texts as TEXT entities. QGIS leaves
   `$DWGCODEPAGE` empty for cp1250, so ISO-8859-2 is used (checked in the file).
7. **Text angle and height.** Rendering parcel UO 3979/1 showed that H × MIERKA (2880) makes the number longer
   than the parcel; H is read as metres. The angle as gon counter-clockwise from the E axis places the number,
   started at its anchor, inside the parcel. Later confirmed on territory 809519 (numbers along narrow parcels,
   a street name along the street). Still an assumption, stated in the documentation.
8. **Real data of territory 809519 (5 files, 7,519 objects).** New findings: valid UTF-8 files with double-encoded
   texts (all 91 texts with diacritics), attributes on their own tab-indented line, point numbers `B`/`C` and
   quality `T`, layer NESULAD, 131 zero-area BPEJ objects, 6 parcels with *Ring self-intersection*, `KN..._SPM`
   overlapping `KN..._3_2_T`. Changes: repair of double-encoded texts decided per file (single ambiguous lines
   like `Vyhĺany`/`Vyhňany` follow the majority), splitting of rings at repeated vertices, zero-area objects
   reported separately, optional layer of numbered points, GEOS check with the reason in `note`. Result: KN of
   quality 1 and 3 add up to the UO and BPEJ area (2,561.16 ha) without overlaps; 0 invalid KN and UO parcels.
9. **Zero coordinate.** A test with a coordinate 0 showed that zero was not negated to EPSG:5514. Fixed (zero is
   positive). Real data never contain 0, test kept.
10. **Mutation check (core).** The first run left 4 mutations alive:
    - two-point symbol parts before `&T` were not in any test → test added;
    - *AI mistake:* the test for self-touching rings was drawn so that the walk split the ring by itself and the
      splitting code was never used → geometry changed so that the walk passes the repeated vertex;
    - the guard against merging the null object `0.000` was written twice, so a mutation of one copy changed
      nothing → redundant guard removed;
    - a change of the line key in the middle of a part was not tested → test added. *AI mistake:* the new test
      first expected the key to apply to the following segment; the code (and the STU description: the key, like
      the connection type, belongs to the point the connection ends in) applies it to the segment ending there.
      The test was wrong, not the code.
11. **Mutation check (QGIS).** A failed write of one format was only reported, not tested (polygons to GPX, DGN)
    → the test now fails on any write failure; label rotation was not tested → added. The closing of rings in
    `writer.py` duplicates the core, so its mutation changes nothing (equivalent, not used). *AI mistake:* a new
    test line crashed QGIS (a temporary `settings()` object), so every QGIS mutation looked "caught". The
    mutation tool now runs the unmodified suites first and stops if they fail.
12. **Publishing.** Separate repository `qgis-vgi` (other authors than `qgis-plugins`, own DOI), English user
    interface and field names, Slovak user guide in `docs/sk`. `qgisMinimumVersion=3.34` (the tested version),
    no `qgisMaximumVersion` until a test in QGIS 4. Icon as SVG (no binary files). Real cadastral files are not in
    the repository; test files reproduce their syntax with invented coordinates.
13. **Authors, funding, copyright (30 November 2026).** Affiliation "Department of Forest Resource Planning and
    Informatics, Faculty of Forestry, Technical University in Zvolen" for all authors except Tomáš Minich (no
    affiliation); ORCID of Daniel Čurila added. Author order kept. Funding: project APVV-23-0289, as in the other
    repositories. Copyright held by the authors. Co-authors' contribution described as in `sjtsk`.
14. **Test in QGIS 3.44.12 and 4.4.0 on Windows (30 November 2026).** Run by the AI assistant on the author's
    computer (computer use of the Claude app) with the real files of territory 809519. QGIS 4 lists the plugin as
    incompatible without `qgisMaximumVersion` → `4.99` (plugins.qgis.org decides QGIS 4 compatibility by this
    field only). Three faults found that the headless QGIS 3.34 test did not show:
    - DXF failed in QGIS 4: `native:dxfexport` has a boolean `EXPORT_LINES_WITH_ZERO_WIDTH` without a default
      value, and QGIS 4 refuses the call when it is missing. Fixed by passing `False`. QGIS 3.34 accepts the call
      either way, so no mutation can catch it here; it is covered by the QGIS 4 test only.
    - GeoJSON Seq: QGIS 4.4 reports three extensions ("geojsonl geojsons json"); the file name got all three.
      The first one is used now.
    - *AI mistake:* the text labels did not allow overlaps, so the label engine dropped colliding texts in the map
      and in the DXF: 634 of 7,029 texts (KLADPAR 5,187 of 5,744) in every QGIS version. The earlier DXF test
      had only 8 texts that did not collide. Now all texts are drawn (as in KOKEŠ); new smoke-test check with two
      texts on one spot and a mutation that removes the fix (caught).
    After the fixes: identical counts and areas in 3.44.12 and 4.4.0, all 18 formats written and read back with
    30,881 objects each (GPX without areas), DXF with all 7,029 texts.
