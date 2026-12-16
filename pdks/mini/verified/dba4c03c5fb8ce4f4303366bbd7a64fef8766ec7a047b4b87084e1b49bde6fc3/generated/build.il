procedure(buildPDK()
 let((cv port tf)
 tf=techOpenTechFile("mini" "techfile" "w")
 tcLoadTechFile(tf "tech.tf" "w")
 techSaveTechFile(tf)

 pcDefinePCell(list(ddGetObj("mini") "nch" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))

   ))

 pcDefinePCell(list(ddGetObj("mini") "pch" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))

   ))
 cv=dbOpenCellViewByType("mini" "inv_svt" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "nch" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 1.0) list("l" "float" 0.2)))
 dbCreateParamInstByMasterName(cv "mini" "pch" "layout" nil list(0 3.0) "R0" 1 list(list("w" "float" 2.0) list("l" "float" 0.2)))

 foreach(r '((5 (-0.5 2.5) (2.7 5.5))
             (2 (1.0 1.2) (1.2 2.8))
             (3 (1.0 1.9) (1.2 2.1))
             (4 (-1.0 1.8) (1.3 2.2))
             (4 (1.5 0.3) (1.9 3.7))
             (4 (-1.0 0.3) (0.7 0.7))
             (4 (-1.0 3.3) (0.7 3.7)))
   dbCreateRect(cv list(car(r) "drawing") cdr(r)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "inv_svt" "layout" "maskLayout" "r")
 port=outfile("inv_svt.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)

 pcDefinePCell(list(ddGetObj("mini") "nch_lvt" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))
 dbCreateRect(v list(7 "drawing") list(0:0 list(2+l w)))

   ))

 pcDefinePCell(list(ddGetObj("mini") "pch_lvt" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))
 dbCreateRect(v list(7 "drawing") list(0:0 list(2+l w)))

   ))
 cv=dbOpenCellViewByType("mini" "inv_lvt" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "nch_lvt" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 1.0) list("l" "float" 0.2)))
 dbCreateParamInstByMasterName(cv "mini" "pch_lvt" "layout" nil list(0 3.0) "R0" 1 list(list("w" "float" 2.0) list("l" "float" 0.2)))

 foreach(r '((5 (-0.5 2.5) (2.7 5.5))
             (2 (1.0 1.2) (1.2 2.8))
             (3 (1.0 1.9) (1.2 2.1))
             (4 (-1.0 1.8) (1.3 2.2))
             (4 (1.5 0.3) (1.9 3.7))
             (4 (-1.0 0.3) (0.7 0.7))
             (4 (-1.0 3.3) (0.7 3.7)))
   dbCreateRect(cv list(car(r) "drawing") cdr(r)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "inv_lvt" "layout" "maskLayout" "r")
 port=outfile("inv_lvt.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)

 pcDefinePCell(list(ddGetObj("mini") "nch_hvt" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))
 dbCreateRect(v list(8 "drawing") list(0:0 list(2+l w)))

   ))

 pcDefinePCell(list(ddGetObj("mini") "pch_hvt" "layout")
   ((w 1.0) (l 0.2))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(1 "drawing") list(0:0 list(2+l w)))
 dbCreateRect(v list(2 "drawing") list(1:-0.3 list(1+l w+0.3)))
 foreach(x list(0.5 1.5+l)
   dbCreateRect(v list(3 "drawing") list(list(x-0.1 0.4) list(x+0.1 0.6))))
 dbCreateRect(v list(8 "drawing") list(0:0 list(2+l w)))

   ))
 cv=dbOpenCellViewByType("mini" "inv_hvt" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "nch_hvt" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 1.0) list("l" "float" 0.2)))
 dbCreateParamInstByMasterName(cv "mini" "pch_hvt" "layout" nil list(0 3.0) "R0" 1 list(list("w" "float" 2.0) list("l" "float" 0.2)))

 foreach(r '((5 (-0.5 2.5) (2.7 5.5))
             (2 (1.0 1.2) (1.2 2.8))
             (3 (1.0 1.9) (1.2 2.1))
             (4 (-1.0 1.8) (1.3 2.2))
             (4 (1.5 0.3) (1.9 3.7))
             (4 (-1.0 0.3) (0.7 0.7))
             (4 (-1.0 3.3) (0.7 3.7)))
   dbCreateRect(cv list(car(r) "drawing") cdr(r)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "inv_hvt" "layout" "maskLayout" "r")
 port=outfile("inv_hvt.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)

 pcDefinePCell(list(ddGetObj("mini") "rpoly" "layout")
   ((w 1.0) (l 4.0))
   let((v)
     v=pcCellView
     
 dbCreateRect(v list(2 "drawing") list(-0.3:0 list(l+0.3 w)))
 foreach(x list(0.0 l)
   foreach(pair '((3 0.1) (4 0.2))
     let((d)
       d=cadr(pair)
       dbCreateRect(v list(car(pair) "drawing")
         list(list(x-d w/2-d) list(x+d w/2+d))))))
 dbCreateRect(v list(6 "drawing") list(0:0 list(l w)))

   ))
 cv=dbOpenCellViewByType("mini" "test_rpoly_2" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "rpoly" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 1.0) list("l" "float" 2.0)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_rpoly_2" "layout" "maskLayout" "r")
 port=outfile("test_rpoly_2.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_rpoly_4" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "rpoly" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 1.0) list("l" "float" 4.0)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_rpoly_4" "layout" "maskLayout" "r")
 port=outfile("test_rpoly_4.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)

 pcDefinePCell(list(ddGetObj("mini") "mom" "layout")
   ((w 0.4) (l 4.0))
   let((v m)
     v=pcCellView
     m=list(9 "drawing")
     dbCreateRect(v m list(0:0 list(7*w w)))
     dbCreateRect(v m list(list(0 l+3*w) list(7*w l+4*w)))
     foreach(x list(0.0 4*w)
       dbCreateRect(v m list(list(x w) list(x+w l+2*w))))
     foreach(x list(2*w 6*w)
       dbCreateRect(v m list(list(x 2*w) list(x+w l+3*w))))
     dbCreateRect(v list(10 "drawing") list(0:0 list(7*w l+4*w)))
   ))
 cv=dbOpenCellViewByType("mini" "test_mom_2" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "mom" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 0.4) list("l" "float" 2.0)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_mom_2" "layout" "maskLayout" "r")
 port=outfile("test_mom_2.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_mom_4" "layout" "maskLayout" "w")
 dbCreateParamInstByMasterName(cv "mini" "mom" "layout" nil list(0 0.0) "R0" 1 list(list("w" "float" 0.4) list("l" "float" 4.0)))

 dbSave(cv)
 dbClose(cv)
 cv=dbOpenCellViewByType("mini" "test_mom_4" "layout" "maskLayout" "r")
 port=outfile("test_mom_4.txt")
 foreach(s cv~>shapes
   fprintf(port "%L %L\n" s~>layerNum s~>bBox))
 foreach(i cv~>instances
   foreach(s i~>master~>shapes
     fprintf(port "%L %L\n" s~>layerNum dbTransformBBox(s~>bBox i~>transform))))
 close(port)
 dbClose(cv)
 t))
when(errset(buildPDK() t) printf("BUILD_OK\n"))
exit()
