let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock130" "rpoly"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "rpoly" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "w" ?type "string" ?defValue "1u" ?prompt "Width" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "4u" ?prompt "Length" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")

 cdf~>simInfo='(nil
   spectre (nil termOrder (A B) namePrefix "" componentName "rpoly" otherParameters (model) instParameters (w l) propMapping nil)
   auCdl (nil termOrder (A B) namePrefix "R" componentName res modelName "rpoly" netlistProcedure ansCdlCompPrim instParameters (L W) propMapping (nil L l W w))
   auLvs (nil termOrder (A B) namePrefix "R" componentName res modelName "rpoly" netlistProcedure ansLvsCompPrim instParameters (w l) propMapping nil))
 cdf~>paramLabelSet="w l"
 cdfSaveCDF(cdf)
)
