let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock180" "mom"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "mom" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "4" ?prompt "Finger length (um)" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "m" ?type "string" ?defValue "4" ?prompt "Finger count" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")

 cdf~>simInfo='(nil
   spectre (nil termOrder (A B) namePrefix "" componentName "mom" otherParameters (model) instParameters (l_um nfinger) propMapping (nil l_um l nfinger m))
   auCdl (nil termOrder (A B) namePrefix "X" componentName "mom" modelName "mom" netlistProcedure ansCdlSubcktCall instParameters (L_UM NFINGER) propMapping (nil L_UM l NFINGER m))
   auLvs (nil termOrder (A B) namePrefix "X" componentName subcircuit modelName "mom" netlistProcedure ansLvsCompPrim instParameters (l_um nfinger) propMapping (nil l_um l nfinger m)))
 cdf~>paramLabelSet="l m"
 cdfSaveCDF(cdf)
)
