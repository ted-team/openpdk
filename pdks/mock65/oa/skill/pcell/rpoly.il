pcDefinePCell(list(ddGetObj("mock65") "rpoly" "layout")
   ((w "1u") (l "4u"))
   let((v wv lv nct span y0 yLo yHi resPad j fig net xc)
     wv=let((_s _v) if(stringp(w) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") w "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" w)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" w)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(w) && w == w && abs(w) < 1e300 error("Invalid numeric value: %L" w)) _v=float(w) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     lv=let((_s _v) if(stringp(l) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") l "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" l)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" l)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(l) && l == l && abs(l) < 1e300 error("Invalid numeric value: %L" l)) _v=float(l) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     wv=round(let((_q) _q=float(wv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     lv=round(let((_q) _q=float(lv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     unless(wv>=0.15-1e-9 && lv>=0.16-1e-9
       error("rpoly invalid w=%L l=%L" w l))
     v=pcCellView
     dbCreateRect(v list(2 "drawing") list(list(-0.21 0.0) list(lv+0.21 wv)))
     resPad=ceiling(max(0.0 (0.16 - wv) / 2.0) / 0.005 - 1e-9) * 0.005
     dbCreateRect(v list(8 "drawing") list(list(0.0 -resPad) list(lv wv+resPad)))
     nct=max(1 floor((wv - 0.06 + 0.12 + 1e-9) / 0.21))
     span=0.09 + (nct - 1)*0.21
     y0=round(let((_q) _q=float((wv - span) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     when(y0 < 0.03 - 1e-9 y0=0.03)
     yLo=min(0.0 y0 - 0.03)
     yHi=max(wv y0 + span + 0.03)
     foreach(term list(list("A" -0.135) list("B" lv+0.135))
       xc=cadr(term)
       net=dbMakeNet(v car(term))
       dbCreateTerm(net car(term) "inputOutput")
       fig=dbCreateRect(v list(4 "drawing") list(list(xc-0.075 yLo) list(xc+0.075 yHi)))
       dbCreatePin(net fig)
       for(j 0 nct-1
         dbCreateRect(v list(3 "drawing") list(list(xc-0.045 y0+j*0.21) list(xc+0.045 y0+j*0.21+0.09)))))
   ))
