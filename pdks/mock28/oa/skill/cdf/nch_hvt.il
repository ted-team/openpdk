let((cdf)

 cdf=cdfCreateBaseCellCDF(ddGetObj("mock28" "nch_hvt"))
 cdfCreateParam(cdf ?name "model" ?type "string" ?defValue "nch_hvt" ?prompt "Model" ?editable "nil" ?storeDefault "yes")
 cdfCreateParam(cdf ?name "w" ?type "string" ?defValue "1u" ?prompt "Total Width" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMosCB('w)")
 cdfCreateParam(cdf ?name "wf" ?type "string" ?defValue "1u" ?prompt "Finger Width" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMosCB('wf)")
 cdfCreateParam(cdf ?name "l" ?type "string" ?defValue "0.028u" ?prompt "Length" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMosCB('l)")
 cdfCreateParam(cdf ?name "nf" ?type "string" ?defValue "1" ?prompt "Fingers" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMosCB('nf)")
 cdfCreateParam(cdf ?name "m" ?type "string" ?defValue "1" ?prompt "Multiplier" ?editable "t" ?parseAsNumber "yes" ?parseAsCEL "yes" ?storeDefault "yes" ?callback "opdkMosCB('m)")

 cdf~>simInfo='(nil
   spectre (nil termOrder (D G S B) namePrefix "" componentName "nch_hvt" otherParameters (model) instParameters (w l nf m) propMapping nil)
   auCdl (nil termOrder (D G S B) namePrefix "M" componentName nmos modelName "nch_hvt" netlistProcedure ansCdlCompPrim instParameters (L W M) propMapping (nil L l W w M m))
   auLvs (nil termOrder (D G S B) namePrefix "M" componentName nmos modelName "nch_hvt" netlistProcedure ansCdlCompPrim instParameters (L W M) propMapping (nil L l W w M m)))
 cdf~>paramLabelSet="w l nf"
 cdfSaveCDF(cdf)
)
