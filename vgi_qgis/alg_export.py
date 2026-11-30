# -*- coding: utf-8 -*-
"""Processing algorithm: export VGI to one or more vector formats."""

import datetime
import os
import re

from qgis.core import (QgsCoordinateReferenceSystem, QgsProcessingAlgorithm, QgsProcessingContext,
                       QgsProcessingException, QgsProcessingOutputNumber, QgsProcessingOutputString,
                       QgsProcessingParameterBoolean, QgsProcessingParameterCrs, QgsProcessingParameterEnum,
                       QgsProcessingParameterFolderDestination, QgsProcessingParameterString, QgsProject)

from . import alg_common as ac
from . import compat, formats
from .core.model import DEFAULT_LAYERS, LAYER_ORDER, LAYER_POLY, LAYER_TITLES, Result, extract
from .styles import dxf_style
from .writer import CRS_5514, memory_layer, target_path, write_layer

# QGIS writes the $DWGCODEPAGE header only for ISO encodings (cp1250 leaves it empty - verified in QGIS 3.34)
DXF_ENCODING = "ISO-8859-2"
DXF_SUFFIX = {"areas": "_AREAS", "lines": "", "symbols": "_SYMBOLS", "texts": "_TEXTS", "points": "_POINTS"}
REPORT_NAME = "vgi_report.txt"

_EXACT_CRS = ("EPSG:5514", "EPSG:5513")


def plugin_version():
    path = os.path.join(os.path.dirname(__file__), "metadata.txt")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.startswith("version="):
                    return line.split("=", 1)[1].strip()
    except OSError:
        return "?"
    return "?"


class ExportVgiAlgorithm(QgsProcessingAlgorithm):
    FORMATS = "FORMATS"
    FORMAT_DRIVERS = "FORMAT_DRIVERS"
    LAYERS = "LAYERS"
    MERGE = "MERGE"
    SPLIT = "SPLIT_BY_VGI_LAYER"
    CRS = "CRS"
    LOAD = "LOAD"
    OVERWRITE = "OVERWRITE"
    OUTPUT = "OUTPUT"
    FILES = "FILES"
    N_FILES = "N_FILES"

    def __init__(self):
        super().__init__()
        self._formats = None
        self._invalid = {}

    def formats(self):
        if self._formats is None:
            self._formats = formats.available_formats()
        return self._formats

    def name(self):
        return "export_vgi"

    def displayName(self):
        return "Export VGI to vector formats"

    def group(self):
        return "VGI"

    def groupId(self):
        return "vgi"

    def createInstance(self):
        return ExportVgiAlgorithm()

    def shortHelpString(self):
        return (
            "Converts VGI files of the Slovak cadastre (KN... register C, UO... register E, BJ... soil units) "
            "to one or more vector formats at once: GeoPackage, Shapefile, GeoJSON, FlatGeobuf, DXF, KML, GML, CSV, "
            "File Geodatabase, SpatiaLite, MapInfo, XLSX and any other format GDAL can write in this QGIS.\n\n"
            "Output layers:\n"
            "- areas: parcels KLADPAR (C) and UOV (E), soil units BPEJ and NESULAD as polygons with the parcel "
            "number and graphical area,\n"
            "- lines: drawing of all VGI layers (ZAPPAR, KATUZ, LINIE, TARCHY ...) with the line key,\n"
            "- symbols: map symbols and points,\n"
            "- texts: parcel numbers and place names with height and angle,\n"
            "- points (optional): boundary points with point numbers (B, C, T).\n\n"
            "Areas are checked with GEOS; invalid and unbuilt objects are listed in field note and in the report. "
            "A KN..._SPM file can overlap KN..._3_2_T - then switch off merging of the files.\n\n"
            "Multi-layer formats (GPKG, GDB, SpatiaLite) get one file, the others one file per layer. With several "
            "formats every format gets its own subfolder.\n\n"
            "Coordinates: EPSG:5514 (S-JTSK Krovak East North), optionally EPSG:5513 (exact). Any other target "
            "system uses the transformation set in QGIS - for ETRS89 use the plugin S-JTSK Official "
            "Transformation. KML and GPX are always WGS 84.\n\n"
            "A report (%s) is written to the output folder." % REPORT_NAME
        )

    def initAlgorithm(self, config=None):
        ac.add_input_params(self)
        labels = [f.label for f in self.formats()]
        default = [labels[0]] if labels else None
        p = QgsProcessingParameterEnum(self.FORMATS, "Output formats (several at once)", options=labels,
                                       allowMultiple=True, defaultValue=default)
        try:
            p.setUsesStaticStrings(True)   # models and batches stay valid with another list of formats
        except AttributeError:  # pragma: no cover - QGIS < 3.18
            p.setDefaultValue([0])
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterEnum(
            self.LAYERS, "Layers", options=[LAYER_TITLES[n] for n in LAYER_ORDER], allowMultiple=True,
            defaultValue=[LAYER_ORDER.index(n) for n in DEFAULT_LAYERS]))
        self.addParameter(QgsProcessingParameterBoolean(
            self.MERGE, "Merge all VGI files into one output", defaultValue=True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.SPLIT, "Split by VGI layer (KLADPAR_areas, ZAPPAR_lines ...)", defaultValue=False))
        self.addParameter(QgsProcessingParameterCrs(
            self.CRS, "Target coordinate reference system", defaultValue=QgsCoordinateReferenceSystem(CRS_5514)))
        self.addParameter(QgsProcessingParameterBoolean(
            self.LOAD, "Open the result in the project (first format)", defaultValue=True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.OVERWRITE, "Overwrite existing files", defaultValue=False))
        ac.add_advanced_params(self)
        p = QgsProcessingParameterString(
            self.FORMAT_DRIVERS, "Formats as GDAL driver names, comma separated (replaces the choice above; "
            "for scripts)", optional=True)
        p.setFlags(p.flags() | compat.FLAG_ADVANCED)
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterFolderDestination(self.OUTPUT, "Output folder"))
        self.addOutput(QgsProcessingOutputString(self.FILES, "Files written"))
        self.addOutput(QgsProcessingOutputNumber(self.N_FILES, "Number of files"))

    # ------------------------------------------------------------------
    def _selected_formats(self, parameters, context):
        all_f = self.formats()
        drivers = self.parameterAsString(parameters, self.FORMAT_DRIVERS, context)
        if drivers and drivers.strip():
            vals = [v for v in re.split(r"[,;]", drivers) if v.strip()]
        else:
            raw = parameters.get(self.FORMATS)
            if raw is None:
                vals = []
            elif isinstance(raw, (list, tuple)):
                vals = list(raw)
            else:
                vals = [raw]
        out = []
        for v in vals:
            if isinstance(v, int) or (isinstance(v, str) and v.strip().isdigit()):
                i = int(v)
                f = all_f[i] if 0 <= i < len(all_f) else None
            else:
                f = formats.find_format(v, all_f)
            if f is None:
                raise QgsProcessingException("Format '%s' is not available in this QGIS. Available: %s"
                                             % (v, ", ".join(x.driver for x in all_f)))
            if f not in out:
                out.append(f)
        if not out:
            out = [all_f[0]]
        return out

    def processAlgorithm(self, parameters, context, feedback):
        files = ac.collect_files(self, parameters, context)
        fmts = self._selected_formats(parameters, context)
        layer_idx = self.parameterAsEnums(parameters, self.LAYERS, context) or [LAYER_ORDER.index(n)
                                                                                for n in DEFAULT_LAYERS]
        wanted = [LAYER_ORDER[i] for i in sorted(layer_idx)]
        merge = self.parameterAsBool(parameters, self.MERGE, context)
        split = self.parameterAsBool(parameters, self.SPLIT, context)
        crs = self.parameterAsCrs(parameters, self.CRS, context)
        load = self.parameterAsBool(parameters, self.LOAD, context)
        overwrite = self.parameterAsBool(parameters, self.OVERWRITE, context)
        out_dir = self.parameterAsString(parameters, self.OUTPUT, context)
        opt = ac.options_from(self, parameters, context)
        os.makedirs(out_dir, exist_ok=True)

        if not crs.isValid():
            crs = QgsCoordinateReferenceSystem(CRS_5514)
        warnings = []
        if crs.authid() not in _EXACT_CRS:
            warnings.append("Target system %s: the conversion from EPSG:5514 uses the transformation set in QGIS. "
                            "The QGIS default can differ from the binding RTS service of ÚGKK by metres; for an "
                            "exact conversion use the plugin S-JTSK Official Transformation." % crs.authid())
        for f in fmts:
            if f.driver in formats.WGS84_ONLY:
                warnings.append("%s always stores WGS 84 - QGIS/GDAL reproject with their default transformation "
                                "(not RTS)." % f.driver)
            if f.driver in formats.NO_GEOMETRY:
                warnings.append("%s is a table without geometry - only attributes are written." % f.driver)
        for w in warnings:
            feedback.reportError("Note: " + w, fatalError=False)

        vfs = ac.read_files(self, parameters, context, feedback, files)
        if feedback.isCanceled():
            return {}

        # output groups: everything together, or every VGI file on its own
        if merge:
            groups = [(self._merged_base(vfs), vfs)]
        else:
            groups = [(os.path.splitext(os.path.basename(v.path))[0], [v]) for v in vfs]

        written = []
        report = []
        self._invalid = {}
        total_res = Result()
        multi_fmt = len(fmts) > 1
        steps = max(1, len(groups) * len(fmts))
        step = 0
        loaded = False
        for base, gvfs in groups:
            res = extract(gvfs, opt)
            ac.log_result(feedback, res)
            total_res.log.extend(res.log)
            total_res.warnings.extend(res.warnings)
            for k, v in res.stats.items():
                total_res.stats[k] = total_res.stats.get(k, 0) + v

            # (layer name in the output, kind, core.model.Layer)
            parts = []
            for lname in wanted:
                lay = res.layers[lname]
                if not lay.features:
                    continue
                if split:
                    for vl in lay.vgi_layers():
                        parts.append(("%s_%s" % (vl, lname), lname, lay.subset(vl)))
                else:
                    parts.append((lname, lname, lay))

            for fmt in fmts:
                if feedback.isCanceled():
                    break
                folder = os.path.join(out_dir, _safe(fmt.driver)) if multi_fmt else out_dir
                os.makedirs(folder, exist_ok=True)
                fw = self._write_format(fmt, folder, base, parts, crs, overwrite, context, feedback,
                                        load and not loaded)
                if fw and load and not loaded:
                    loaded = True
                written.extend(fw)
                report.append((fmt, base, fw))
                step += 1
                feedback.setProgress(40.0 + 60.0 * step / steps)

        for item in self._invalid.values():
            msg = ac.invalid_message(item)
            total_res.warnings.append(msg)
            feedback.reportError("Warning: " + msg, fatalError=False)
        total_res.stats["areas_invalid"] = len(self._invalid)
        report_path = os.path.join(out_dir, REPORT_NAME)
        self._write_report(report_path, files, fmts, crs, opt, total_res, report, warnings)
        feedback.pushInfo("Report: %s" % report_path)
        feedback.pushInfo("Files written: %d" % len(written))
        return {self.OUTPUT: out_dir, self.FILES: ";".join(written), self.N_FILES: len(written)}

    # ------------------------------------------------------------------
    @staticmethod
    def _merged_base(vfs):
        if len(vfs) == 1:
            return os.path.splitext(os.path.basename(vfs[0].path))[0]
        kus = set()
        for v in vfs:
            m = re.search(r"(?<!\d)(\d{6})(?!\d)", v.name or os.path.basename(v.path))
            kus.add(m.group(1) if m else "")
        if len(kus) == 1 and "" not in kus:
            return "VGI_%s" % kus.pop()
        return "VGI"

    def _write_format(self, fmt, folder, base, parts, crs, overwrite, context, feedback, load):
        written = []
        used_parts = []
        for out_name, kind, lay in parts:
            if fmt.driver in formats.POINT_LINE_ONLY and kind == LAYER_POLY:
                feedback.reportError("%s: layer %s skipped - the format stores no polygons." % (fmt.driver, out_name),
                                     fatalError=False)
                continue
            used_parts.append((out_name, kind, lay))
        if not used_parts:
            return written
        if fmt.driver == "DXF":
            return self._write_dxf(folder, base, used_parts, crs, overwrite, context, feedback, load)

        paths = set(target_path(folder, base, fmt, None if fmt.multilayer else n) for n, _k, _l in used_parts)
        existing = [p for p in paths if os.path.exists(p)]
        if existing and not overwrite:
            raise QgsProcessingException(
                "Output already exists: %s. Choose another folder or tick 'Overwrite existing files'."
                % ", ".join(sorted(existing)))

        first_in_file = True
        for out_name, kind, lay in used_parts:
            path = target_path(folder, base, fmt, None if fmt.multilayer else out_name)
            inv = []
            ql = memory_layer(lay, out_name, fixed_width=fmt.driver in formats.FIXED_WIDTH, invalid_out=inv)
            for item in inv:
                self._invalid[item[:3]] = item
            append = fmt.multilayer and not first_in_file
            ok, msg, new_path, new_layer = write_layer(ql, path, fmt, out_name, append,
                                                       context.transformContext(), crs)
            if not ok:
                feedback.reportError("%s - %s: writing failed: %s" % (fmt.driver, out_name, msg), fatalError=False)
                continue
            first_in_file = False
            feedback.pushInfo("%s: %s (%d features)" % (fmt.driver, new_path if not fmt.multilayer else
                                                        "%s | %s" % (new_path, new_layer), len(lay.features)))
            if new_path not in written:
                written.append(new_path)
            if load:
                self._load(context, fmt, new_path, new_layer, out_name, kind)
        return written

    def _write_dxf(self, folder, base, parts, crs, overwrite, context, feedback, load):
        """
        DXF through the native QGIS export (the GDAL DXF driver cannot store custom attributes):
        DXF layer = VGI layer (+ _AREAS/_SYMBOLS/_TEXTS/_POINTS), texts as TEXT entities with height and angle.
        """
        import processing
        path = os.path.join(folder, "%s.dxf" % base)
        if os.path.exists(path) and not overwrite:
            raise QgsProcessingException(
                "Output already exists: %s. Choose another folder or tick 'Overwrite existing files'." % path)
        dxf_layers = []
        for out_name, kind, lay in parts:
            ql = memory_layer(lay, out_name)
            suffix = DXF_SUFFIX.get(kind, "")
            ql.startEditing()
            ql.addAttribute(compat.make_field("dxf_layer", compat.T_STRING))
            idx = ql.fields().indexOf("dxf_layer")
            iv = ql.fields().indexOf("vgi_layer")
            for f in ql.getFeatures():
                ql.changeAttributeValue(f.id(), idx, "%s%s" % (f[iv] or "VGI", suffix))
            ql.commitChanges()
            dxf_style(ql, kind)
            context.temporaryLayerStore().addMapLayer(ql)
            dxf_layers.append({"layer": ql.id(), "attributeIndex": idx})
        params = {"LAYERS": dxf_layers, "SYMBOLOGY_MODE": 1, "SYMBOLOGY_SCALE": 1000, "ENCODING": DXF_ENCODING,
                  "CRS": crs, "USE_LAYER_TITLE": False, "FORCE_2D": False, "MTEXT": False,
                  # the parameter has no default value; QGIS 4 rejects the call when it is missing
                  "EXPORT_LINES_WITH_ZERO_WIDTH": False, "OUTPUT": path}
        try:
            processing.run("native:dxfexport", params, context=context, feedback=feedback,
                           is_child_algorithm=True)
        except QgsProcessingException as e:
            feedback.reportError("DXF: writing failed: %s" % e, fatalError=False)
            return []
        feedback.pushInfo("DXF: %s (DXF layers by VGI layer, encoding %s)" % (path, DXF_ENCODING))
        if load:
            details = QgsProcessingContext.LayerDetails(base, context.project() or QgsProject.instance(), base)
            context.addLayerToLoadOnCompletion(path, details)
        return [path]

    @staticmethod
    def _load(context, fmt, path, layer_name, out_name, kind):
        uri = "%s|layername=%s" % (path, layer_name) if fmt.multilayer else path
        details = QgsProcessingContext.LayerDetails(out_name, context.project() or QgsProject.instance(),
                                                    out_name)
        details.setPostProcessor(ac.style_postprocessor(kind))
        context.addLayerToLoadOnCompletion(uri, details)

    @staticmethod
    def _write_report(path, files, fmts, crs, opt, res, report, warnings):
        lines = [
            "VGI export report",
            "Created: %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "Plugin: %s, GDAL: %s" % (plugin_version(), formats.gdal_version()),
            "",
            "Input files (%d):" % len(files),
        ]
        lines += ["  " + f for f in files]
        lines += [
            "",
            "Output CRS: %s" % crs.authid(),
            "Areal layers: %s" % ", ".join(opt.areal),
            "Merge parcel parts: %s; lines without duplicates: %s; ignore parts after text: %s; "
            "close open boundaries: %s" % (_yes(opt.merge_parts), _yes(opt.dedupe_lines),
                                           _yes(opt.skip_after_text), _yes(opt.close_open)),
            "",
            "VGI files:",
        ]
        lines += ["  " + ln for ln in res.log]
        lines += ["", "Summary: " + ac.summary(res.stats), "", "Outputs:"]
        for fmt, base, fw in report:
            lines.append("  %s (%s):" % (fmt.label, base))
            lines += ["    " + f for f in fw] or ["    (nothing written)"]
        if warnings or res.warnings:
            lines += ["", "Notes and warnings (%d):" % (len(warnings) + len(res.warnings))]
            lines += ["  " + w for w in warnings + res.warnings]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def _yes(b):
    return "yes" if b else "no"


def _safe(s):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", s)
