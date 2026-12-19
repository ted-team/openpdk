pcDefinePCell(list(ddGetObj("mock28") "rpoly" "layout")
   ((w "1u") (l "4u"))
   let((v wv lv nct span y0 yLo yHi resPad j fig net xc)
     wv=let((_s _v) if(stringp(w) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") w "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" w)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" w)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(w) && w == w && abs(w) < 1e300 error("Invalid numeric value: %L" w)) _v=float(w) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     lv=let((_s _v) if(stringp(l) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") l "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" l)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" l)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(l) && l == l && abs(l) < 1e300 error("Invalid numeric value: %L" l)) _v=float(l) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     wv=round(let((_q) _q=float(wv) / 0.001 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.001
     lv=round(let((_q) _q=float(lv) / 0.001 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.001
     unless(wv>=0.07-1e-9 && lv>=0.09-1e-9
       error("rpoly invalid w=%L l=%L" w l))
     v=pcCellView
     dbCreateRect(v list(2 "drawing") list(list(-0.099 0.0) list(lv+0.099 wv)))
     resPad=ceiling(max(0.0 (0.09 - wv) / 2.0) / 0.001 - 1e-9) * 0.001
     dbCreateRect(v list(8 "drawing") list(list(0.0 -resPad) list(lv wv+resPad)))
     nct=max(1 floor((wv - 0.03 + 0.07 + 1e-9) / 0.11))
     span=0.04 + (nct - 1)*0.11
     y0=round(let((_q) _q=float((wv - span) / 2.0) / 0.001 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.001
     when(y0 < 0.015 - 1e-9 y0=0.015)
     yLo=min(0.0 y0 - 0.015)
     yHi=max(wv y0 + span + 0.015)
     foreach(term list(list("A" -0.064) list("B" lv+0.064))
       xc=cadr(term)
       net=dbMakeNet(v car(term))
       dbCreateTerm(net car(term) "inputOutput")
       fig=dbCreateRect(v list(4 "drawing") list(list(xc-0.035 yLo) list(xc+0.035 yHi)))
       dbCreatePin(net fig)
       for(j 0 nct-1
         dbCreateRect(v list(3 "drawing") list(list(xc-0.02 y0+j*0.11) list(xc+0.02 y0+j*0.11+0.04)))))
   ))
