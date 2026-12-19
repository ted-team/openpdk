let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock130" "mom"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "mom" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "4" ?prompt "Finger length (um)" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMomCB('l)")
 cdfCreateParam(cdf ?name "m" ?type "string" ?defValue "4" ?prompt "Finger count" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMomCB('m)")
 cdfCreateParam(cdf ?name "botLayer" ?type "string" ?defValue "2" ?prompt "Bottom Metal (1-4)" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMomCB('botLayer)")
 cdfCreateParam(cdf ?name "topLayer" ?type "string" ?defValue "2" ?prompt "Top Metal (1-4)" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMomCB('topLayer)")
 cdfCreateParam(cdf ?name "nlayer" ?type "string" ?defValue "1" ?prompt "Layer Count" ?editable "nil" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")

 cdf~>simInfo='(nil
   spectre (nil termOrder (A B) namePrefix "" componentName "mom" otherParameters (model) instParameters (l_um nfinger nlayer) propMapping (nil l_um l nfinger m))
   auCdl (nil termOrder (A B) namePrefix "X" componentName "mom" modelName "mom" netlistProcedure ansCdlSubcktCall instParameters (L_UM NFINGER NLAYER) propMapping (nil L_UM l NFINGER m NLAYER nlayer))
   auLvs (nil termOrder (A B) namePrefix "X" componentName "mom" modelName "mom" netlistProcedure ansCdlSubcktCall instParameters (L_UM NFINGER NLAYER) propMapping (nil L_UM l NFINGER m NLAYER nlayer)))
 cdf~>paramLabelSet="l m nlayer"
 cdfSaveCDF(cdf)
)
