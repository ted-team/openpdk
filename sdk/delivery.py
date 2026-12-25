"""Multi-format PDK distribution layout: oa/ (Cadence OA), ted/ (TED TPDK), epdk/ (Empyrean Aether), qa/."""

from . import calibre, epdk, ota, qa, schematic, ted_pdk

OA_DIR = "oa"
TED_DIR = "ted"
EPDK_DIR = "epdk"
ROOT_FILES = ("cds.lib", "display.drf", "techfile", "mapfile")
OA_MODULES = ("models", "skill", "Calibre")
MODULES = (OA_DIR, TED_DIR, EPDK_DIR, "qa")


def oa_dir(pdk):
    return pdk / OA_DIR


def ted_dir(pdk):
    return pdk / TED_DIR


def epdk_dir(pdk):
    return pdk / EPDK_DIR


def inventory(pdk):
    """Track portable runtime sources across oa/, ted/, epdk/, and qa/. Compiled OA is rebuildable."""
    oa = oa_dir(pdk)
    files = [oa / f for f in ROOT_FILES] + [oa / pdk.name / "libInit.il"]
    for name in OA_MODULES:
        files.extend((oa / name).rglob("*"))
    ted = ted_dir(pdk)
    if ted.is_dir():
        files.extend(ted.rglob("*"))
    ep = epdk_dir(pdk)
    if ep.is_dir():
        files.extend(
            f
            for f in ep.rglob("*")
            if f.is_file() and not epdk.is_native_rel(f.relative_to(ep).as_posix())
        )
    files.extend((pdk / "qa").rglob("*"))
    return {
        f.relative_to(pdk).as_posix(): f
        for f in files
        if f.is_file() and f.relative_to(pdk).as_posix() not in ota.NATIVE
    }


def skill(path, category, name, code):
    rel = f"skill/{category}/{name}.il"
    target = path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(code.strip() + "\n")
    return f' unless(load("{rel}") error("Failed to load {rel}"))\n'


def views(path, spec, lib):
    code = ' let((views)\n views=outfile("views.txt")\n'
    for name, kind in schematic.devices(spec):
        cdf, symbol = schematic.symbol_parts(lib, name, kind, spec)
        code += skill(path, "cdf", name, "let((cdf)\n" + cdf + ")")
        code += skill(path, "symbol", name, "let((cv net fig label)\n" + symbol + ")")
    return code + " close(views)\n )\n"


def finish(path, spec, lib):
    oa = oa_dir(path)
    (oa / "cds.lib").write_text(f"DEFINE {lib} ./{lib}\n")
    (oa / lib).mkdir(exist_ok=True)
    (oa / lib / "libInit.il").write_text(
        f'let((root cb drf)\n'
        f' root=ddGetObj("{lib}")~>readPath\n'
        ' cb=strcat(root "/../skill/callbacks.il")\n'
        ' when(isFile(cb) load(cb))\n'
        ' drf=strcat(root "/../display.drf")\n'
        ' when(isCallable(\'drLoadDrf) && isFile(drf) drLoadDrf(drf nil))\n'
        ')\n'
    )
    (oa / "tech.tf").rename(oa / "techfile")
    if spec["technology"]:
        (oa / "layermap").rename(oa / "mapfile")
    for suffix, sim in [("scs", "spectre"), ("sp", "spectre")]:
        for file in oa.glob("*." + suffix):
            dest = oa / "models" / sim
            dest.mkdir(parents=True, exist_ok=True)
            file.rename(dest / file.name)
    calibre.emit(oa, spec, lib)
    if spec["technology"] and spec["schematic"]:
        ted_pdk.emit(spec, lib, ted_dir(path), oa_rel="../oa")
        epdk.convert(oa_dir(path), epdk_dir(path), compile_oa_db=False)
    qa.emit(path, spec, lib)


def native_files(spec):
    """Only final OA data. Exclude lock files, thumbnails, history and logs."""
    yield ".oalib"
    yield "tech.db"
    for name, _ in schematic.devices(spec):
        yield f"{name}/data.dm"
        for view in ("layout", *schematic.VIEWS):
            yield f"{name}/{view}/master.tag"
            yield f"{name}/{view}/{'layout' if view=='layout' else 'symbol'}.oa"
