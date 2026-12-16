controls(
 viewTypeUnits( (maskLayout "micron" 1000) )
 mfgGridResolution( (0.005) )
)
layerDefinitions(
 techLayers(
  ( OD 1 OD )
  ( PO 2 PO )
  ( CT 3 CT )
  ( M1 4 M1 )
  ( NW 5 NW )
  ( RES 6 RES )
  ( LVT 7 LVT )
  ( HVT 8 HVT )
  ( M2 9 M2 )
  ( MOM 10 MOM )
  ( V1 11 V1 )
)
 techLayerPurposePriorities(
  ( OD drawing )
  ( PO drawing )
  ( CT drawing )
  ( M1 drawing )
  ( NW drawing )
  ( RES drawing )
  ( LVT drawing )
  ( HVT drawing )
  ( M2 drawing )
  ( MOM drawing )
  ( V1 drawing )
  ( M1 pin )
)
techDisplays(
  (OD drawing opdk_OD t t t t t)
  (PO drawing opdk_PO t t t t t)
  (CT drawing opdk_CT t t t t t)
  (M1 drawing opdk_M1 t t t t t)
  (NW drawing opdk_NW t t t t t)
  (RES drawing opdk_RES t t t t t)
  (LVT drawing opdk_LVT t t t t t)
  (HVT drawing opdk_HVT t t t t t)
  (M2 drawing opdk_M2 t t t t t)
  (MOM drawing opdk_MOM t t t t t)
  (V1 drawing opdk_V1 t t t t t)
  (M1 pin opdk_M1 t t t t t)
)
)
layerRules(
functions(
  (M1 "metal" 1)
  (M2 "metal" 3)
  (V1 "cut" 2)
)
routingDirections(
  ("M1" "horizontal")
  ("M2" "vertical")
)
)
viaDefs(
standardViaDefs(
  (VIA12 M1 M2 ("V1" 0.2 0.2) (1 1 (0.2 0.2)) (0.1 0.1) (0.1 0.1) (0 0) (0 0) (0 0))
)
)
constraintGroups(
 ("foundry" nil
spacings(
  (minWidth "M1" 0.3) (minSpacing "M1" 0.15)
  (minWidth "M2" 0.3) (minSpacing "M2" 0.2)
)
)
 ("virtuosoDefaultSetup" nil
  interconnect( (validLayers (M1 M2)) (validVias (VIA12)) )
 )
)
