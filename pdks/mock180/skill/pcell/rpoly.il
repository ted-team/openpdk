pcDefinePCell(list(ddGetObj("mock180") "rpoly" "layout")
   ((w 1.0) (l 4.0))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(2 "drawing") list(-0.3:0 list(l+0.3 w)))
 foreach(x list(0.0 l)
    dbCreateRect(v list(3 "drawing") list(list(x-0.1 w/2-0.1) list(x+0.1 w/2+0.1))))

     let((net fig)
       net=dbMakeNet(v "A")
       dbCreateTerm(net "A" "inputOutput")
       fig=dbCreateRect(v list(4 "drawing") list(list(-0.2 w/2-0.2) list(0.2 w/2+0.2)))
       dbCreatePin(net fig))

     let((net fig)
       net=dbMakeNet(v "B")
       dbCreateTerm(net "B" "inputOutput")
       fig=dbCreateRect(v list(4 "drawing") list(list(l-0.2 w/2-0.2) list(l+0.2 w/2+0.2)))
       dbCreatePin(net fig))
 dbCreateRect(v list(6 "drawing") list(0:0 list(l w)))

   ))
