/* Synopsys ICC2 Technology File auto-generated for OpenPDK mock130 */

Technology {
  name                  = "mock130_bwp12t"
  date                  = "2026-12-19"
  dielectric            = 3.45e-05
  unitTimeName          = "ns"
  timePrecision         = 1000
  unitLengthName        = "micron"
  lengthPrecision       = 1000
  gridResolution        = 5
  unitResistanceName    = "ohm"
  resistancePrecision   = 1000000
  unitCapacitanceName   = "pf"
  capacitancePrecision  = 1000000
  unitVoltageName       = "v"
  voltagePrecision      = 1000000
  unitCurrentName       = "ma"
  currentPrecision      = 1000000
  unitPowerName         = "nw"
  powerPrecision        = 1000000
  unitInductanceName    = "nh"
  inductancePrecision   = 1000000
  minBaselineTemperature = 25
  nomBaselineTemperature = 25
  maxBaselineTemperature = 25
}

Tile "mock130_bwp12t_site" {
  width                 = 0.5700
  height                = 6.0000
}

Layer "OD" {
  layerNumber           = 1
  maskName              = "diff"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "green"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "PO" {
  layerNumber           = 2
  maskName              = "poly"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "red"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "CT" {
  layerNumber           = 3
  maskName              = "polyCont"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "white"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "NW" {
  layerNumber           = 5
  maskName              = "nwell"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "tan"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "NP" {
  layerNumber           = 6
  maskName              = "nimp"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "blue"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "PP" {
  layerNumber           = 7
  maskName              = "pimp"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "pink"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0
  minWidth              = 0
  minSpacing            = 0
}

Layer "M1" {
  layerNumber           = 10
  maskName              = "metal1"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "cyan"
  lineStyle             = "solid"
  pattern               = "dot"
  pitch                 = 0.5000
  defaultWidth          = 0.1800
  minWidth              = 0.1800
  minSpacing            = 0.1800
  minArea               = 0.06480
  maxWidth              = 80.0
  unitMinThickness      = 0.4800
  unitNomThickness      = 0.4800
  unitMaxThickness      = 0.4800
  unitMinResistance     = 1.800000
  unitNomResistance     = 2.000000
  unitMaxResistance     = 2.200000
  unitMinCapacitance    = 0.0004500
  unitNomCapacitance    = 0.0005000
  unitMaxCapacitance    = 0.0005500
}

Layer "M2" {
  layerNumber           = 12
  maskName              = "metal2"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "yellow"
  lineStyle             = "solid"
  pattern               = "dot"
  pitch                 = 0.5700
  defaultWidth          = 0.2000
  minWidth              = 0.2000
  minSpacing            = 0.2000
  minArea               = 0.08000
  maxWidth              = 80.0
  unitMinThickness      = 0.5600
  unitNomThickness      = 0.5600
  unitMaxThickness      = 0.5600
  unitMinResistance     = 0.900000
  unitNomResistance     = 1.000000
  unitMaxResistance     = 1.100000
  unitMinCapacitance    = 0.0002700
  unitNomCapacitance    = 0.0003000
  unitMaxCapacitance    = 0.0003300
}

Layer "M3" {
  layerNumber           = 14
  maskName              = "metal3"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "green"
  lineStyle             = "solid"
  pattern               = "dot"
  pitch                 = 0.5000
  defaultWidth          = 0.2000
  minWidth              = 0.2000
  minSpacing            = 0.2000
  minArea               = 0.08000
  maxWidth              = 80.0
  unitMinThickness      = 0.6400
  unitNomThickness      = 0.6400
  unitMaxThickness      = 0.6400
  unitMinResistance     = 0.720000
  unitNomResistance     = 0.800000
  unitMaxResistance     = 0.880000
  unitMinCapacitance    = 0.0002250
  unitNomCapacitance    = 0.0002500
  unitMaxCapacitance    = 0.0002750
}

Layer "M4" {
  layerNumber           = 16
  maskName              = "metal4"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "magenta"
  lineStyle             = "solid"
  pattern               = "dot"
  pitch                 = 1.1400
  defaultWidth          = 0.3600
  minWidth              = 0.3600
  minSpacing            = 0.3600
  minArea               = 0.25920
  maxWidth              = 80.0
  unitMinThickness      = 1.2000
  unitNomThickness      = 1.2000
  unitMaxThickness      = 1.2000
  unitMinResistance     = 0.360000
  unitNomResistance     = 0.400000
  unitMaxResistance     = 0.440000
  unitMinCapacitance    = 0.0001800
  unitNomCapacitance    = 0.0002000
  unitMaxCapacitance    = 0.0002200
}

Layer "V1" {
  layerNumber           = 11
  maskName              = "via1"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "purple"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0.2000
  minWidth              = 0.2000
  minSpacing            = 0.2200
  unitMinResistance     = 0.9000
  unitNomResistance     = 1.0000
  unitMaxResistance     = 1.1000
}

Layer "V2" {
  layerNumber           = 13
  maskName              = "via2"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "orange"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0.2000
  minWidth              = 0.2000
  minSpacing            = 0.2200
  unitMinResistance     = 0.9000
  unitNomResistance     = 1.0000
  unitMaxResistance     = 1.1000
}

Layer "V3" {
  layerNumber           = 15
  maskName              = "via3"
  isDefaultLayer        = 1
  visible               = 1
  selectable            = 1
  blink                 = 0
  color                 = "red"
  lineStyle             = "solid"
  pattern               = "solid"
  pitch                 = 0
  defaultWidth          = 0.2200
  minWidth              = 0.2200
  minSpacing            = 0.2400
  unitMinResistance     = 0.4500
  unitNomResistance     = 0.5000
  unitMaxResistance     = 0.5500
}

ContactCode "VIA_M1_M2" {
  contactCodeNumber     = 1
  cutLayer              = "V1"
  lowerLayer            = "M1"
  upperLayer            = "M2"
  isDefaultContact      = 1
  cutWidth              = 0.2000
  cutHeight             = 0.2000
  lowerLayerEncWidth    = 0.0500
  lowerLayerEncHeight   = 0.0500
  upperLayerEncWidth    = 0.0500
  upperLayerEncHeight   = 0.0500
  minCutSpacing         = 0.2200
  unitMinResistance     = 0.9000
  unitNomResistance     = 1.0000
  unitMaxResistance     = 1.1000
}

ContactCode "VIA_M2_M3" {
  contactCodeNumber     = 2
  cutLayer              = "V2"
  lowerLayer            = "M2"
  upperLayer            = "M3"
  isDefaultContact      = 1
  cutWidth              = 0.2000
  cutHeight             = 0.2000
  lowerLayerEncWidth    = 0.0500
  lowerLayerEncHeight   = 0.0500
  upperLayerEncWidth    = 0.0500
  upperLayerEncHeight   = 0.0500
  minCutSpacing         = 0.2200
  unitMinResistance     = 0.9000
  unitNomResistance     = 1.0000
  unitMaxResistance     = 1.1000
}

ContactCode "VIA_M3_M4" {
  contactCodeNumber     = 3
  cutLayer              = "V3"
  lowerLayer            = "M3"
  upperLayer            = "M4"
  isDefaultContact      = 1
  cutWidth              = 0.2200
  cutHeight             = 0.2200
  lowerLayerEncWidth    = 0.0500
  lowerLayerEncHeight   = 0.0500
  upperLayerEncWidth    = 0.0700
  upperLayerEncHeight   = 0.0700
  minCutSpacing         = 0.2400
  unitMinResistance     = 0.4500
  unitNomResistance     = 0.5000
  unitMaxResistance     = 0.5500
}

DesignRule {
  layer1                = "M1"
  layer2                = "V1"
  minEnclosure          = 0.0500
}

DesignRule {
  layer1                = "M2"
  layer2                = "V1"
  minEnclosure          = 0.0500
}

DesignRule {
  layer1                = "M2"
  layer2                = "V2"
  minEnclosure          = 0.0500
}

DesignRule {
  layer1                = "M3"
  layer2                = "V2"
  minEnclosure          = 0.0500
}

DesignRule {
  layer1                = "M3"
  layer2                = "V3"
  minEnclosure          = 0.0500
}

DesignRule {
  layer1                = "M4"
  layer2                = "V3"
  minEnclosure          = 0.0700
}

