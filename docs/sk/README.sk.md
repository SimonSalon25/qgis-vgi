# Slovak Cadastre VGI Converter – návod po slovensky

Plugin QGIS prevedie súbory **VGI** katastra SR (výmenný formát KOKEŠ: `KN…` register C, `UO…` register E,
`BJ…` BPEJ) do **všetkých vektorových formátov, ktoré vie QGIS zapisovať** – aj do viacerých naraz – alebo ich
načíta do projektu. Rozhranie pluginu je po anglicky, technický popis formátu je v [../VGI_FORMAT.md](../VGI_FORMAT.md).

## Inštalácia

QGIS 3.34 alebo novší vrátane QGIS 4 (testované v 3.34.4 na Linuxe, v 3.44.12 a 4.4.0 na Windows). *Zásuvné moduly → Spravovať a inštalovať zásuvné moduly → Inštalovať zo ZIP*. Potom
*Vektor → Slovak Cadastre VGI Converter* alebo panel nástrojov Processing.

## Nástroje

**Export VGI to vector formats** – hlavný nástroj.

| parameter | význam |
|---|---|
| VGI files / or a folder | súbory `*.vgi` alebo celý priečinok exportu (aj podpriečinky) |
| Output formats | jeden alebo viac formátov naraz (GPKG, SHP, GeoJSON, FlatGeobuf, DXF, KML, GML, CSV, GDB, SpatiaLite, MapInfo, XLSX …) |
| Layers | plochy, línie, značky, texty; voliteľne lomové body s číslom |
| Merge all VGI files into one output | áno = jeden výstup; nie = výstup pre každý súbor (odporúčané, ak je medzi súbormi `KN…_SPM`) |
| Split by VGI layer | `KLADPAR_areas`, `ZAPPAR_lines` … |
| Target CRS | EPSG:5514 (predvolené), 5513 presne; iný systém použije transformáciu QGIS – na ETRS89 plugin *S-JTSK Official Transformation* |
| Overwrite existing files | bez neho nástroj skončí chybou, ak výstup existuje |

Rozšírené: kódovanie VGI (automaticky po riadkoch), plošné vrstvy (`KLADPAR,UOV,BPEJ,NESULAD`), spájanie dielov
parciel, spoločné hranice v líniách len raz, vynechanie častí za textom, uzatváranie neuzavretých obvodov,
formáty ako skratky GDAL (pre skripty). Každý export zapíše protokol `vgi_report.txt`.

**Load VGI into the project** – načíta VGI ako vrstvy so štýlom: farby vrstiev podľa KOKEŠ, texty ako popisy
s výškou a uhlom z VGI.

## Výstupné vrstvy a polia

Spoločné polia: `source` (súbor), `ku` (kód KÚ), `map` (`&B MAPA`), `vgi_layer` (vrstva VGI), `obj_id`.

| vrstva | polia |
|---|---|
| `areas` – parcely, BPEJ, nesúlad | `register` (C/E), `parcis` (`3979.001`), `parcel` (`3979/1`), `base_no` (kmeň), `sub_no` (poddelenie), `parts` (počet dielov), `area_m2` (**grafická** výmera), `text`, `note` (poznámka: doplnené uzavretie, neplatná geometria), ďalšie atribúty `&A` |
| `lines` – kresba | `key` (kľúč línie K), `parcel`, `after_text` (1 = spojka čísla parcely), `length_m`, atribúty objektu (`hku`, `vb`, `ppu` …) |
| `symbols` – značky | `symbol` (S), `scale` (M), `angle_gon` (U), `rotation` (pre QGIS), `key`, `parcel` |
| `texts` – texty | `text`, `height` (H), `font` (F), `anchor` (D), `angle_gon`, `rotation`, `key`, `parcel`, `map_scale` |
| `points` – lomové body (voliteľné) | `point_no` (C), `group_no` (B), `quality` (T), `z`, `point_id` (`990464-962`) |

## Čo plugin rieši

- dvojito kódované texty v UTF-8 (export 2026: `'Lazźekova Łboźka'` → Lazčekova úbočka),
- texty v cp852 a atribúty v cp1250 v jednom súbore,
- hodnoty s medzerami (`HKU=CESKA REPUBLIKA`), atribúty na samostatnom riadku (`\tK=1`),
- ľubovoľné názvy súborov (`_1_1`, `_1_2`, `_3_2_T`, `_SPM` …),
- spojky a značky pri čísle parcely mimo polygónu, otvory, viacdielne parcely, obvody dotýkajúce sa samých seba,
- objekty bez plochy (BPEJ), kontrola platnosti GEOS s dôvodom v poli `note`.

## Obmedzenia

- Overené na celom KÚ 809519 a ukážkach KÚ 860018; iné územia zatiaľ nie.
- Význam kódov K, S, F, D, M nie je v dátach popísaný – prenášajú sa bez výkladu.
- Súbor `KN…_SPM` sa v KÚ 809519 prekrýva s `KN…_3_2_T` – spracuj ho zvlášť.
- Údaje SPI (výmera z katastra, druh pozemku, vlastníci) sa nepripájajú.
