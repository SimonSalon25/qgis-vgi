# Use of generative AI

This plugin was developed with a generative AI assistant. We state this openly because the way the work was done
is itself one of the results we want to share (see the planned paper on AI-assisted development in GIS).

## Tools

| tool | where |
|---|---|
| **Claude Opus 5.5** (Anthropic) in the claude.ai agent workspace, one session on 30 November 2026 | the extended VGI reader, the plugin, tests, mutation check, documentation, this file |
| an AI assistant in the development of the author's application *VGI_SPI_Kataster* (2026; model not recorded) | the analysis of the real export of territory 860018 (`VGI_FORMAT_1.md`), on which the reader builds |
| no AI involvement documented | the original VGI reader and polygon assembly by Tomáš Minich (plugin *KN Vyrovnanie* 0.6.0) |

## Division of work

**Author (human), Šimon Saloň:**
- defined the problem (cadastral VGI files that QGIS cannot open, a conversion service used until now) and the
  requirements (as many output formats as possible, honest documentation);
- supplied the analysis of real exports from his own application and the real files of territories 860018 and
  809519 that the plugin was tested on;
- made the decisions recorded in [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) (e.g. a separate repository, English
  user interface, the list of authors);
- did not review the code line by line. He reviewed its behaviour through the test descriptions, the reports and
  the rendered maps of his own data. On 30 November 2026 he had the AI assistant run the test in QGIS 3.44.12 and
  4.4.0 on his own computer (Windows), under his supervision.

**Co-author (human), Tomáš Minich:** wrote the original VGI reader and the assembly of polygons from edges
(cancellation of edges drawn there and back, nesting of rings), which the plugin keeps.

**Co-authors (humans):** Milan Koreň, František Chudý, Julián Tomaštík, Miroslav Kardoš, Kristián Bene, Daniel Tunák
and Daniel Čurila (Department of Forest Resource Planning and Informatics, Faculty of Forestry, Technical University in Zvolen)
work in GIS and forest mapping. In consultations with them the practical problems were identified that this work
then solved with the AI assistant.

**AI assistant:**
- extended the reader and wrote the plugin, the tests, the mutation check and the documentation;
- ran the plugin on the author's real files in a headless QGIS 3.34 (Linux), compared areas, overlaps and the
  position of parcel numbers, and rendered maps for a visual check;
- ran the plugin in QGIS 3.44.12 and 4.4.0 on the author's computer (Windows), through the desktop computer-use
  function of the Claude app, while the author watched: installation, loading, export to all formats and read-back
  in the QGIS Python console;
- proposed options for decisions; the author chose.

## How AI output was checked

Nothing is accepted because the AI says it works. Every change carries an entry in the decision log, a test, and
a **mutation check**: the fix is deliberately broken and the tests must fail (33 mutations, all caught; the tool
first checks that the unmodified suites pass). The plugin was run on complete real exports and every output file
was read back. Mistakes of the AI caught by this process are listed in the decision log; they are part of the
material for the paper. Among them: a DXF output that was silently empty while a weak test passed, a test whose
example did not exercise the code it was meant to test, two mutations that changed nothing, a test that crashed
QGIS so that every mutation looked "caught", and a wrong assumption in a test about which segment a line key
belongs to.
