let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock130" "pch"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "pch" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "w" ?type "string" ?defValue "1u" ?prompt "Width" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "0.2u" ?prompt "Length" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")

 cdf~>simInfo='(nil
   spectre (nil termOrder (D G S B) namePrefix "" componentName "pch" otherParameters (model) instParameters (w l) propMapping nil)
   auCdl (nil termOrder (D G S B) namePrefix "M" componentName pmos modelName "pch" netlistProcedure ansCdlCompPrim instParameters (L W) propMapping (nil L l W w))
   auLvs (nil termOrder (D G S B) namePrefix "M" componentName pmos modelName "pch" netlistProcedure ansLvsCompPrim instParameters (w l) propMapping nil))
 cdf~>paramLabelSet="w l"
 cdfSaveCDF(cdf)
)
