"""Empyrean PCM PCell package registry."""
from pcPythonSOS import pcDesign
from mom import mom
from nch import nch
from nch_hvt import nch_hvt
from nch_lvt import nch_lvt
from npn import npn
from pch import pch
from pch_hvt import pch_hvt
from pch_lvt import pch_lvt
from pnp import pnp
from rpoly import rpoly

def createPCMPcells(libName):
    pcDesign.createPythonPcell(libName, 'mom', mom)
    pcDesign.createPythonPcell(libName, 'nch', nch)
    pcDesign.createPythonPcell(libName, 'nch_hvt', nch_hvt)
    pcDesign.createPythonPcell(libName, 'nch_lvt', nch_lvt)
    pcDesign.createPythonPcell(libName, 'npn', npn)
    pcDesign.createPythonPcell(libName, 'pch', pch)
    pcDesign.createPythonPcell(libName, 'pch_hvt', pch_hvt)
    pcDesign.createPythonPcell(libName, 'pch_lvt', pch_lvt)
    pcDesign.createPythonPcell(libName, 'pnp', pnp)
    pcDesign.createPythonPcell(libName, 'rpoly', rpoly)
