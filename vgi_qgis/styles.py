# -*- coding: utf-8 -*-
"""
Simple styles of the output layers: colours of the VGI layers after the KOKEŠ conventions (STU textbook,
table 6.11) and VGI texts as labels with their height and angle. A style is only a viewing aid; data are
not changed.
"""

from qgis.core import (Qgis, QgsCategorizedSymbolRenderer, QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol,
                       QgsNullSymbolRenderer, QgsPalLayerSettings, QgsProperty, QgsRendererCategory,
                       QgsSingleSymbolRenderer, QgsTextFormat, QgsUnitTypes, QgsVectorLayerSimpleLabeling,
                       QgsWkbTypes)
from qgis.PyQt.QtGui import QColor

from .compat import _pick

# KOKEŠ colours: KLADPAR black, UOV light green, ZAPPAR grey, KATUZ light cyan ...
LAYER_COLORS = {
    "KLADPAR": "#000000",
    "UOV": "#2e9e3a",
    "ZAPPAR": "#7f7f7f",
    "KATUZ": "#00a6a6",
    "ZUOB": "#0090c0",
    "POPIS": "#1f7a1f",
    "ZNACKY": "#9b59b6",
    "LINIE": "#6c2a8c",
    "OBVODPPU": "#e67e22",
    "OBVODOKO": "#3498db",
    "TARCHY": "#1f3fbf",
    "BPEJ": "#5dade2",
    "BODY": "#d62728",
    "NESULAD": "#c0392b",
}
DEFAULT_COLOR = "#555555"

_GEOM_POLY = _pick(lambda: Qgis.GeometryType.Polygon, lambda: QgsWkbTypes.PolygonGeometry)
_GEOM_LINE = _pick(lambda: Qgis.GeometryType.Line, lambda: QgsWkbTypes.LineGeometry)
_MAP_UNITS = _pick(lambda: Qgis.RenderUnit.MapUnits, lambda: QgsUnitTypes.RenderMapUnits)
_OVER_POINT = _pick(lambda: Qgis.LabelPlacement.OverPoint, lambda: QgsPalLayerSettings.OverPoint)
_OVERLAP = Qgis.LabelOverlapHandling.AllowOverlapIfRequired  # QGIS >= 3.26
_P_SIZE = _pick(lambda: QgsPalLayerSettings.Property.Size, lambda: QgsPalLayerSettings.Size)
_P_ROT = _pick(lambda: QgsPalLayerSettings.Property.LabelRotation, lambda: QgsPalLayerSettings.LabelRotation)
_P_QUAD = _pick(lambda: QgsPalLayerSettings.Property.OffsetQuad, lambda: QgsPalLayerSettings.OffsetQuad)


def _symbol(geom_type, color):
    if geom_type == _GEOM_POLY:
        return QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": color, "outline_width": "0.2"})
    if geom_type == _GEOM_LINE:
        return QgsLineSymbol.createSimple({"color": color, "width": "0.2"})
    return QgsMarkerSymbol.createSimple({"name": "circle", "color": color, "size": "1.2",
                                         "outline_style": "no"})


def _categorized(layer):
    idx = layer.fields().indexOf("vgi_layer")
    if idx < 0:
        return
    values = sorted(v for v in layer.uniqueValues(idx) if v)
    gt = layer.geometryType()
    cats = [QgsRendererCategory(v, _symbol(gt, LAYER_COLORS.get(v, DEFAULT_COLOR)), v) for v in values]
    layer.setRenderer(QgsCategorizedSymbolRenderer("vgi_layer", cats))


def _text_labels(layer):
    """VGI texts as labels: height H, angle U and anchor D from VGI."""
    layer.setRenderer(QgsNullSymbolRenderer())
    pal = QgsPalLayerSettings()
    pal.fieldName = "text"
    pal.placement = _OVER_POINT
    # every VGI text is drawn (as in KOKEŠ); without this the label engine drops texts that collide,
    # in the map and in the DXF (634 of 7,029 texts in territory 809519)
    placement = pal.placementSettings()
    placement.setOverlapHandling(_OVERLAP)
    pal.setPlacementSettings(placement)
    fmt = QgsTextFormat()
    fmt.setSizeUnit(_MAP_UNITS)
    fmt.setSize(1.5)
    fmt.setColor(QColor("#000000"))
    pal.setFormat(fmt)
    props = pal.dataDefinedProperties()
    # H = text height in mm at 1:1000, i.e. metres on the ground (assumption: with MIERKA=2880 of UO maps,
    # H * 2.88 would make texts longer than their parcels; H in metres fits KN and UO samples)
    props.setProperty(_P_SIZE, QgsProperty.fromExpression('coalesce("height", 1.5)'))
    props.setProperty(_P_ROT, QgsProperty.fromExpression('coalesce("rotation", 0)'))
    # D=5 centre, D=1 lower left corner (assumption after the STU textbook, not verified)
    props.setProperty(_P_QUAD, QgsProperty.fromExpression('CASE WHEN "anchor" = 1 THEN 2 ELSE 4 END'))
    pal.setDataDefinedProperties(props)
    layer.setLabeling(QgsVectorLayerSimpleLabeling(pal))
    layer.setLabelsEnabled(True)


def _kind(kind):
    """'areas' | 'lines' | 'symbols' | 'texts' | 'points', also with a VGI layer prefix (KLADPAR_lines)."""
    return kind.rsplit("_", 1)[-1]


def apply_style(layer, kind):
    if layer is None or not layer.isValid():
        return
    if _kind(kind) == "texts":
        _text_labels(layer)
    else:
        _categorized(layer)
    layer.triggerRepaint()


def dxf_style(layer, kind):
    """Style for the DXF export: areas without fill (otherwise hatches), symbols as small blocks, texts as TEXT."""
    kind = _kind(kind)
    if kind == "texts":
        _text_labels(layer)
        return
    _categorized(layer)
    r = layer.renderer()
    if kind == "areas" and r is not None:
        for i, cat in enumerate(r.categories()):
            color = cat.symbol().symbolLayer(0).strokeColor().name()
            r.updateCategorySymbol(i, QgsFillSymbol.createSimple(
                {"style": "no", "outline_color": color, "outline_width": "0.2"}))
    if r is None:
        layer.setRenderer(QgsSingleSymbolRenderer(_symbol(layer.geometryType(), DEFAULT_COLOR)))
