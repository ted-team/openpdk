let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock180" "rpoly"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "rpoly" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "w" ?type "string" ?defValue "1u" ?prompt "Width" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkResCB('w)")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "4u" ?prompt "Length" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkResCB('l)")
 cdfCreateParam(cdf ?name "m" ?type "string" ?defValue "1" ?prompt "Multiplier" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkResCB('m)")

 cdf~>simInfo='(nil
   spectre (nil termOrder (A B) namePrefix "" componentName "rpoly" otherParameters (model) instParameters (w l m) propMapping nil)
   auCdl (nil termOrder (A B) namePrefix "R" componentName res modelName "rpoly" netlistProcedure ansCdlCompPrim instParameters (L W M) propMapping (nil L l W w M m))
   auLvs (nil termOrder (A B) namePrefix "R" componentName res modelName "rpoly" netlistProcedure ansCdlCompPrim instParameters (L W M) propMapping (nil L l W w M m)))
 cdf~>paramLabelSet="w l m"
 cdfSaveCDF(cdf)
)
