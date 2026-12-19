let((root cb drf)
 root=ddGetObj("mini")~>readPath
 cb=strcat(root "/../skill/callbacks.il")
 when(isFile(cb) load(cb))
 drf=strcat(root "/../display.drf")
 when(isCallable('drLoadDrf) && isFile(drf) drLoadDrf(drf nil))
)
