##########################################################################
# OpenPDK Empyrean Aether Tcl CDF Callbacks (converted from skill/callbacks.il)
##########################################################################

proc opdkParseUm {val} {
    set s [string trim $val]
    if {$s eq ""} {
        return 0.0
    }
    if {[regexp {^([+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)([afpnum])?$} $s -> num suf]} {
        set v [expr {double($num)}]
        if {$suf ne ""} {
            switch -- $suf {
                a { return [expr {$v * 1.0e-12}] }
                f { return [expr {$v * 1.0e-9}] }
                p { return [expr {$v * 1.0e-6}] }
                n { return [expr {$v * 1.0e-3}] }
                u { return $v }
                m { return [expr {$v * 1.0e3}] }
            }
        }
        if {[string match "*e*" [string tolower $s]] && abs($v) < 1.0e-2 && $v != 0.0} {
            return [expr {$v * 1.0e6}]
        }
        return $v
    }
    set sci [iPDK_engToSci $s]
    set v [expr {double($sci)}]
    if {abs($v) < 1.0e-2 && $v != 0.0} {
        return [expr {$v * 1.0e6}]
    }
    return $v
}

proc opdkSnapGrid {um} {
    set g 0.005
    set q [expr {double($um) / $g}]
    if {$q >= 0.0} {
        set n [expr {int(floor($q + 0.5 + 1.0e-9))}]
    } else {
        set n [expr {-int(floor(-$q + 0.5 + 1.0e-9))}]
    }
    return [expr {$n * $g}]
}

proc opdkFmtUm {um} {
    set v [opdkSnapGrid $um]
    return [format "%.9gu" $v]
}

proc opdkParseInt {val defaultVal} {
    set s [string trim $val]
    if {[catch { set v [expr {int(round(double([iPDK_engToSci $s])))}] }]} {
        return $defaultVal
    }
    return $v
}

proc opdkMosCB {changed} {
    set inst [iPDK_getCurrentInst]
    if {$inst eq "" || $inst eq "0"} { return 1 }
    set ch [string trimleft $changed "'"]
    set nf [opdkParseInt [iPDK_getParamValue nf $inst] 1]
    if {$nf < 1} { set nf 1 }
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {$mv < 1} { set mv 1 }
    set l [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {$l < 0.04} { set l 0.04 }
    set minWf 0.1
    if {$ch eq "wf"} {
        set wf [opdkSnapGrid [opdkParseUm [iPDK_getParamValue wf $inst]]]
        if {$wf < $minWf} { set wf $minWf }
        set w [opdkSnapGrid [expr {$wf * $nf}]]
    } else {
        set w [opdkSnapGrid [opdkParseUm [iPDK_getParamValue w $inst]]]
        if {$w < [expr {$minWf * $nf}]} { set w [expr {$minWf * $nf}] }
        set wf [opdkSnapGrid [expr {$w / double($nf)}]]
        if {$wf < $minWf} { set wf $minWf }
        set w [opdkSnapGrid [expr {$wf * $nf}]]
    }
    iPDK_setParamValue w [opdkFmtUm $w] $inst 0
    iPDK_setParamValue wf [opdkFmtUm $wf] $inst 0
    iPDK_setParamValue l [opdkFmtUm $l] $inst 0
    iPDK_setParamValue nf [format "%d" $nf] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}

proc opdkResCB {changed} {
    set inst [iPDK_getCurrentInst]
    if {$inst eq "" || $inst eq "0"} { return 1 }
    set w [opdkSnapGrid [opdkParseUm [iPDK_getParamValue w $inst]]]
    if {$w < 0.1} { set w 0.1 }
    set l [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {$l < 0.12} { set l 0.12 }
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {$mv < 1} { set mv 1 }
    iPDK_setParamValue w [opdkFmtUm $w] $inst 0
    iPDK_setParamValue l [opdkFmtUm $l] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}

proc opdkMomCB {changed} {
    set inst [iPDK_getCurrentInst]
    if {$inst eq "" || $inst eq "0"} { return 1 }
    set lv [opdkSnapGrid [opdkParseUm [iPDK_getParamValue l $inst]]]
    if {$lv < 0.145} { set lv 0.145 }
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 4]
    if {$mv < 2} { set mv 2 }
    set bv [opdkParseInt [iPDK_getParamValue botLayer $inst] 2]
    if {$bv < 1} { set bv 1 }
    if {$bv > 4} { set bv 4 }
    set tv [opdkParseInt [iPDK_getParamValue topLayer $inst] 2]
    if {$tv < $bv} { set tv $bv }
    if {$tv > 4} { set tv 4 }
    set nl [expr {$tv - $bv + 1}]
    iPDK_setParamValue l [format "%.9g" $lv] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    iPDK_setParamValue botLayer [format "%d" $bv] $inst 0
    iPDK_setParamValue topLayer [format "%d" $tv] $inst 0
    iPDK_setParamValue nlayer [format "%d" $nl] $inst 0
    return 1
}

proc opdkBjtCB {changed} {
    set inst [iPDK_getCurrentInst]
    if {$inst eq "" || $inst eq "0"} { return 1 }
    set wev [opdkSnapGrid [opdkParseUm [iPDK_getParamValue we $inst]]]
    if {$wev < 0.5} { set wev 0.5 }
    set lev [opdkSnapGrid [opdkParseUm [iPDK_getParamValue le $inst]]]
    if {$lev < 0.5} { set lev 0.5 }
    set mv [opdkParseInt [iPDK_getParamValue m $inst] 1]
    if {$mv < 1} { set mv 1 }
    set eav [expr {$wev * $lev}]
    set epv [expr {2.0 * ($wev + $lev)}]
    iPDK_setParamValue we [opdkFmtUm $wev] $inst 0
    iPDK_setParamValue le [opdkFmtUm $lev] $inst 0
    iPDK_setParamValue ea [format "%.9g" $eav] $inst 0
    iPDK_setParamValue ep [format "%.9g" $epv] $inst 0
    iPDK_setParamValue m [format "%d" $mv] $inst 0
    return 1
}
