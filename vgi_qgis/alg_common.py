# -*- coding: utf-8 -*-
"""Parameters and steps shared by the algorithms: choice of VGI files, encoding, polygon options."""

import os

from qgis.core import (QgsProcessingException, QgsProcessingLayerPostProcessorInterface,
                       QgsProcessingParameterBoolean, QgsProcessingParameterEnum, QgsProcessingParameterFile,
                       QgsProcessingParameterMultipleLayers, QgsProcessingParameterString)

from . import compat
from .core.model import DEFAULT_AREAL, Options
from .core.vgi import parse_vgi
from .styles import apply_style

ENCODING_CHOICES = [("Automatic (UTF-8, otherwise cp1250/cp852 per line)", None),
                    ("UTF-8", "utf-8"),
                    ("Windows-1250", "cp1250"),
                    ("CP852 (DOS Latin 2)", "cp852"),
                    ("ISO-8859-2", "iso8859_2")]

P_INPUT = "INPUT"
P_FOLDER = "FOLDER"
P_ENCODING = "ENCODING"
P_AREAL = "AREAL"
P_MERGE_PARTS = "MERGE_PARTS"
P_DEDUPE = "DEDUPE_LINES"
P_SKIP_AFTER_TEXT = "SKIP_AFTER_TEXT"
P_CLOSE_OPEN = "CLOSE_OPEN"

# post-processors must stay alive until QGIS has loaded the layers (otherwise Python deletes them)
_POSTPROCESSORS = []


class StylePostProcessor(QgsProcessingLayerPostProcessorInterface):
    def __init__(self, kind):
        super().__init__()
        self.kind = kind

    def postProcessLayer(self, layer, context, feedback):
        try:
            apply_style(layer, self.kind)
        except Exception as e:  # a style is only a viewing aid; it must not break the algorithm
            feedback.pushInfo("Could not style layer %s: %s" % (self.kind, e))


def style_postprocessor(kind):
    pp = StylePostProcessor(kind)
    _POSTPROCESSORS.append(pp)
    return pp


def add_input_params(alg):
    alg.addParameter(QgsProcessingParameterMultipleLayers(
        P_INPUT, "VGI files (*.vgi)", compat.SRC_FILE, optional=True))
    alg.addParameter(QgsProcessingParameterFile(
        P_FOLDER, "or a folder with VGI files (subfolders included)", behavior=compat.FILE_FOLDER, optional=True))


def add_advanced_params(alg):
    adv = [
        QgsProcessingParameterEnum(P_ENCODING, "VGI encoding", options=[c[0] for c in ENCODING_CHOICES],
                                   defaultValue=0),
        QgsProcessingParameterString(P_AREAL, "Areal VGI layers (polygons are built)",
                                     defaultValue=",".join(DEFAULT_AREAL)),
        QgsProcessingParameterBoolean(P_MERGE_PARTS, "Merge parcel parts with the same number (except 0.000)",
                                      defaultValue=True),
        QgsProcessingParameterBoolean(P_DEDUPE, "Lines: store a boundary shared by neighbours only once",
                                      defaultValue=True),
        QgsProcessingParameterBoolean(P_SKIP_AFTER_TEXT,
                                      "Areas: ignore parts after the text (leaders and symbols of parcel numbers)",
                                      defaultValue=True),
        QgsProcessingParameterBoolean(P_CLOSE_OPEN, "Areas: close an open boundary (with a note)",
                                      defaultValue=True),
    ]
    for p in adv:
        p.setFlags(p.flags() | compat.FLAG_ADVANCED)
        alg.addParameter(p)


def collect_files(alg, parameters, context):
    files = [p for p in (alg.parameterAsFileList(parameters, P_INPUT, context) or []) if p]
    folder = alg.parameterAsFile(parameters, P_FOLDER, context)
    if folder:
        if not os.path.isdir(folder):
            raise QgsProcessingException("Folder does not exist: %s" % folder)
        for root, _dirs, names in os.walk(folder):
            for n in sorted(names):
                if n.lower().endswith(".vgi"):
                    files.append(os.path.join(root, n))
    seen = set()
    out = []
    for f in files:
        key = os.path.normcase(os.path.abspath(f))
        if key not in seen:
            seen.add(key)
            out.append(f)
    if not out:
        raise QgsProcessingException("Give VGI files or a folder that contains *.vgi files.")
    return out


def options_from(alg, parameters, context):
    areal = [t.strip().upper() for t in (alg.parameterAsString(parameters, P_AREAL, context) or "").split(",")
             if t.strip()]
    return Options(
        areal=areal,
        merge_parts=alg.parameterAsBool(parameters, P_MERGE_PARTS, context),
        dedupe_lines=alg.parameterAsBool(parameters, P_DEDUPE, context),
        skip_after_text=alg.parameterAsBool(parameters, P_SKIP_AFTER_TEXT, context),
        close_open=alg.parameterAsBool(parameters, P_CLOSE_OPEN, context),
    )


def read_files(alg, parameters, context, feedback, files):
    enc = ENCODING_CHOICES[alg.parameterAsEnum(parameters, P_ENCODING, context)][1]
    vfs = []
    for i, path in enumerate(files):
        if feedback.isCanceled():
            break
        feedback.pushInfo("Reading %s" % path)
        try:
            vfs.append(parse_vgi(path, enc))
        except OSError as e:
            raise QgsProcessingException("Cannot read %s: %s" % (path, e))
        feedback.setProgress(40.0 * (i + 1) / len(files))
    return vfs


def summary(st):
    """One-line summary of core.model statistics."""
    return ("objects %d -> areas %d (parts merged %d, rings closed %d, invalid by GEOS %d), objects without area "
            "%d, areas not built %d, lines %d (duplicate segments skipped %d), symbols %d, texts %d, points %d" % (
                st.get("objects", 0), st.get("areas", 0), st.get("parts_merged", 0), st.get("rings_closed", 0),
                st.get("areas_invalid", 0), st.get("areas_zero", 0), st.get("areas_failed", 0),
                st.get("lines", 0), st.get("segments_duplicate", 0), st.get("symbols", 0), st.get("texts", 0),
                st.get("points", 0)))


def log_result(feedback, res):
    for line in res.log:
        feedback.pushInfo(line)
    feedback.pushInfo(summary(res.stats))
    for w in res.warnings[:200]:
        feedback.reportError("Warning: " + w, fatalError=False)
    if len(res.warnings) > 200:
        feedback.reportError("... and %d more warnings (all of them are in the report)" % (len(res.warnings) - 200),
                             fatalError=False)


def invalid_message(item):
    return "%s: %s %s (%s) - invalid geometry (GEOS): %s" % (item[0], item[1], item[2], item[3] or "-", item[4])
