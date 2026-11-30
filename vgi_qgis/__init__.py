# -*- coding: utf-8 -*-
def classFactory(iface):
    from .plugin import VgiPlugin
    return VgiPlugin(iface)
