# -*- coding: utf-8 -*-
"""Processing algorithm: load VGI as layers (temporary, or to any format offered by Processing)."""

from qgis.core import (QgsCoordinateReferenceSystem, QgsFeature, QgsFeatureSink, QgsFields, QgsProcessingAlgorithm,
                       QgsProcessingParameterFeatureSink)

from . import alg_common as ac
from . import compat
from .core.model import DEFAULT_LAYERS, GEOM_OF, LAYER_LINE, LAYER_POLY, LAYER_PT, LAYER_SYM, LAYER_TEXT, extract
from .writer import CRS_5514, WKB_OF, memory_layer

_FAST_INSERT = compat._pick(lambda: QgsFeatureSink.Flag.FastInsert, lambda: QgsFeatureSink.FastInsert)


class LoadVgiAlgorithm(QgsProcessingAlgorithm):
    SINKS = [
        (LAYER_POLY, "AREAS", "Areas (parcels)", compat.SRC_POLYGON),
        (LAYER_LINE, "LINES", "Lines", compat.SRC_LINE),
        (LAYER_SYM, "SYMBOLS", "Symbols", compat.SRC_POINT),
        (LAYER_TEXT, "TEXTS", "Texts", compat.SRC_POINT),
        (LAYER_PT, "POINTS", "Numbered boundary points", compat.SRC_POINT),
    ]

    def name(self):
        return "load_vgi"

    def displayName(self):
        return "Load VGI into the project"

    def group(self):
        return "VGI"

    def groupId(self):
        return "vgi"

    def createInstance(self):
        return LoadVgiAlgorithm()

    def shortHelpString(self):
        return (
            "Loads VGI files of the Slovak cadastre as layers: areas (parcels), lines, symbols, texts and, "
            "optionally, numbered boundary points. Several files are merged into common layers (field 'source' "
            "tells the origin).\n\n"
            "Each output can be a temporary layer or a file in any format offered by Processing. To export to "
            "several formats at once use 'Export VGI to vector formats'.\n\n"
            "Coordinates are in EPSG:5514. Texts are shown as labels with the height and angle from VGI."
        )

    def initAlgorithm(self, config=None):
        ac.add_input_params(self)
        ac.add_advanced_params(self)
        for lname, pid, title, src in self.SINKS:
            self.addParameter(QgsProcessingParameterFeatureSink(pid, title, src, optional=True,
                                                                createByDefault=lname in DEFAULT_LAYERS))

    def processAlgorithm(self, parameters, context, feedback):
        files = ac.collect_files(self, parameters, context)
        opt = ac.options_from(self, parameters, context)
        vfs = ac.read_files(self, parameters, context, feedback, files)
        if feedback.isCanceled():
            return {}
        res = extract(vfs, opt)
        ac.log_result(feedback, res)
        crs = QgsCoordinateReferenceSystem(CRS_5514)
        out = {}
        for i, (lname, pid, title, _src) in enumerate(self.SINKS):
            if parameters.get(pid) is None:
                continue
            lay = res.layers[lname]
            inv = []
            ql = memory_layer(lay, lname, invalid_out=inv)
            for item in inv:
                feedback.reportError("Warning: " + ac.invalid_message(item), fatalError=False)
            fields = QgsFields(ql.fields())
            sink, dest = self.parameterAsSink(parameters, pid, context, fields, WKB_OF[GEOM_OF[lname]], crs)
            if sink is None:
                continue
            for f in ql.getFeatures():
                if feedback.isCanceled():
                    break
                nf = QgsFeature(fields)
                nf.setGeometry(f.geometry())
                nf.setAttributes(f.attributes())
                sink.addFeature(nf, _FAST_INSERT)
            out[pid] = dest
            if context.willLoadLayerOnCompletion(dest):
                details = context.layerToLoadOnCompletionDetails(dest)
                details.name = title
                details.setPostProcessor(ac.style_postprocessor(lname))
            feedback.pushInfo("%s: %d features" % (title, len(lay.features)))
            feedback.setProgress(40.0 + 12.0 * (i + 1))
        return out
