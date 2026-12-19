pcDefinePCell(list(ddGetObj("mock40") "mom" "layout")
   ((l "4") (m "4") (botLayer "2") (topLayer "2"))
   let((v metals lv mv bv tv span x y ml mnum nv vspan vx0 vx net fig)
     lv=let((_s _v) if(stringp(l) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") l "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" l)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" l)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(l) && l == l && abs(l) < 1e300 error("Invalid numeric value: %L" l)) _v=float(l) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     lv=round(let((_q) _q=float(lv) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     mv=fix(round(if(stringp(m) then cdfParseFloatString(m) else float(m))))
     bv=fix(round(if(stringp(botLayer) then cdfParseFloatString(botLayer) else float(botLayer))))
     tv=fix(round(if(stringp(topLayer) then cdfParseFloatString(topLayer) else float(topLayer))))
     metals=list(4 11 14 16)
     unless(mv>=2 && lv>0.14+1e-9 && bv>=1 && bv<=tv && tv<=length(metals)
       error("MOM invalid dimensions l=%L m=%L bot=%L top=%L" l m botLayer topLayer))
     v=pcCellView
     span=0.28*mv-0.14
     for(ml bv tv
       mnum=nth(ml-1 metals)
       if(ml==bv then
         
     let((net fig)
       net=dbMakeNet(v "A")
       dbCreateTerm(net "A" "inputOutput")
       fig=dbCreateRect(v list(mnum "drawing") list(0:0 list(span 0.14)))
       dbCreatePin(net fig))

         
     let((net fig)
       net=dbMakeNet(v "B")
       dbCreateTerm(net "B" "inputOutput")
       fig=dbCreateRect(v list(mnum "drawing") list(list(0 lv+0.28) list(span lv+0.42)))
       dbCreatePin(net fig))

       else
         dbCreateRect(v list(mnum "drawing") list(0:0 list(span 0.14)))
         dbCreateRect(v list(mnum "drawing") list(list(0 lv+0.28) list(span lv+0.42)))
       )
       for(i 0 mv-1
         x=0.28*i
         y=if(evenp(i) then 0.14 else 0.28)
         dbCreateRect(v list(mnum "drawing") list(list(x y) list(x+0.14 y+lv))))
       when(ml < tv
         when(ml==1
           nv=max(1 floor((span - 0.04 + 0.09 + 1e-9) / 0.16))
           vspan=0.07 + (nv - 1) * 0.16
           vx0=round(let((_q) _q=float((span - vspan) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
           when(vx0 < 0.02 - 1e-9 vx0=0.02)
           foreach(ybase list(0.0 lv+0.28)
             for(j 0 nv-1
               vx=vx0 + j * 0.16
               dbCreateRect(v list(13 "drawing") list(list(vx ybase+0.035) list(vx+0.07 ybase+0.105))))))
         when(ml==2
           nv=max(1 floor((span - 0.04 + 0.09 + 1e-9) / 0.16))
           vspan=0.07 + (nv - 1) * 0.16
           vx0=round(let((_q) _q=float((span - vspan) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
           when(vx0 < 0.02 - 1e-9 vx0=0.02)
           foreach(ybase list(0.0 lv+0.28)
             for(j 0 nv-1
               vx=vx0 + j * 0.16
               dbCreateRect(v list(15 "drawing") list(list(vx ybase+0.035) list(vx+0.07 ybase+0.105))))))
         when(ml==3
           nv=max(1 floor((span - 0.06 + 0.1 + 1e-9) / 0.18))
           vspan=0.08 + (nv - 1) * 0.18
           vx0=round(let((_q) _q=float((span - vspan) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
           when(vx0 < 0.03 - 1e-9 vx0=0.03)
           foreach(ybase list(0.0 lv+0.28)
             for(j 0 nv-1
               vx=vx0 + j * 0.18
               dbCreateRect(v list(17 "drawing") list(list(vx ybase+0.03) list(vx+0.08 ybase+0.11))))))
       ))
     dbCreateRect(v list(12 "drawing") list(0:0 list(span lv+0.42)))
   ))
