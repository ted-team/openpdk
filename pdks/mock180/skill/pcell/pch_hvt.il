pcDefinePCell(list(ddGetObj("mock180") "pch_hvt" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
      dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))

     let((net fig)
       net=dbMakeNet(v "G")
       dbCreateTerm(net "G" "inputOutput")
       fig=dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
       dbCreatePin(net fig))

     let((net fig)
       net=dbMakeNet(v "S")
       dbCreateTerm(net "S" "inputOutput")
       fig=dbCreateRect(v list(3 "drawing") list(0.4:0.4 0.6:0.6))
       dbCreatePin(net fig))

     let((net fig)
       net=dbMakeNet(v "D")
       dbCreateTerm(net "D" "inputOutput")
       fig=dbCreateRect(v list(3 "drawing") list(list(1.4+l 0.4) list(1.6+l 0.6)))
       dbCreatePin(net fig))

     let((net fig)
       net=dbMakeNet(v "B")
       dbCreateTerm(net "B" "inputOutput")
       fig=dbCreateRect(v list(4 "pin") list(list(0.4 w+0.05) list(0.6 w+0.25)))
       dbCreatePin(net fig))
 dbCreateRect(v list(8 "drawing") list(0:0 list(2+l w)))

   ))
