pcDefinePCell(list(ddGetObj("mock40") "npn" "layout")
   ((we "2u") (le "2u"))
   let((v wev lev nx ny xspan yspan x0 y0 i j fig netE netB netC
        bjtPol minE ringW bOut cOut mkOut
        rx0 ry0 rx1 ry1 ncx xcs cx0 ybot ytop ylo yhi vspan ncy ycs cy0 xl xr)
     bjtPol="npn"
     minE=0.5
     ringW=0.1
     bOut=0.21
     cOut=0.54
     mkOut=0.66
     wev=let((_s _v) if(stringp(we) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") we "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" we)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" we)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(we) && we == we && abs(we) < 1e300 error("Invalid numeric value: %L" we)) _v=float(we) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     lev=let((_s _v) if(stringp(le) then _s=pcreReplace(pcreCompile("^\\s+|\\s+$") le "" 0) unless(pcreMatchp("^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?[afpnum]?$" _s) error("Invalid numeric value: %L" le)) _v=cdfParseFloatString(_s) unless(numberp(_v) && _v == _v && abs(_v) < 1e300 error("Invalid numeric value: %L" le)) cond((pcreMatchp("[afpnum]$" _s) _v*1e6) (pcreMatchp("[eE]" _s) && abs(_v) < 1e-2 && _v != 0.0 _v*1e6) (t float(_v))) else unless(numberp(le) && le == le && abs(le) < 1e300 error("Invalid numeric value: %L" le)) _v=float(le) if(abs(_v) < 1e-2 && _v != 0.0 then _v*1e6 else _v)))
     wev=round(let((_q) _q=float(wev) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     lev=round(let((_q) _q=float(lev) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     unless(wev>=minE-1e-9 && lev>=minE-1e-9
       error("BJT invalid we=%L le=%L (min=%g um)" we le minE))
     v=pcCellView
     dbCreateRect(v list(1 "drawing") list(0:0 list(wev lev)))
     nx=max(1 floor((wev - 0.04 + 0.09 + 1e-9) / 0.15))
     ny=max(1 floor((lev - 0.04 + 0.09 + 1e-9) / 0.15))
     xspan=0.06 + (nx - 1)*0.15
     yspan=0.06 + (ny - 1)*0.15
     x0=round(let((_q) _q=float((wev - xspan) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     when(x0 < 0.02 - 1e-9 x0=0.02)
     y0=round(let((_q) _q=float((lev - yspan) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
     when(y0 < 0.02 - 1e-9 y0=0.02)
     for(i 0 nx-1
       for(j 0 ny-1
         dbCreateRect(v list(3 "drawing") list(list(x0+i*0.15 y0+j*0.15) list(x0+i*0.15+0.06 y0+j*0.15+0.06)))))
     netE=dbMakeNet(v "E")
     dbCreateTerm(netE "E" "inputOutput")
     fig=dbCreateRect(v list(4 "drawing") list(list(x0-0.02 y0-0.02) list(x0+xspan+0.02 y0+yspan+0.02)))
     dbCreatePin(netE fig)
     dbCreateRect(v list(6 "drawing") list(list(-0.05 -0.05) list(wev+0.05 lev+0.05)))
     netB=dbMakeNet(v "B")
     dbCreateTerm(netB "B" "inputOutput")
     netC=dbMakeNet(v "C")
     dbCreateTerm(netC "C" "inputOutput")
     foreach(ring list(list(netB bOut 7 0.05 0.2) list(netC cOut 6 0.05 0.2))
       rx0=-cadr(ring)
       ry0=-cadr(ring)
       rx1=wev+cadr(ring)
       ry1=lev+cadr(ring)
       foreach(r list(
         list(list(rx0 ry0) list(rx1 ry0+ringW))
         list(list(rx0 ry1-ringW) list(rx1 ry1))
         list(list(rx0 ry0+ringW) list(rx0+ringW ry1-ringW))
         list(list(rx1-ringW ry0+ringW) list(rx1 ry1-ringW)))
         dbCreateRect(v list(1 "drawing") r)
         fig=dbCreateRect(v list(4 "drawing") r)
         dbCreatePin(car(ring) fig))
       ncx=max(1 floor(((rx1 - rx0) - 0.04 + 0.09 + 1e-9) / 0.15))
       xcs=0.06 + (ncx - 1)*0.15
       cx0=round(let((_q) _q=float(((rx1 - rx0) - xcs) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
       when(cx0 < 0.02 - 1e-9 cx0=0.02)
       ybot=ry0+0.05
       ytop=ry1-0.05
       for(i 0 ncx-1
         dbCreateRect(v list(3 "drawing") list(list(rx0+cx0+i*0.15 ybot-0.03) list(rx0+cx0+i*0.15+0.06 ybot+0.03)))
         dbCreateRect(v list(3 "drawing") list(list(rx0+cx0+i*0.15 ytop-0.03) list(rx0+cx0+i*0.15+0.06 ytop+0.03))))
       ylo=ybot+0.03+0.09
       yhi=ytop-0.03-0.09
       vspan=yhi-ylo
       when(vspan >= 0.06 - 1e-9
         ncy=max(1 floor((vspan + 0.09 + 1e-9) / 0.15))
         ycs=0.06 + (ncy - 1)*0.15
         cy0=round(let((_q) _q=float((vspan - ycs) / 2.0) / 0.005 if(_q >= 0.0 then _q + 1e-9 else _q - 1e-9))) * 0.005
         when(cy0 < -1e-9 cy0=0.0)
         xl=rx0+0.05
         xr=rx1-0.05
         for(j 0 ncy-1
           dbCreateRect(v list(3 "drawing") list(list(xl-0.03 ylo+cy0+j*0.15) list(xl+0.03 ylo+cy0+j*0.15+0.06)))
           dbCreateRect(v list(3 "drawing") list(list(xr-0.03 ylo+cy0+j*0.15) list(xr+0.03 ylo+cy0+j*0.15+0.06)))))
       let((impL impE impW ix0 iy0 ix1 iy1)
         impL=caddr(ring)
         impE=cadddr(ring)
         impW=nth(4 ring)
         ix0=rx0-impE
         iy0=ry0-impE
         ix1=rx1+impE
         iy1=ry1+impE
         foreach(r list(
           list(list(ix0 iy0) list(ix1 iy0+impW))
           list(list(ix0 iy1-impW) list(ix1 iy1))
           list(list(ix0 iy0+impW) list(ix0+impW iy1-impW))
           list(list(ix1-impW iy0+impW) list(ix1 iy1-impW)))
           dbCreateRect(v list(impL "drawing") r))))
     foreach(r list(
       list(list(-0.66 -0.66) list(wev+0.66 -0.66+0.34))
       list(list(-0.66 lev+0.66-0.34) list(wev+0.66 lev+0.66))
       list(list(-0.66 -0.66+0.34) list(-0.66+0.34 lev+0.66-0.34))
       list(list(wev+0.66-0.34 -0.66+0.34) list(wev+0.66 lev+0.66-0.34)))
       dbCreateRect(v list(5 "drawing") r))
     dbCreateRect(v list(18 "drawing") list(list(-0.54 -0.54) list(wev+0.54 lev+0.54)))
     dbCreateRect(v list(20 "drawing") list(list(-mkOut -mkOut) list(wev+mkOut lev+mkOut)))
   ))
