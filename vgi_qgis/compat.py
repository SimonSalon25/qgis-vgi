# -*- coding: utf-8 -*-
"""Compatibility of QGIS 3.x and 4 (scoped enums, QMetaType)."""

from qgis.core import (Qgis, QgsProcessing, QgsProcessingParameterDefinition, QgsProcessingParameterFile,
                       QgsVectorFileWriter, QgsWkbTypes)


def _pick(*getters):
    for g in getters:
        try:
            v = g()
        except AttributeError:
            continue
        if v is not None:
            return v
    raise AttributeError("enum not found")


SRC_FILE = _pick(lambda: Qgis.ProcessingSourceType.File, lambda: QgsProcessing.TypeFile)
SRC_POLYGON = _pick(lambda: Qgis.ProcessingSourceType.VectorPolygon, lambda: QgsProcessing.TypeVectorPolygon)
SRC_LINE = _pick(lambda: Qgis.ProcessingSourceType.VectorLine, lambda: QgsProcessing.TypeVectorLine)
SRC_POINT = _pick(lambda: Qgis.ProcessingSourceType.VectorPoint, lambda: QgsProcessing.TypeVectorPoint)
FILE_FOLDER = _pick(lambda: Qgis.ProcessingFileParameterBehavior.Folder, lambda: QgsProcessingParameterFile.Folder)
FLAG_ADVANCED = _pick(lambda: Qgis.ProcessingParameterFlag.Advanced,
                      lambda: QgsProcessingParameterDefinition.FlagAdvanced)

WKB_MULTIPOLYGON = _pick(lambda: Qgis.WkbType.MultiPolygon, lambda: QgsWkbTypes.MultiPolygon)
WKB_LINESTRING = _pick(lambda: Qgis.WkbType.LineString, lambda: QgsWkbTypes.LineString)
WKB_POINT = _pick(lambda: Qgis.WkbType.Point, lambda: QgsWkbTypes.Point)

ACTION_NEW_FILE = _pick(lambda: QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile,
                        lambda: QgsVectorFileWriter.CreateOrOverwriteFile)
ACTION_NEW_LAYER = _pick(lambda: QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer,
                         lambda: QgsVectorFileWriter.CreateOrOverwriteLayer)
WRITER_NO_ERROR = _pick(lambda: QgsVectorFileWriter.WriterError.NoError, lambda: QgsVectorFileWriter.NoError)

try:
    from qgis.PyQt.QtCore import QMetaType
    T_STRING = QMetaType.Type.QString
    T_INT = QMetaType.Type.Int
    T_DOUBLE = QMetaType.Type.Double
except (ImportError, AttributeError):  # pragma: no cover - older PyQt5 without QMetaType.Type
    from qgis.PyQt.QtCore import QVariant
    T_STRING = QVariant.String
    T_INT = QVariant.Int
    T_DOUBLE = QVariant.Double

TYPE_MAP = {"str": T_STRING, "int": T_INT, "float": T_DOUBLE}


def make_field(name, typ, length=0, prec=0):
    """QgsField for QGIS < 3.38 (QVariant) and 3.38+/4 (QMetaType)."""
    from qgis.core import QgsField
    try:
        return QgsField(name, typ, len=length, prec=prec)
    except TypeError:
        from qgis.PyQt.QtCore import QVariant
        m = {T_STRING: QVariant.String, T_INT: QVariant.Int, T_DOUBLE: QVariant.Double}
        return QgsField(name, m.get(typ, typ), len=length, prec=prec)
