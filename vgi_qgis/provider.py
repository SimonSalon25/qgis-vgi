# -*- coding: utf-8 -*-
import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .alg_export import ExportVgiAlgorithm
from .alg_load import LoadVgiAlgorithm

NAME = "Slovak Cadastre VGI Converter"


class VgiProvider(QgsProcessingProvider):
    def loadAlgorithms(self):
        self.addAlgorithm(ExportVgiAlgorithm())
        self.addAlgorithm(LoadVgiAlgorithm())

    def id(self):
        return "vgi"

    def name(self):
        return NAME

    def longName(self):
        return NAME + " - VGI cadastral map to vector formats"

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
