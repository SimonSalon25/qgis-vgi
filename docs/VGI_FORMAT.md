# VGI - the format and how the plugin maps it to layers

Technical description for developers and for checking results. Every statement carries its source:

- **[R1]** verified on the real export of territory 860018 (31 Dec 2025): `KN860018_1_1.vgi`, `UO860018_4_8.vgi`
  (analysis in the author's application VGI_SPI_Kataster)
- **[R2]** verified on the complete export of territory 809519 (2026): `KN809519_1_2`, `KN809519_3_2_T`,
  `KN809519_SPM`, `UO809519_3_2`, `BJ809519`
- **[S]** STU textbook (Hudecová, Geisse: *Výučba v teréne z mapovania a katastra nehnuteľností*, 2022, ch. 6.1),
  not verified on real files
- **[P]** decision of the plugin where the sources are missing or unclear

## 1. Records

| record | syntax | handling | source |
|---|---|---|---|
| `&V` | `&V KN860018 YX CM 0 0 4` | name, coordinate order `YX`/`XY`; the last number = default quality code `T` of points without `T` | R1, S (meaning) |
| `&R` | `&R ymin xmin ymax xmax scale` | extent, converted to EPSG:5514; may be meaningless (`1110000 150000 1350000 600000` in KN809519_1_2) | R1, R2 |
| `&B` | `&B KEY=value` | file metadata; the value runs to the end of the line (`AKTUAL=30.12.2025   13:08:29`); `&B` without `=` is read as a point | R1 / S |
| `&O` | `&O LAYER number` | new object | R1 |
| `&A` | `&A KEY=value` | object attribute; the value runs to the next `KEY=` or the end of the line (`HKU=CESKA REPUBLIKA`, `VB=Z 2898/15`) | R1 |
| `&L P` | `&L P y x B=990464 C=962 K=1 [T= S= M= U= E= Z= G= P=]` | start of a new part; point attributes are `KEY=value` (B group, C point number, T quality) | R1, R2 |
| `   L` | `   L y x [K= C= T=]` | visible segment | R1 |
| `   P` | `   P y x K=1 S=1310` | **new part** (a single point, layer BODY) | R1 |
| `  NL` | `  NL y x` | invisible move (to an inner ring) | S, R2 |
| `&L y x` | no point code | continuation of the part | P (not found in exports) |
| `&T` | `&T y x 'text' D= F= H= K= [U=]` | text; single or double quotes | R1 |
| continuation | `\tK=1` (tab) after `&T` or `&A` | attributes of the previous record | R2 |
| `&K` | | end; anything after it is ignored | R1 |

Lines end with CRLF [R1], BJ809519 with LF only [R2]; both work. Empty lines and `\x1a` are ignored, unreadable
lines are counted in a warning [P].

## 2. Coordinates

- `YX`: first value Y, second X, both positive [R1, R2].
- EPSG:5514: E = -Y, N = -X; negative values are kept as they are (already EPSG:5514); zero counts as positive [P].
- Plausibility: a point of territory 860018 converted to WGS 84 lies at 49.4762 N, 18.7840 E near Svrčinovec
  (district Čadca), which matches the file (`PPU=Svrčinovec`, border with the Czech Republic `HKU=CESKA
  REPUBLIKA`); territory 809519 lies at 48.94-48.97 N, 18.47-18.57 E (Čičmany area, neighbouring territory Fačkov
  per `HKU=FACKOV`). This checks signs and axis order, not accuracy (the default QGIS transformation was used).

## 3. Encoding

| case | handling |
|---|---|
| whole file ASCII | ASCII |
| whole file valid UTF-8 | UTF-8 [R1: UO860018; R2: all files] |
| UTF-8 with double-encoded texts | every non-ASCII line is tried as `encode('cp1250').decode('cp852')`; the repair is applied to the whole group (`&T` records / other lines) if it raises the sum of Slovak-letter scores [R2: all 58 and 33 texts with diacritics in KN809519_1_2 and _3_2_T, e.g. `'Lazźekova Łboźka'` → Lazčekova úbočka, `'¦ilinsk '` → Žilinská] |
| otherwise | every non-ASCII line on its own: cp1250 or cp852 by the score of Slovak letters; an upper-case letter between lower-case ones (`SvrŔinovec`) and non-letters (`‚`) lower the score; on a tie `&T` → cp852, others → cp1250 [R1: KN860018 has texts in cp852 and attributes in cp1250] |
| forced | parameter *VGI encoding* |

The report lists the encoding of every file, e.g. `CP852 (DOS Latin 2) (2 lines) + Windows-1250 (1 lines)` or
`utf-8 (texts repaired from cp852: 58 lines)`.

## 4. Objects → layers

```
&O object --+- (layer is areal) -- boundary from its parts --> areas   (MultiPolygon)
            +- every part with >= 2 points ------------------> lines   (LineString, split by K)
            +- every single-point part ----------------------> symbols (Point)
            +- every &T record ------------------------------> texts   (Point)
            +- vertices with B, C or Z ----------------------> points  (Point, optional)
```

### 4.1 Areas

Areal layers by default: `KLADPAR`, `UOV` [R1, R2], `BPEJ` [R2], `NESULAD` [R2, SPM file]; the list is a parameter.

Assembly (`core/vgi.py`, `build_polygons_ex`):

1. **Parts** (`boundary_paths`): parts with a symbol (`S=` on the first point) are left out, and parts after the
   first `&T` if the object has a boundary before it. In KLADPAR the boundary precedes `&T`; after it come
   symbols (S=431, S=479, S=489 arrow) and leaders of the parcel number [R1, R2]. Two-point parts with `S=` before
   `&T` exist too [R1].
2. **Edges:** visible segments (`L`) rounded to centimetres; an edge drawn an even number of times (there and back)
   cancels out [P, from T. Minich].
3. **Closing:** if a part with at least 3 points is open and both its ends have degree 1, a closing edge is added
   and `note` says "ring closed by an added edge" [R1: 196 such parts in KN860018].
4. **Rings:** walk through the edge graph; a ring that passes the same vertex twice is split there into simple
   rings (`_split_at_repeats`) [R2: removed *Ring self-intersection* from 6 parcels]. Rings below 1 cm² are dropped.
5. **Holes:** rings sorted by area; nesting depth (majority vote of vertices) tells outer ring (even) from hole
   (odd). Outer rings counter-clockwise, holes clockwise.
6. **Parts:** objects of the same layer with the same number (`PARCIS` / `UO`) in one file become one multipolygon,
   except the null object `0.000` [R1: 677 duplicate `UO` numbers; R2: 105 in UO809519; that they are parts of
   one parcel is an assumption P - the summed area equals the KN area].

If an area cannot be built, the object is not written to `areas`; its lines remain, and the report names it:

- **object without area:** all edges cancel, all points are identical, or the ring has no area
  [R2: 131 of 245 BPEJ objects in BJ809519],
- **area not built:** the boundary does not close [R2: one parcel in SPM with two points].

After assembly in QGIS every area is checked with GEOS. An invalid area is written unchanged and `note` gets the
reason and location [R2: 4 areas with crossing edges in the source, 3 BPEJ and 1 SPM].

### 4.2 Lines

- Every visible part becomes a line, split where the line key `K` changes [R1: ZAPPAR `K=1` → `K=460`]. `K` on a
  point belongs to the connection that ends in that point and stays valid until it changes - like the connection
  type `L` itself [S, P].
- A boundary shared by neighbouring objects of the same layer is written once (option); `parcel` then carries the
  number of the first parcel that drew it.
- `after_text = 1` marks parts after `&T`, e.g. leaders of parcel numbers.
- Vertex attributes `B`, `C`, `T`, `Z` are not copied to lines; they are in `points`.

### 4.3 Numbered boundary points (`points`, optional)

Vertices with `B`, `C` or `Z`; in one file every coordinate is stored once (the number is filled in if only a
later occurrence has it). `B` is valid until another point of the same part changes it (B is written only when it
changes [S, R2]). A missing `T` is taken from the last number of `&V` [S]. Territory 809519: 26,903 points.

### 4.4 Symbols

Single-point parts: layer ZNACKY (`S=69 U=72.96`), BODY (`S=1310`) and symbols at parcel numbers (`S=431 M=0.7`,
`S=479`, arrow `S=489 U=116.63`) [R1, R2].

### 4.5 Texts

`&T` with `H` (height), `F` (font), `D` (anchor), `U` (angle), `K` [R1]; values are passed on unchanged. For the
QGIS style `rotation = (-U · 0.9) mod 360` degrees clockwise is added.

The reading of the angle (gon counter-clockwise from the E axis of EPSG:5514) and of the height (H in metres)
comes from the sample UO 3979/1 (`U=291.00`, `D=1`, `H=1.5`) [P]: then the text starting at its anchor lies inside
the parcel along its long axis, whereas H × MIERKA (2880) would make it longer than the parcel. On territory 809519
[R2] the same reading puts numbers along narrow parcels and the street name "Žilinská" (`U=51.63`) along the
street. The reading is supported, not confirmed by a description of the format.

## 5. Parcel numbers

| VGI | `parcis` | `parcel` | `base_no` | `sub_no` |
|---|---|---|---|---|
| `3122.000` | 3122.000 | 3122 | 3122 | 0 |
| `3979.001` | 3979.001 | 3979/1 | 3979 | 1 |
| `0.000` | 0.000 | 0 | 0 | 0 |

## 6. Header `&B` of real exports

| key | KN860018 [R1] | UO860018 [R1] | KN809519_1_2 [R2] | KN809519_3_2_T [R2] | KN809519_SPM [R2] | UO809519_3_2 [R2] |
|---|---|---|---|---|---|---|
| KVALITA | 1 | 4 | 1 | 3 | 1 | 3 |
| POPIS | VKMc | VMUO | VKMc | VKMn | VKMc | VMUO |
| MIERKA | 1000 | 2880 | 2000 | 2000 | 1000 | 2000 |
| ROZSAH | C | C | E | I | I | C |
| VYHLAS | 18. 10. 2013 | 30.6.2017 | 01. 08. 2014 | 6. 5. 2010 | 1. 1. 1900 | 30. 08. 2016 |
| EXPORT | 1 | 1 | 1 | 1 | 0 | 1 |
| other | | | KVALITAKN=1, KVALITAUO=4 | | | |

`BJ809519`: `MAPA=BJ`, `AKTUAL` only. MAPA goes to field `map`, MIERKA to `map_scale` of texts, all of it to the
report.

## 7. Files of the export of territory 809519 [R2]

| file | content | area | note |
|---|---|---|---|
| KN809519_1_2 | KLADPAR 3,589, ZNACKY, LINIE, TARCHY, POPIS, ZAPPAR | 887.87 ha | all 58 texts double-encoded |
| KN809519_3_2_T | KLADPAR 1,530, ZAPPAR, KATUZ, ZUOB ... | 1,673.29 ha | no overlap with _1_2; 33 texts double-encoded |
| KN809519_SPM | KLADPAR 628, NESULAD 4 | 1,077.80 ha | covers part of _3_2_T: 625 equal numbers, 338 equal shapes, 287 different |
| UO809519_3_2 | UOV 919 | 2,561.16 ha | 105 parts merged |
| BJ809519 | BPEJ 245 (`BJ=`, `K=7`) | 2,561.16 ha | 131 objects without area |

## 8. Differences to the application VGI_SPI_Kataster v0.9 [R1]

| # | pitfall in the application | plugin |
|---|---|---|
| 1 | C parcels only from `_1_2` / `_3_2_t`, the 2025 export has `_1_1` | no assumption about file names |
| 2 | everything read as cp1250 | per-line decision, repair of double-encoded UTF-8 |
| 3 | `&A` value cut at the first space | value to the next key |
| 4 | symbols and leaders after `&T` in the polygon | left out of the boundary, kept in lines/symbols |
| 5 | open rings | closed with a note |
| 6 | duplicate `UO`: first object kept, the rest dropped | merged as parts, `0.000` separate |
| 7 | continuation `   P` not read | new part (point) |
| 8 | parcel `0.000` | kept, `parcel = 0` |
