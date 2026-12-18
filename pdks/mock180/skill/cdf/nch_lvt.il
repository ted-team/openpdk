let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock180" "nch_lvt"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "nch_lvt" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "w" ?type "string" ?defValue "1u" ?prompt "Width" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "0.2u" ?prompt "Length" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")

 cdf~>simInfo='(nil
   spectre (nil termOrder (D G S B) namePrefix "" componentName "nch_lvt" otherParameters (model) instParameters (w l) propMapping nil)
   auCdl (nil termOrder (D G S B) namePrefix "M" componentName nmos modelName "nch_lvt" netlistProcedure ansCdlCompPrim instParameters (L W) propMapping (nil L l W w))
   auLvs (nil termOrder (D G S B) namePrefix "M" componentName nmos modelName "nch_lvt" netlistProcedure ansLvsCompPrim instParameters (w l) propMapping nil))
 cdf~>paramLabelSet="w l"
 cdfSaveCDF(cdf)
)
