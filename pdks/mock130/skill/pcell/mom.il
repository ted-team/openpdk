pcDefinePCell(list(ddGetObj("mock130") "mom" "layout")
   ((l 4.0) (m 4))
   let((v metalLayer span x y)
     unless(integerp(m) && m>=2 && l>0.4
       error("MOM requires integer m >= 2 and l > 0.4 um"))
     v=pcCellView
     metalLayer=list(9 "drawing")
     span=0.8*m-0.4
     
     let((net fig)
       net=dbMakeNet(v "A")
       dbCreateTerm(net "A" "inputOutput")
       fig=dbCreateRect(v metalLayer list(0:0 list(span 0.4)))
       dbCreatePin(net fig))

     
     let((net fig)
       net=dbMakeNet(v "B")
       dbCreateTerm(net "B" "inputOutput")
       fig=dbCreateRect(v metalLayer list(list(0 l+0.8) list(span l+1.2)))
       dbCreatePin(net fig))

     for(i 0 m-1
       x=0.8*i
       y=if(evenp(i) then 0.4 else 0.8)
       dbCreateRect(v metalLayer list(list(x y) list(x+0.4 y+l))))
     dbCreateRect(v list(10 "drawing") list(0:0 list(span l+1.2)))
   ))
