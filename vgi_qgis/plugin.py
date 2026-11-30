# -*- coding: utf-8 -*-
import os

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon

try:
    from qgis.PyQt.QtGui import QAction
except ImportError:  # PyQt5
    from qgis.PyQt.QtWidgets import QAction

from .provider import NAME, VgiProvider


class VgiPlugin(object):
    def __init__(self, iface):
        self.iface = iface
        self.provider = None
        self.actions = []
        self.toolbar_action = None

    def initProcessing(self):
        self.provider = VgiProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self):
        self.initProcessing()
        icon = QIcon(os.path.join(os.path.dirname(__file__), "icon.svg"))
        for text, alg in [("Export VGI to vector formats...", "vgi:export_vgi"),
                          ("Load VGI into the project...", "vgi:load_vgi")]:
            a = QAction(icon, text, self.iface.mainWindow())
            a.triggered.connect(lambda _=False, alg_id=alg: self._open(alg_id))
            self.iface.addPluginToVectorMenu(NAME, a)
            self.actions.append(a)
        self.toolbar_action = self.actions[0]
        self.iface.addToolBarIcon(self.toolbar_action)

    def _open(self, alg_id):
        import processing
        processing.execAlgorithmDialog(alg_id)

    def unload(self):
        for a in self.actions:
            self.iface.removePluginVectorMenu(NAME, a)
        if self.toolbar_action is not None:
            self.iface.removeToolBarIcon(self.toolbar_action)
            self.toolbar_action = None
        self.actions = []
        if self.provider:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None
