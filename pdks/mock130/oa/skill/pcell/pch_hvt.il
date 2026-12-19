pcDefinePCell(list(ddGetObj("mock130") "pch_hvt" "layout")
   ((w "1u") (l "0.13u") (nf "1"))
   let((v wv lv nfv wf odLen nct span y0 yLo yHi gx xc i j fig netG netS netD)
     wv=let((_s _v) if(stringp(w) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") w "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" w)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" w)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(w) && w == w && abs(w) < 1e300 error("Invalid numeric value: %L" w)) _v=float(w) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     lv=let((_s _v) if(stringp(l) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") l "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" l)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" l)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(l) && l == l && abs(l) < 1e300 error("Invalid numeric value: %L" l)) _v=float(l) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     nfv=fix(round(if(stringp(nf) then cdfParseFloatString(nf) else float(nf))))
     wv=round(let((_q) _q=float(wv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     lv=round(let((_q) _q=float(lv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     unless(nfv>=1 && lv>=0.13-1e-9
       error("MOS invalid l=%L nf=%L" l nf))
     wf=round(let((_q) _q=float(wv / nfv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     unless(wf>=0.28-1e-9
       error("MOS finger width %g < %g um" wf 0.28))
     v=pcCellView
     odLen=2*0.34 + nfv*lv + (nfv-1)*0.4
     dbCreateRect(v list(1 "drawing") list(0:0 list(odLen wf)))
     netG=dbMakeNet(v "G")
     dbCreateTerm(netG "G" "inputOutput")
     for(i 0 nfv-1
       gx=0.34 + i*(lv + 0.4)
       fig=dbCreateRect(v list(2 "drawing") list(list(gx -0.16) list(gx+lv wf+0.16)))
       dbCreatePin(netG fig))
     nct=max(1 floor((wf - 0.12 + 0.18 + 1e-9) / 0.34))
     span=0.16 + (nct - 1)*0.34
     y0=round(let((_q) _q=float((wf - span) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     when(y0 < 0.06 - 1e-9 y0=0.06)
     yLo=y0 - 0.05
     yHi=y0 + span + 0.05
     netS=dbMakeNet(v "S")
     dbCreateTerm(netS "S" "inputOutput")
     netD=dbMakeNet(v "D")
     dbCreateTerm(netD "D" "inputOutput")
     for(i 0 nfv
       xc=cond(
         (i==0 0.14)
         (i==nfv odLen - 0.14)
         (t 0.34 + i*lv + (i-1)*0.4 + 0.2))
       fig=dbCreateRect(v list(4 "drawing") list(list(xc-0.13 yLo) list(xc+0.13 yHi)))
       dbCreatePin(if(evenp(i) then netS else netD) fig)
       for(j 0 nct-1
         dbCreateRect(v list(3 "drawing") list(list(xc-0.08 y0+j*0.34) list(xc+0.08 y0+j*0.34+0.16)))))
     dbCreateRect(v list(7 "drawing") list(list(-0.14 -0.14) list(odLen+0.14 wf+0.14)))
     let((net fig)
       net=dbMakeNet(v "B")
       dbCreateTerm(net "B" "inputOutput")
       fig=dbCreateRect(v list(5 "drawing") list(list(-0.3 -0.3) list(odLen+0.3 wf+0.3)))
       dbCreatePin(net fig))
     dbCreateRect(v list(10 "drawing") list(list(-0.14 -0.14) list(odLen+0.14 wf+0.14)))
   ))
