let((root cb drf)
 root=ddGetObj("mock130")~>readPath
 cb=strcat(root "/../skill/callbacks.il")
 when(isFile(cb) load(cb))
 drf=strcat(root "/../display.drf")
 when(isCallable('drLoadDrf) && isFile(drf) drLoadDrf(drf nil))
)
