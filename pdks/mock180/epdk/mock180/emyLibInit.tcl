##########################################################################
# Empyrean Aether Library Initialization for mock180
# Converted from OpenPDK Cadence OA kit
##########################################################################

set libName $emy_currentLib
set libPath [oa::getPath [oa::LibFind $libName]]

if {[catch { package require tbcload 1.4 } err_msg]} {
    if {[info exists env(PANDA_HOME)] && [info exists env(PLATFORM)]} {
        set libtbcload_so "$env(PANDA_HOME)/../platform/$env(PLATFORM)/lib/tbcload1.4/libtbcload1.4.so"
        if {[file exists $libtbcload_so]} {
            catch { load "$libtbcload_so" tbcload }
        }
    }
}

if {[info exists env(PANDA_HOME)]} {
    set _netlistProc [file join $env(PANDA_HOME) data netlist_procedure.tbc]
    if {[file exists $_netlistProc]} {
        source $_netlistProc
    }
    set _ipdkTcl [file join $env(PANDA_HOME) data iPDK_empyrean.tcl]
    if {[file exists $_ipdkTcl]} {
        source $_ipdkTcl
    }
}

if {[file exists "${libPath}/../tcl"]} {
    foreach f [lsort [glob -nocomplain "${libPath}/../tcl/*.tcl"]] {
        source $f
    }
}

proc emp_defineSpectreModelFiles { lib } {
    global spectreModelFiles
    set fileCount 0
    set modelLibDir [oa::getPath [oa::LibFind $lib]]/../models/spectre
    incr fileCount 1
    set spectreModelFiles($fileCount) [list "$modelLibDir/toplevel.scs" "tt"]
    set spectreModelFiles(0) $fileCount
}

proc emp_defineHspiceModelFiles { lib } {
    global hspiceModelFiles
    set fileCount 0
    set modelLibDir [oa::getPath [oa::LibFind $lib]]/../models/hspice
    incr fileCount 1
    set hspiceModelFiles($fileCount) [list "$modelLibDir/mock180.lib" "tt"]
    set hspiceModelFiles(0) $fileCount
}

emp_defineSpectreModelFiles $libName
emp_defineHspiceModelFiles $libName
