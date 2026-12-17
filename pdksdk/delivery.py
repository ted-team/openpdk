"""Cadence library distribution layout, independent of the test workspace."""

from . import ota, calibre, schematic, qa

ROOT_FILES = ("cds.lib", "display.drf", "techfile", "mapfile")
MODULES = ("models", "skill", "Calibre", "qa")


def inventory(pdk):
    """Track portable runtime sources only. OA is a native, rebuildable output."""
    files = [pdk / f for f in ROOT_FILES] + [pdk / pdk.name / "libInit.il"]
    for name in MODULES:
        files.extend((pdk / name).rglob("*"))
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
        cdf, symbol = schematic.symbol_parts(lib, name, kind)
        code += skill(path, "cdf", name, "let((cdf)\n" + cdf + ")")
        code += skill(path, "symbol", name, "let((cv net fig label)\n" + symbol + ")")
    return code + " close(views)\n )\n"


def finish(path, spec, lib):
    (path / "cds.lib").write_text(f"DEFINE {lib} ./{lib}\n")
    (path / lib).mkdir(exist_ok=True)
    (path / lib / "libInit.il").write_text(
        f'let((root)\n root=ddGetObj("{lib}")~>readPath\n'
        ' drLoadDrf(strcat(root "/../display.drf") nil)\n)\n'
    )
    (path / "tech.tf").rename(path / "techfile")
    if spec["technology"]:
        (path / "layermap").rename(path / "mapfile")
    for suffix, sim in [("model", "ngspice"), ("scs", "spectre"), ("sp", "spectre")]:
        for file in path.glob("*." + suffix):
            dest = path / "models" / sim
            dest.mkdir(parents=True, exist_ok=True)
            file.rename(dest / file.name)
    calibre.emit(path, spec, lib)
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
