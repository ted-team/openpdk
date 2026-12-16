"""Emit inline OA layout terminal creation so evaluation needs no startup script."""


def pin(name, shape):
    return f"""
     let((net fig)
       net=dbMakeNet(v "{name}")
       dbCreateTerm(net "{name}" "inputOutput")
       fig={shape}
       dbCreatePin(net fig))
"""
