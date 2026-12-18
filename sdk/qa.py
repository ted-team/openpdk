"""Portable acceptance cases. Derive expected coverage from the specification."""
import csv
import io
import json
import math
import re
import shutil
import subprocess
from pathlib import Path

from . import ring, ota, consistency, display, gate, schematic, technology
from .spec import local_mock, check, supply
from .connectivity import METALS, VIA_R


def bench(spec, corner):
    lines = [
        "simulator lang=spectre",
        f'include "../../models/spectre/{corner}.scs"',
        "simulatorOptions options temp=27 tnom=27",
    ]
    signals = []
    vdd = supply(spec)
    length = spec["rules"]["PO.W"][-1]
    for name, kind in schematic.devices(spec):
        node = "v_" + name
        voltage = {"n": str(vdd), "p": str(-vdd)}.get(kind, "1 mag=1")
        lines.append(f"V_{name} ({node} 0) vsource dc={voltage}")
        if kind in ("n", "p"):
            lines.append(f"M_{name} ({node} {node} 0 0) {name} w=1u l={length}u")
        else:
            params = "w=1u l=4u" if kind == "r" else "l_um=4 nfinger=4"
            lines.append(f"X_{name} ({node} 0) {name} {params}")
        signals.append("V_" + name + ":p")
    return "\n".join(
        lines
        + ["save " + " ".join(signals), "bias dc", "freq ac start=1M stop=2M lin=2", ""]
    )


def reference(dev, corner):
    kind, data = dev["kind"], dev["model"]
    if kind in ("n", "p"):
        vt = (data["marker"] or "svt").lower()
        return (
            "A",
            (1 if kind == "n" else -1)
            * corner["bsim4"][kind]["spectre"]["ion_uA"][vt]
            * 1e-6,
        )
    if kind == "r":
        return "ohm", 4 * data["sheet"] * corner["r"]
    return "fF", 3 * 3.6 * data["edge_ff_um"]


def spectre(pdk, spec, work):
    """Simulate the actual shipped .scs and .sp pair, without writing beside them."""
    shutil.copytree(pdk / "models/spectre", work / "models/spectre")
    folder = work / "qa/model"
    shutil.copytree(pdk / "qa/model", folder)
    results = {}
    for corner, params in spec["corners"].items():
        raw = folder / (corner + ".raw")
        log = folder / (corner + ".log")
        with log.open("w") as out:
            subprocess.run(
                ["spectre", corner + ".scs", "-format", "psfascii", "-raw", raw.name],
                cwd=folder,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=120,
                check=True,
            )
        dc = (raw / "bias.dc").read_text()
        ac = (raw / "freq.ac").read_text()
        result = {}
        for name, dev in consistency.definitions(spec).items():
            label = f"{name}/{corner}"
            unit, expected = reference(dev, params)
            if unit == "fF":
                match = re.search(rf'^"V_{name}:p" \(\S+ (\S+)\)', ac, re.M)
                check(match, "missing AC current " + label)
                actual = -float(match[1]) * 1e15 / (2 * math.pi * 1e6)
            else:
                match = re.search(rf'^"V_{name}:p" "I" (\S+)', dc, re.M)
                check(match, "missing DC current " + label)
                actual = -float(match[1])
                if unit == "ohm":
                    check(actual > 0, "nonpositive current " + label)
                    actual = 1 / actual
            check(
                math.isfinite(actual)
                and math.isclose(actual, expected, rel_tol=1e-5, abs_tol=3e-12),
                f"Spectre {label}: {actual} != {expected} {unit}",
            )
            result[name] = dict(expected=expected, actual=actual, unit=unit)
        results[corner] = result
    return results


def drc_library(spec, lib):
    from .calibre_check import probes

    lines = ["let((cv)"]
    for name, delta in [("below", -1), ("equal", 0), ("above", 1)]:
        lines.append(
            f' cv=dbOpenCellViewByType("{lib}_qa" "drc_{name}" "layout" "maskLayout" "w")'
        )
        boxes = probes(spec, delta)
        for k, x, y, u, v in boxes:
            lines.append(
                f' dbCreateRect(cv list("{k}" "drawing") list({x:g}:{y:g} {u:g}:{v:g}))'
            )
        lines.extend(
            [
                f' unless(length(cv~>shapes)=={len(boxes)} error("DRC panel {name}"))',
                " dbSave(cv) dbClose(cv)",
            ]
        )
    return "\n".join(lines + [" t)", ""])


def manifest(spec, lib, report=None):
    """One stable case ID per independent assertion. Inputs never depend on results."""
    rows = {}
    report = report or {}
    pre = report.get("preflight", {})
    cal = report.get("calibre", {})
    vlink = report.get("vlink", {})
    native = pre.get("native", {})

    def add(module, key, stimulus, expected, ok):
        case = module + "/" + key
        check(case not in rows, "duplicate QA case " + case)
        rows[case] = dict(
            stimulus=stimulus,
            expected=expected,
            status=("pass" if ok else "fail") if report else "untested",
        )

    defs = consistency.definitions(spec)
    for ref, name, idx, params in gate.cases(spec, axes=True):
        inst = native.get(ref, {})
        add(
            "pcell",
            ref,
            " ".join(f"{k}={v}" for k, v in params.items()),
            "OA geometry, bbox and pins; edit and restore default",
            inst.get("cell") == name
            and inst.get("parameters") == params
            and set(inst.get("pins", {})) == set(defs[name]["terminals"])
            and inst.get("shapes") == len(gate.expected_rectangles(spec, name, params)),
        )
    for name, dev in defs.items():
        for key, value in [
            ("model", name),
            *((k, d["cdf"]) for k, d in dev["parameters"].items()),
        ]:
            add(
                "cdf",
                name + "." + key,
                "cdfGetBaseCellCDF",
                value,
                pre.get("cdf", {}).get(name, {}).get(key) == value,
            )
        for view in schematic.VIEWS:
            pins = dev["terminals"]
            add(
                "symbol",
                name + "." + view,
                "OA terminals and CDF termOrder",
                " ".join(pins),
                pre.get("pins", {}).get(name, {}).get(view) == sorted(pins),
            )
        for c, params in spec["corners"].items():
            point = report.get("characterization", {}).get(name, {}).get(c, {})
            assets = point.get("csv", []) + point.get("svg", [])
            add(
                "model",
                name + "." + c + ".sweep",
                "27 C; DC or AC sweep",
                "BSIM4 transfer, output, gm, gds, Ion"
                if dev["kind"] in ("n", "p")
                else "current, gm, gds or passive value vs formula",
                point.get("temp_C") == 27
                and point.get("points", 0) > 0
                and point.get("csv")
                and point.get("svg")
                and all(f in report.get("artifacts", {}) for f in assets),
            )
            unit, expected = reference(dev, params)
            m = pre.get("spectre", {}).get(c, {}).get(name, {})
            add(
                "model",
                name + "." + c + ".spectre",
                f"model/{c}.scs",
                f"{expected:g} {unit} rel=1e-5 abs=3e-12",
                m.get("unit") == unit
                and math.isclose(
                    m.get("actual", math.inf), expected, rel_tol=1e-5, abs_tol=3e-12
                ),
            )
    tech = spec["technology"]
    for row in display.from_spec(spec, lib)["entries"]:
        key = row["layer"] + "." + row["purpose"]
        add(
            "display",
            key,
            "libInit.il / drGetPacket",
            row["packet"],
            row["packet"] in pre.get("packets", []),
        )
    for layer in spec["layers"]:
        pair = tech["display"][layer][:2]
        count = report.get("gds", {}).get("rectangles", {}).get(layer, 0)
        add(
            "stream",
            layer,
            "strmout / strmin / strmout",
            f"GDS {pair[0]}/{pair[1]} same geometry",
            count > 0 and count == vlink.get("gds", {}).get(layer),
        )
    add(
        "technology",
        "grid",
        "OA technology and Stream grid",
        f'{tech["dbu"]} DBU/um, {tech["grid_um"]} um',
        pre.get("grid") == [tech["dbu"], tech["grid_um"]]
        and report.get("gds", {}).get("total", 0) > 0,
    )
    routes, vias = technology.resolve(spec)
    for layer, r in routes.items():
        add(
            "technology",
            layer,
            "routing direction / min width / spacing",
            str(r),
            pre.get("routes", {}).get(layer) == r
            and vlink.get("gds", {}).get(layer, 0) > 0,
        )
    for name, v in vias.items():
        add(
            "technology",
            name,
            "OA ViaDef + GDS round trip",
            str(v),
            pre.get("vias", {}).get(name) == v
            and vlink.get("gds", {}).get(v["cut"], 0) > 0,
        )
    for key, rule in spec["rules"].items():
        for phase, offset in [
            ("below", -1),
            ("equal", 0),
            ("above", 1),
            ("stream", None),
        ]:
            n = cal.get("violations", {}).get(phase, {}).get(key.upper())
            test = (
                "out.gds"
                if offset is None
                else f'{rule[-1]+offset*tech["grid_um"]:g} um'
            )
            add(
                "drc",
                key + "." + phase,
                test,
                "violation" if offset == -1 else "clean",
                isinstance(n, int) and (n > 0 if offset == -1 else n == 0),
            )
    cells = [k for k, _ in technology.placements(spec)]
    for cell in cells:
        add("lvs", cell, "labelled GDS + auCdl", "CORRECT", cell in cal.get("lvs", []))
        add(
            "netlist",
            cell,
            "OA schematic / SI / vlink",
            "Spectre, JSON, CDL, auLvs",
            report.get("schematic", {}).get("tt", {}).get(cell)
            and {"json", "cdl"}
            <= set(vlink.get("schematic_exports", {}).get(cell, [])),
        )
        for c in spec["corners"]:
            if cell.startswith("inv_"):
                metrics = report.get("delay", {}).get(cell[4:], {}).get(c, {})
                ok = all(
                    metrics.get(key, 0) > 0
                    for key in ("pre_ps", "post_ps", "rise_pre_ps", "rise_post_ps")
                )
            else:
                ok = any(
                    report.get(k, {}).get(cell, {}).get(c, 0) > 0
                    for k in ("resistance_ohm", "capacitance_ff")
                )
            add("design", cell + "." + c, "Spectre", "timing or passive value", ok)
    for cell in ["inv_svt"] + [
        next(x for x in cells if x.startswith(f"test_{n}_"))
        for n in (*spec["resistors"], *spec["capacitors"])
    ]:
        add(
            "lvs",
            cell + ".bad",
            "alter W or NFINGER",
            "property mismatch",
            cell in cal.get("rejected", []),
        )
    for case, cap, res in [
        ("pex", 3.64 * METALS["M1"][1], 17.5 * METALS["M1"][0]),
        (
            "pex_via",
            2.6 * METALS["M1"][1] + 1.36 * METALS["M2"][1],
            10 * METALS["M1"][0] + 7.5 * METALS["M2"][0] + 2 * VIA_R,
        ),
    ]:
        for key, target in [("cap_ff", cap), ("res_ohm", res)]:
            add(
                "pex",
                case + "." + key,
                "xRC inv_svt " + case,
                f"sum={target:g} rel=0.001",
                math.isclose(cal.get(case, {}).get(key, 0), target, rel_tol=0.001),
            )
    for c in spec["corners"]:
        add(
            "design",
            "mirror." + c,
            "mirror12",
            "pre + post",
            set(report.get("mirror", {}).get("corners", {}).get(c, {}))
            == {"pre", "post"},
        )
    for fault in ["short", "body_error", "gate_open"]:
        add(
            "lvs",
            "mirror." + fault,
            "SDK connectivity",
            "reject",
            fault in report.get("mirror", {}).get("detected", []),
        )
    add(
        "delivery",
        "reopen",
        "cds.lib INCLUDE + libInit.il",
        "all PCells and stop views",
        pre.get("reopened_pcells") == len(defs)
        and pre.get("oa_views") == len(defs) * 4,
    )
    add(
        "delivery",
        "manual",
        "audit manual and SVG",
        "no missing entries",
        pre.get("manual_ok"),
    )
    if lib == "mini" or local_mock(lib):
        ota.checks(add, spec, report.get("ota5t", {}))
        speed = report.get("ring5", {})
        for corner in ("tt", "ss", "ff"):
            target = spec["benchmarks"][corner]
            for load in ("5", "20"):
                key = corner + "_" + load
                freq = target["f" + load]
                add(
                    "e2e",
                    "ring5/" + key,
                    f"{corner} {load} fF/stage",
                    f"{freq} GHz ±5%, duty 35–65%, period spread <2%, swing 10–90% or better",
                    ring.valid(speed.get(key, {}), supply(spec), freq),
                )
        add(
            "e2e",
            "ring5/order",
            "frequency",
            "FF > TT > SS, 5 fF faster than 20 fF",
            ring.ordered(speed),
        )
    if lib == "mini":
        dist = pre.get("distribution", {})
        add(
            "delivery",
            "source",
            "ZIP install + rebuild",
            "same content",
            dist.get("rebuilt")
            and dist.get("sha256") == report.get("artifacts", {}).get("source.zip"),
        )
    return rows


def tables(spec, lib):
    groups = {}
    for case, values in manifest(spec, lib).items():
        module = (
            case.rsplit("/", 1)[0] if case.startswith("e2e/") else case.split("/")[0]
        )
        groups.setdefault(module, []).append(
            [case, values["stimulus"], values["expected"]]
        )
    for module, records in groups.items():
        stream = io.StringIO()
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(["case", "stimulus", "expected"])
        writer.writerows(records)
        yield module + "/cases.csv", stream.getvalue()


def native_skill(spec, lib):
    """Read back the relocated library. Fail on any missing/incorrect OA object."""
    code = ["let((cv cdf tf fp via)", ' fp=outfile("facts.tsv")']
    for name, kind in schematic.devices(spec):
        pins = schematic.geometry(kind)[0]
        for view in ("layout", *schematic.VIEWS):
            code.append(f' cv=dbOpenCellViewByType("{lib}" "{name}" "{view}" "" "r")')
            code.append(f' unless(cv error("missing {name}/{view}"))')
            if view == "layout":
                code.append(f' unless(cv~>isParamCell error("static {name}"))')
                code.append(" tf=techGetTechFile(cv)")
            else:
                code.append(
                    f' unless(length(cv~>terminals)=={len(pins)} error("pin count {name}/{view}"))'
                )
                for pin in pins:
                    code.append(
                        f' unless(dbFindTermByName(cv "{pin}")~>pins error("missing {name}/{view}/{pin}"))'
                    )
                code.append(
                    f' fprintf(fp "pins {name} {view} %s\\n" buildString(cv~>terminals~>name))'
                )
            code.append(" dbClose(cv)")
        code.append(f' cdf=cdfGetBaseCellCDF(ddGetObj("{lib}" "{name}"))')
        for key, value in [("model", name), *schematic.defaults(kind)]:
            param = f'cdfFindParamByName(cdf "{key}")~>defValue'
            code.append(
                f' unless({param}=="{value}" error("wrong default {name}.{key}"))'
            )
            code.append(f' fprintf(fp "cdf {name} {key} %s\\n" {param})')
        for backend in ("spectre", "auCdl", "auLvs"):
            code.append(
                f' unless(equal(cdf->simInfo->{backend}->termOrder \'({" ".join(pins)})) error("wrong order {name}/{backend}"))'
            )
    code.append(
        ' fprintf(fp "grid %g %g\\n" techGetDBUPerUU(tf "maskLayout") techGetMfgGridResolution(tf))'
    )
    routes, vias = technology.resolve(spec)
    for layer in routes:
        code.append(
            f' fprintf(fp "route {layer} %g %g\\n" techGetSpacingRule(tf "minWidth" "{layer}") techGetSpacingRule(tf "minSpacing" "{layer}"))'
        )
    for name in vias:
        code.append(f' via=techFindViaDefByName(tf "{name}")~>params')
        code.append(
            f' fprintf(fp "via {name} %s %g %g %g %g %g %g %g %g\\n" car(via) cadr(via) caddr(via) car(nth(5 via)) cadr(nth(5 via)) car(nth(6 via)) cadr(nth(6 via)) car(nth(7 via)) cadr(nth(7 via)))'
        )
    data = display.from_spec(spec, lib)
    code.append(display.skill_check(data))
    for row in data["entries"]:
        code.append(
            f' fprintf(fp "packet %s\\n" cadr(drGetPacket("display" "{row["packet"]}")))'
        )
    code.extend(
        [
            " close(fp)",
            ' load("array.il")',
            ' load("probes.il")',
            ' load("fixtures.il")',
            ' printf("NATIVE_%s\\n" "OK")',
            ")",
            "exit()",
        ]
    )
    return "\n".join(code) + "\n"


def facts(spec, work, root):
    data = dict(cdf={}, pins={}, routes={}, vias={}, packets=[])
    routes, vias = technology.resolve(spec)
    for line in (work / "facts.tsv").read_text().splitlines():
        kind, name, *fields = line.split()
        if kind == "grid":
            data["grid"] = list(map(float, [name, *fields]))
        elif kind == "packet":
            data["packets"].append(name)
        elif kind in ("pins", "cdf"):
            data[kind].setdefault(name, {})[fields[0]] = (
                fields[1] if kind == "cdf" else sorted(fields[1:])
            )
        elif kind == "route":
            width, spacing = map(float, fields)
            direction = routes[name]["direction"]
            check(
                f'("{name}" "{direction}")' in (root / "techfile").read_text(),
                "route direction " + name,
            )
            data["routes"][name] = dict(
                width=width, spacing=spacing, direction=direction
            )
        elif kind == "via":
            v = vias[name]
            check(
                fields[0] == v["cut"]
                and list(map(float, fields[1:]))
                == [
                    v[k]
                    for k in ("width", "spacing", "lower", "upper")
                    for _ in range(2)
                ],
                "bad via " + name,
            )
            data["vias"][name] = v
        else:
            raise ValueError("unexpected OA result " + line)
    data["native"] = gate.verify_stages(spec, work, axes=True)
    return data


def fixtures(spec, lib):
    from . import build

    target = lib + "_qa"
    return (
        "let((cv port net fig label inst)\n"
        + build.layouts(spec, target).replace(build.LIB, lib)
        + schematic.circuits(spec, lib, target)
        + " t)\n"
    )


def ring_sources(spec):
    vdd = supply(spec)
    length = spec["testbench"].get("ring_l_um", 0.2)
    config = {"vdd": vdd}
    for c in ("tt", "ss", "ff"):
        for load in ("5", "20"):
            config[c + "_" + load] = spec["benchmarks"][c]["f" + load]
    deck = f"""simulator lang=spectre
include "../../../models/spectre/tt.scs"
simulatorOptions options temp=27 tnom=27 reltol=1e-5
parameters load=5f
Vdd (vdd 0) vsource dc={vdd}
subckt inv a y rail
Mn (y a 0 0) nch w=1u l={length}u
Mp (y a rail rail) pch w=2u l={length}u
Cl (y 0) capacitor c=load
ends inv
X0 (x4 x0 vdd) inv
X1 (x0 x1 vdd) inv
X2 (x1 x2 vdd) inv
X3 (x2 x3 vdd) inv
X4 (x3 x4 vdd) inv
ic x0=0 x1={vdd} x2=0 x3={vdd} x4=0
save x0
tran tran stop=32n maxstep=2p
"""
    doc = f"""# 五级反相器环振

在本目录运行 `python3 verify.py`。仅需 Python 3 和 Spectre。可加 `--output results.json` 写到新文件。默认网表 [ring5.scs](ring5.scs) 为 TT 轻载。执行器在临时目录中切换角和负载，不修改库。

电源 {vdd} V，27 °C，SVT，NMOS 和 PMOS 宽度分别为 1 和 2 µm，栅长 {length} µm。每级驱动下一级并额外挂接 5 或 20 fF。用初始条件起振，无外部周期激励。32 ns 瞬态，按半电源交点插值，取最后 8 个完整周期平均。单级平均延迟为 1/(10f)。输出包含 GHz、ps、高电平占空比、周期极差与均值之比及末段电压范围。

[门禁](cases.csv) 按 [本库基准](targets.json) 检查频率和波形质量，并检查角和负载排序。基准取自本库模型，运行时不依赖外部工艺。仅评估原理图级速度，未包括布局布线寄生或随机起振。
"""
    return {
        "e2e/ring5/" + k: v
        for k, v in {
            "ring5.scs": deck,
            "verify.py": Path(ring.__file__).read_text(),
            "targets.json": json.dumps(config, indent=2) + "\n",
            "README.md": doc,
        }.items()
    }


def sources(spec, lib):
    files = dict(tables(spec, lib))
    if lib == "mini":
        files.update(ota.templates())
    elif local_mock(lib):
        files.update(ota.mock_templates(lib, spec))
    if lib == "mini" or local_mock(lib):
        files.update(ring_sources(spec))
    files["pcell/array.il"] = gate.generate(spec, lib, target=lib + "_qa")
    files["design/fixtures.il"] = fixtures(spec, lib)
    files["drc/probes.il"] = drc_library(spec, lib)
    files["technology/read.il"] = native_skill(spec, lib)
    for c in spec["corners"]:
        files["model/" + c + ".scs"] = bench(spec, c)
    files[
        "run.py"
    ] = f'''"""Run this PDK's QA with a matching SDK checkout or source installation."""
import argparse
from pathlib import Path
import subprocess
import sys

pdk = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--sdk", type=Path, default=pdk.parent.parent)
parser.add_argument("--list", action="store_true", help="list cases without using EDA tools")
args = parser.parse_args()
root = args.sdk.resolve()
if not (root / "pdksdk/__main__.py").is_file():
    parser.error("use --sdk to select the matching OpenPDK SDK project root")
cmd = [sys.executable, "-m", "pdksdk", "qa", "{lib}", "--bundle", str(pdk)]
cmd.append("--list" if args.list else "--run")
raise SystemExit(subprocess.call(cmd, cwd=root))
'''
    files[
        "README.md"
    ] = f"""# {lib} 验收测例

此目录随器件库一起发布。每个模块的 cases.csv 指定测例 ID、输入和预期结果。生成新工艺时由 SDK 按定义展开。共 {len(manifest(spec,lib))} 项。测试数据与执行器由配套 SDK 共同维护。请勿单独加载会写库的 SKILL 到已有设计。

在此目录执行 `python3 run.py --list` 查看清单，执行 `python3 run.py` 运行完整验收。独立移动后的交付目录用 `python3 run.py --sdk /path/to/openpdk`，需要包含该节点定义的同版本 SDK。入口核对随库测例和运行文件，独立副本会先验证其模型及已有 OA 数据，再执行配套 SDK 的全流程。没有预编译 OA 的源码包会从空目录复建。

- pcell/array.il 构建默认、联合改参、单参数变化四组实例，并执行修改、保存和恢复。technology/read.il 检查引脚、CDF、端口顺序、显示包、网格、金属和通孔。
- model/*.scs 按角检查 MOS 饱和电流、电阻和 MOM。Spectre 另做 DC、AC 和尺寸扫描。
- drc/probes.il 和 Calibre 共用边界几何，间隔 20 µm，顺序与 drc/cases.csv 一致。lvs 包括正常及错误参数和 SDK 连通性反例。pex 对比原反相器和换层后网表，电阻项为元件值之和。
- design/fixtures.il 在独立 QA 库中生成反相器和无源器件的原理图与版图。netlist、design、symbol、cdf、stream、display 和 delivery 覆盖视图、网表、跨库设计、层映射、文档及重建。运行时由 SDK 生成测试电路、GDS、CDL 和仿真输入。

需要 Virtuoso、vlink、Spectre、OCEAN、SI、Stream、KLayout、Calibre DRC/LVS/xRC 及相应许可。结果写在本机 work 目录的 qa-results.json。通过后可从 work/reopen 启动 Virtuoso，查看 {lib}_qa/acceptance_array 和 drc_below、drc_equal、drc_above。工具失败、遗漏或数值异常均阻止通过。

范围限于本版声明的器件、角、尺寸样本和验证环境。模型检查在 27 °C 进行。电源采用虚拟连接，xRC 采用简化互连模型。未覆盖任意参数组合、全温、统计失配或制造签核。
"""
    if lib == "mini" or local_mock(lib):
        files[
            "README.md"
        ] += "\n- [五级反相器环振](e2e/ring5/README.md) 覆盖三个角和两种负载。\n- [五管 OTA 端到端验收](e2e/ota5t/README.md) 覆盖原理图、版图、DRC、LVS、xRC、三角前后仿和对照实验。单独执行 `python3 e2e/ota5t/verify.py`。\n"
    return files


def emit(path, spec, lib):
    for name, text in sources(spec, lib).items():
        dest = path / "qa" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)


def validate(pdk, spec, lib, *, detached=False):
    """Reject unclassified files and incomplete suites before executing SKILL."""
    from . import delivery

    expected = {
        "cds.lib",
        "display.drf",
        "techfile",
        "mapfile",
        lib + "/libInit.il",
        "skill/build.il",
        f"Calibre/drc/{lib}.drc",
        f"Calibre/lvs/{lib}.lvs",
        f"Calibre/rcx/{lib}.pex",
    }
    if spec["capacitors"]:
        expected.add("Calibre/lvs/devices.cdl")
    for name, _ in schematic.devices(spec):
        expected.update(
            f"skill/{category}/{name}.il" for category in ("pcell", "symbol", "cdf")
        )
    for c in spec["corners"]:
        expected.update(
            (
                f"models/spectre/{c}.scs",
                f"models/spectre/{c}.sp",
            )
        )
    for key, text in sources(spec, lib).items():
        file = pdk / "qa" / key
        check(
            file.is_file() and file.read_text() == text, "missing or stale QA: " + key
        )
        expected.add("qa/" + key)
    native = {lib + "/" + f for f in delivery.native_files(spec)}
    actual = {
        f.relative_to(pdk).as_posix()
        for f in pdk.rglob("*")
        if f.is_file() or f.is_symlink()
    }
    if lib == "mini" and ota.NATIVE & actual:
        expected.update(ota.NATIVE)
    if native & actual:
        expected.update(native)
    if not detached:
        expected.update(
            ("README.md", "PDK.md", "pdk.json", "provenance.json", "manual/display.svg")
        )
        for kind, names in [
            ("pcell", consistency.definitions(spec)),
            ("symbol", consistency.definitions(spec)),
            ("drc", spec["rules"]),
        ]:
            expected.update(f"manual/{kind}/{n}.svg" for n in names)
    check(
        actual == expected,
        "QA inventory mismatch: " + ", ".join(sorted(actual ^ expected)),
    )
    for name in expected:
        file = pdk / name
        check(file.resolve() == pdk.resolve() / name, "unexpected link " + name)


def compare_fixtures(spec, work):
    """Match geometry, instance parameters and terminal connections across builds."""
    for cell, _ in technology.placements(spec):
        for suffix in (".txt", ".oa"):
            path = work / (cell + suffix)
            lines = path.read_text().splitlines()
            check(
                lines
                and sorted(lines)
                == sorted((work / "reopen" / path.name).read_text().splitlines()),
                "QA fixture mismatch " + path.name,
            )


def evaluate(spec, lib, report):
    rows = manifest(spec, lib, report)
    check(rows and report, "empty QA result")
    failed = [k for k, r in rows.items() if r["status"] != "pass"]
    check(not failed, "QA failed: " + ", ".join(failed))
    return rows


def check_bundle(bundle, pdk, spec, run):
    """A relocated kit must match the SDK definition before any replay."""
    import tempfile
    from . import build, delivery, example, workspace

    lib = pdk.name
    validate(bundle, spec, lib, detached=not (bundle / "pdk.json").is_file())
    work = Path(tempfile.mkdtemp(prefix="bundle-", dir=workspace.location(pdk, "runs")))
    expected = work / lib
    build.generate(spec, lib, expected, kit=True)
    for rel, file in delivery.inventory(expected).items():
        check(
            (bundle / rel).read_bytes() == file.read_bytes(), f"bundle differs: {rel}"
        )
    if run:
        spectre(bundle, spec, work / "spectre")
        if (bundle / lib / "tech.db").is_file():
            check(
                bundle.name == lib,
                "use the original library name for the bundle folder",
            )
            example.verify_native(bundle, spec, work / "reopen")
        print("bundle", work, flush=True)


def summary(pdk, spec, args, root, digest, write):
    import tempfile
    from collections import Counter
    from . import build, health, workspace

    if (pdk / "pdk.json").is_file():
        validate(pdk, spec, pdk.name)
    report = {}
    state = "测例计划"
    if not args.list:
        with tempfile.TemporaryDirectory() as folder:
            stage = Path(folder)
            build.generate(spec, pdk.name, stage)
            write(stage / "gate.json", health.gate_inputs(root, pdk))
            rev = digest(stage)
            report, state = health.evidence(pdk, rev, digest)
    rows = manifest(spec, pdk.name, report)
    if report:
        saved = workspace.state(pdk) / "verified" / rev / "qa-results.json"
        if pdk.name == "mini" or local_mock(pdk.name):
            check(
                "ring5.json" in report.get("artifacts", {})
                and json.loads(saved.with_name("ring5.json").read_text())
                == report.get("ring5")
                and "ota5t.json" in report.get("artifacts", {})
                and json.loads(saved.with_name("ota5t.json").read_text())
                == report.get("ota5t"),
                "missing or inconsistent OTA results",
            )
        check(
            report.get("qa_cases") == len(rows)
            and saved.is_file()
            and "qa-results.json" in report.get("artifacts", {})
            and json.loads(saved.read_text()) == rows,
            "missing or inconsistent QA results",
        )
    counts = Counter(r["status"] for r in rows.values())
    visible = {
        k: v for k, v in rows.items() if not args.missing or v["status"] != "pass"
    }
    if args.json:
        print(
            json.dumps(
                dict(evidence=state, summary=counts, cases=visible),
                indent=2,
                ensure_ascii=False,
            )
        )
    else:
        print(pdk.name, state, dict(counts))
        if args.list or args.missing:
            for k, v in visible.items():
                print(k, v["stimulus"], "=>", v["expected"])
    if not args.list and (not report or counts["pass"] != len(rows)):
        raise SystemExit(1)
