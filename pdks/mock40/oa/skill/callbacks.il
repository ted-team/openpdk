/* OpenPDK CDF callbacks for Layout XL and schematic parameter synchronization. */
procedure(opdkParseUm(val)
 let((_s _v) if(stringp(val) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") val "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" val)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" val)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(val) && val == val && abs(val) < 1e300 error("Invalid numeric value: %L" val)) _v=float(val) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
)

procedure(opdkSnapGrid(um)
 round(let((_q) _q=float(um) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
)

procedure(opdkFmtUm(um)
 sprintf(nil "%.9gu" opdkSnapGrid(um))
)

procedure(opdkMosCB(changed)
 let((w wf l nf mv)
  when(boundp('cdfgData) && cdfgData
   nf=max(1 fix(round(if(stringp(cdfgData->nf->value) then cdfParseFloatString(cdfgData->nf->value) else float(cdfgData->nf->value)))))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   l=max(0.04 opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   if(changed == 'wf then
    wf=max(0.1 opdkSnapGrid(opdkParseUm(cdfgData->wf->value)))
    w=opdkSnapGrid(wf * nf)
   else
    w=max(0.1 * nf opdkSnapGrid(opdkParseUm(cdfgData->w->value)))
    wf=max(0.1 opdkSnapGrid(w / nf))
    w=opdkSnapGrid(wf * nf)
   )
   cdfgData->w->value=opdkFmtUm(w)
   cdfgData->wf->value=opdkFmtUm(wf)
   cdfgData->l->value=opdkFmtUm(l)
   cdfgData->nf->value=sprintf(nil "%d" nf)
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))

procedure(opdkResCB(changed)
 let((w l mv)
  when(boundp('cdfgData) && cdfgData
   w=max(0.1 opdkSnapGrid(opdkParseUm(cdfgData->w->value)))
   l=max(0.12 opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   cdfgData->w->value=opdkFmtUm(w)
   cdfgData->l->value=opdkFmtUm(l)
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))

procedure(opdkMomCB(changed)
 let((lv mv bv tv)
  when(boundp('cdfgData) && cdfgData
   lv=max(0.145 opdkSnapGrid(opdkParseUm(cdfgData->l->value)))
   mv=max(2 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   bv=min(4 max(1 fix(round(if(stringp(cdfgData->botLayer->value) then cdfParseFloatString(cdfgData->botLayer->value) else float(cdfgData->botLayer->value))))))
   tv=min(4 max(bv fix(round(if(stringp(cdfgData->topLayer->value) then cdfParseFloatString(cdfgData->topLayer->value) else float(cdfgData->topLayer->value))))))
   cdfgData->l->value=sprintf(nil "%.9g" lv)
   cdfgData->m->value=sprintf(nil "%d" mv)
   cdfgData->botLayer->value=sprintf(nil "%d" bv)
   cdfgData->topLayer->value=sprintf(nil "%d" tv)
   cdfgData->nlayer->value=sprintf(nil "%d" tv - bv + 1)
  )
  t
 ))

procedure(opdkBjtCB(changed)
 let((wev lev mv)
  when(boundp('cdfgData) && cdfgData
   wev=max(0.5 opdkSnapGrid(opdkParseUm(cdfgData->we->value)))
   lev=max(0.5 opdkSnapGrid(opdkParseUm(cdfgData->le->value)))
   mv=max(1 fix(round(if(stringp(cdfgData->m->value) then cdfParseFloatString(cdfgData->m->value) else float(cdfgData->m->value)))))
   cdfgData->we->value=opdkFmtUm(wev)
   cdfgData->le->value=opdkFmtUm(lev)
   cdfgData->ea->value=sprintf(nil "%.9g" wev * lev)
   cdfgData->ep->value=sprintf(nil "%.9g" 2.0 * (wev + lev))
   cdfgData->m->value=sprintf(nil "%d" mv)
  )
  t
 ))
