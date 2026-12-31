let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock40" "npn"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "npn" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "we" ?type "string" ?defValue "2u" ?prompt "Emitter Width" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkBjtCB('we)")
 cdfCreateParam(cdf ?name "le" ?type "string" ?defValue "2u" ?prompt "Emitter Length" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkBjtCB('le)")
 cdfCreateParam(cdf ?name "ea" ?type "string" ?defValue "4" ?prompt "Emitter Area (um^2)" ?editable "nil" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "ep" ?type "string" ?defValue "8" ?prompt "Emitter Perimeter (um)" ?editable "nil" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "m" ?type "string" ?defValue "1" ?prompt "Multiplier" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkBjtCB('m)")

 cdf~>simInfo='(nil
   spectre (nil termOrder (C B E) namePrefix "" componentName "npn" otherParameters (model) instParameters (we le m) propMapping nil)
   auCdl (nil termOrder (C B E) namePrefix "Q" componentName bjt modelName "npn" netlistProcedure ansCdlCompPrim instParameters (EA M) propMapping (nil EA ea M m))
   auLvs (nil termOrder (C B E) namePrefix "Q" componentName bjt modelName "npn" netlistProcedure ansCdlCompPrim instParameters (EA M) propMapping (nil EA ea M m)))
 cdf~>paramLabelSet="we le m"
 cdfSaveCDF(cdf)
)
