"""Fold ordered, additive requests into one validated PDK definition."""
import json
import math
import re


def check(condition, message):
    if not condition:
        raise ValueError(message)


def identifier(s):
    check(
        isinstance(s, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,39}", s),
        f"invalid identifier {s!r}",
    )
    return s


def number(v):
    check(type(v) in (float, int) and math.isfinite(v), f"invalid number {v!r}")
    return v


def model(polarity, vt):
    return polarity + "ch" + ("" if vt == "svt" else "_" + vt)


def local_mock(lib):
    return lib in {"mock180", "mock130", "mock90", "mock65", "mock40", "mock28"}


def supply(spec):
    return spec["corners"]["tt"].get("vdd", 1.2)


def mos_values(pol, device, c, noise=None):
    sign = 1 if pol == "n" else -1
    v = device["vto"] + c["dv"]
    p = c["bsim4"][pol]
    out = dict(
        level=54,
        cg_p=c["cg_p"],
        vth0_V=sign * (v + p["offset"]),
        vdd_V=c["vdd"],
        **{key: c[key] for key in ("toxe_nm", "dlc_nm") if key in c},
        **p["params"],
    )
    if noise:
        np_ = noise[pol]
        out.update(
            fnoimod=noise["fnoimod"],
            tnoimod=noise["tnoimod"],
            noia=np_["noia"],
            noib=np_["noib"],
            noic=np_["noic"],
            em=noise["em"],
            ef=noise["ef"],
            ntnoi=noise["ntnoi"],
        )
    return out


def mos_card(name, pol, d, c, noise=None):
    m = mos_values(pol, d, c, noise)
    line = f".model {name} {pol}mos level={m['level']}"
    card = (
        line
        + f" version=4.8.1 toxe={c.get('toxe_nm',4.2):g}n tnom=27 vth0={m['vth0_V']:g}"
        + f" u0={m['u0']:g} vsat={m['vsat']:g} ua={m['ua_nm']*1e-9:g} ub={m['ub_e18']*1e-18:g}"
        + f" rdsw={m['rdsw']:g} lint={m['lint_nm']*1e-9:g} voff={m['voff']:g} nfactor={m['nfactor']:g}"
        + f" eta0={m['eta0']:g} dsub={m['dsub']:g} pclm={m['pclm']:g} pvag={m['pvag']:g} pdiblc1=0 pdiblc2={m['pdiblc2']:g}"
        + f" k1=0.5 k2=-0.02 dvt0=0 dvt0w=0 k3=0 w0=2u lvth0={m['lvth0']:g} delta={m['delta']:g}"
        + f" lpe0=0 xj=0.1u cgso={m['cg_p']:g}p cgdo={m['cg_p']:g}p"
        + (f" cf=0 dlc={c['dlc_nm']:g}n" if "dlc_nm" in c else "")
    )
    if noise:
        card += (
            f" fnoimod={m['fnoimod']} tnoimod={m['tnoimod']}"
            f" noia={m['noia']:g} noib={m['noib']:g} noic={m['noic']:g}"
            f" em={m['em']:g} ef={m['ef']:g} ntnoi={m['ntnoi']:g}"
        )
    return card


def validate_noise(noise):
    req = {"fnoimod", "tnoimod", "ntnoi", "em", "ef", "n", "p", "resistor_thermal"}
    check(set(noise) == req, "invalid noise fields")
    check(
        type(noise["fnoimod"]) is int
        and noise["fnoimod"] in (0, 1)
        and type(noise["tnoimod"]) is int
        and noise["tnoimod"] in (0, 1, 2)
        and isinstance(noise["resistor_thermal"], bool),
        "invalid noise mode flags",
    )
    check(
        number(noise["ntnoi"]) > 0
        and number(noise["em"]) > 0
        and 0 < number(noise["ef"]) <= 2.0,
        "invalid noise scalar range",
    )
    for pol in ("n", "p"):
        p = noise[pol]
        check(
            isinstance(p, dict)
            and set(p) == {"noia", "noib", "noic"}
            and number(p["noia"]) > 0
            and number(p["noib"]) >= 0
            and number(p["noic"]) >= 0,
            f"invalid noise.{pol} parameters",
        )


def validate_montecarlo(mc):
    check(set(mc) == {"process", "mismatch"}, "montecarlo requires process and mismatch")
    proc, mis = mc["process"], mc["mismatch"]
    check(isinstance(proc, dict) and isinstance(mis, dict), "montecarlo blocks must be dicts")
    p_keys = {"dvth_n_V", "dvth_p_V", "du0_n_rel", "du0_p_rel", "dr_rel", "dc_rel"}
    p_opt = {"dis_bjt_rel"}
    m_keys = {
        "avt_n_mV_um",
        "avt_p_mV_um",
        "abeta_n_pct_um",
        "abeta_p_pct_um",
        "ar_pct_um",
        "ac_pct_um",
    }
    m_opt = {"avbe_mV_um"}
    check(p_keys <= set(proc) <= (p_keys | p_opt), "invalid montecarlo.process keys")
    check(m_keys <= set(mis) <= (m_keys | m_opt), "invalid montecarlo.mismatch keys")
    if "dis_bjt_rel" in proc:
        check(0 <= number(proc["dis_bjt_rel"]) < 0.5, "invalid montecarlo.process.dis_bjt_rel")
    if "avbe_mV_um" in mis:
        check(0 <= number(mis["avbe_mV_um"]) < 20, "invalid montecarlo.mismatch.avbe_mV_um")
    check(
        0 < number(proc["dvth_n_V"]) < 0.2
        and 0 < number(proc["dvth_p_V"]) < 0.2
        and 0 <= number(proc["du0_n_rel"]) < 0.5
        and 0 <= number(proc["du0_p_rel"]) < 0.5
        and 0 <= number(proc["dr_rel"]) < 0.5
        and 0 <= number(proc["dc_rel"]) < 0.5,
        "invalid montecarlo.process range",
    )
    check(
        0 < number(mis["avt_n_mV_um"]) < 50
        and 0 < number(mis["avt_p_mV_um"]) < 50
        and 0 <= number(mis["abeta_n_pct_um"]) < 20
        and 0 <= number(mis["abeta_p_pct_um"]) < 20
        and 0 <= number(mis["ar_pct_um"]) < 20
        and 0 <= number(mis["ac_pct_um"]) < 20,
        "invalid montecarlo.mismatch range",
    )


def validate_bsim4(c):
    check(
        number(c["vdd"]) in (0.9, 1.1, 1.2, 1.8) and set(c["bsim4"]) == {"n", "p"},
        "unsupported supply or missing BSIM4 pair",
    )
    fields = set(
        "u0 vsat ua_nm ub_e18 rdsw lint_nm voff nfactor eta0 dsub pclm pdiblc2 lvth0 delta pvag".split()
    )
    for p in c["bsim4"].values():
        check(
            set(p) == {"offset", "params", "spectre"}
            and abs(number(p["offset"])) < 0.2,
            "BSIM4 fields",
        )
        m = p["params"]
        check(
            set(m) == fields and all(math.isfinite(number(v)) for v in m.values()),
            "BSIM4 parameters",
        )
        check(
            0 <= m["lint_nm"] < 90
            and min(m[k] for k in ("u0", "vsat", "nfactor", "pclm", "delta")) > 0,
            "BSIM4 range",
        )
        row = p["spectre"]
        check(
            set(row) == {"ion_uA"}
            and set(row["ion_uA"]) == {"svt", "lvt", "hvt"}
            and all(number(v) > 0 for v in row["ion_uA"].values()),
            "BSIM4 regression anchors",
        )


def request_sort_key(path):
    """Sort request filenames by leading numeric prefix so 100-bjt.json follows 90-*.json."""
    name = getattr(path, "name", str(path))
    m = re.match(r"^(\d+)-", name)
    return (0, int(m.group(1)), name) if m else (1, 0, name)


def inputs(folder):
    """An example ships one ordered definition. Development trees use separate files."""
    definition = folder.parent / "pdk.json"
    if definition.is_file():
        modules = json.loads(definition.read_text())
        check(isinstance(modules, dict), "expected a map of PDK modules")
        for i, (name, body) in enumerate(modules.items()):
            yield folder / f"{10*i:02}-{identifier(name)}.json", body
    for path in sorted(folder.glob("*.json"), key=request_sort_key):
        yield path, json.loads(path.read_text())


def load(folder):
    spec = dict(
        benchmarks={},
        testbench={},
        schematic={},
        technology={},
        noise={},
        montecarlo={},
        layers=[],
        rules={},
        corners={},
        mos={},
        resistors={},
        capacitors={},
        bjt={},
    )
    history = {}
    for f, req in inputs(folder):
        check(f.name not in history, "duplicate module " + f.name)
        history[f.name] = req
        check(
            all(
                isinstance(req.get(k), str) and req[k].strip()
                for k in ("goal", "source")
            ),
            f"{f}: goal/source required",
        )
        for group, items in req.items():
            if group in ("goal", "source"):
                continue
            check(group in spec, f"unknown module {group}")
            if group == "layers":
                check(isinstance(items, list), "expected layer list")
                spec[group].extend(items)
            else:
                check(isinstance(items, dict), group)
                for name, item in items.items():
                    if group == "technology" and name in ("display", "routes", "vias"):
                        check(isinstance(item, dict), name)
                        rows = spec[group].setdefault(name, {})
                        check(
                            not rows.keys() & item.keys(),
                            f"duplicate technology.{name}",
                        )
                        rows.update(item)
                        continue
                    check(name not in spec[group], f"duplicate {group}.{name}")
                    spec[group][name] = item
    layers = spec["layers"]
    check(layers[:5] == ["OD", "PO", "CT", "M1", "NW"], "base layer order")
    check(
        len(set(layers)) == len(layers) and len(layers) <= 100,
        "layer collision or limit",
    )
    for layer in layers:
        check(identifier(layer).isupper(), layer)
    check("tt" in spec["corners"] and "svt" in spec["mos"], "tt and svt required")
    bench = spec["testbench"]
    if bench:
        req_bench = {"ring_l_um", "bias_V", "cm_V"}
        opt_bench = {
            "ring_wn_um",
            "ring_wp_um",
            "ota_l_um",
            "ota_dp_wf_um",
            "ota_dp_nf",
            "ota_dp_m",
            "ota_pm_wf_um",
            "ota_pm_nf",
            "ota_tail_wf_um",
            "ota_tail_nf",
        }
        check(
            req_bench <= set(bench) <= (req_bench | opt_bench)
            and spec["rules"]["PO.W"][-1] <= number(bench["ring_l_um"]) <= 0.2
            and 0 < number(bench["bias_V"]) < number(bench["cm_V"]) < supply(spec),
            "invalid circuit testbench",
        )
        for k in ("ring_wn_um", "ring_wp_um", "ota_dp_wf_um", "ota_pm_wf_um", "ota_tail_wf_um"):
            if k in bench:
                check(number(bench[k]) > 0, f"invalid circuit testbench {k}")
        if "ota_l_um" in bench:
            check(
                spec["rules"]["PO.W"][-1] <= number(bench["ota_l_um"]) <= 5.0,
                "invalid circuit testbench ota_l_um",
            )
        for k in ("ota_dp_nf", "ota_dp_m", "ota_pm_nf", "ota_tail_nf"):
            if k in bench:
                check(
                    type(bench[k]) is int and bench[k] >= 1,
                    f"invalid circuit testbench {k}",
                )
    for corner, row in spec["benchmarks"].items():
        check(
            corner in spec["corners"]
            and set(row) == {"f5", "f20", "gain_dB", "unity_MHz", "idd_uA", "vout_V"}
            and all(number(value) > 0 for value in row.values())
            and row["f5"] > row["f20"],
            "invalid circuit benchmark",
        )
    check(set(spec["mos"]) <= {"svt", "lvt", "hvt"}, "unsupported threshold variant")
    names = set()
    markers = set(layers[:5])
    for group in ("mos", "resistors", "capacitors", "corners"):
        for key, d in spec[group].items():
            check(identifier(key).islower(), key)
            if group == "corners":
                check(
                    set(d) - {"toxe_nm", "dlc_nm"}
                    == {"vdd", "dv", "cg_p", "bsim4", "r"}
                    and 0.5 <= number(d.get("toxe_nm", 4.2)) <= 10
                    and 0
                    <= number(d.get("dlc_nm", 0))
                    < 500 * spec["rules"]["PO.W"][-1]
                    and number(d["r"]) > 0
                    and 0 < number(d["cg_p"]) < 10000,
                    "expected BSIM4 corner " + key,
                )
                number(d["dv"])
                validate_bsim4(d)
                check(d["vdd"] == supply(spec), "mixed supply voltages")
                continue
            is_mos = group == "mos"
            field = "vto" if is_mos else "sheet"
            if group == "capacitors":
                field = "edge_ff_um"
                check(
                    "M2" in layers and d["marker"] != "M2",
                    "MOM requires M2 and a marker",
                )
            check(set(d) == {"marker", field} and number(d[field]) > 0, key)
            marker = d["marker"]
            if is_mos and key == "svt":
                check(marker is None, "svt must be unmarked")
            else:
                check(
                    marker in layers and marker not in markers, f"bad marker {marker}"
                )
                markers.add(marker)
            if is_mos:
                for c in spec["corners"].values():
                    for pol in "np":
                        offset = c["bsim4"][pol]["offset"]
                        check(
                            0 < d[field] + number(c["dv"]) + offset < supply(spec),
                            "Vt outside supply",
                        )
            for name in [model(p, key) for p in "np"] if is_mos else [key]:
                check(
                    name not in names and not name.startswith(("inv_", "test_")),
                    f"cell collision {name}",
                )
                names.add(name)
    if spec["bjt"]:
        from . import bjt

        bjt.validate(spec, names, markers)
    for key, r in spec["rules"].items():
        check(
            isinstance(r, list)
            and len(r) >= 3
            and r[0]
            in (
                "width",
                "exact_width",
                "spacing",
                "spacing2",
                "enclosure",
                "extension",
                "disjoint",
            ),
            key,
        )
        if r[0] == "disjoint":
            check(
                len(r) == 3 and all(layer in layers for layer in r[1:]) and r[1] != r[2],
                key,
            )
            continue
        expected_len = 4 if r[0] in ("enclosure", "spacing2", "extension") else 3
        check(
            len(r) == expected_len
            and all(layer in layers for layer in r[1:-1])
            and number(r[-1]) >= 0.001,
            key,
        )
        check(expected_len != 4 or r[1] != r[2], key)
    if spec["noise"]:
        validate_noise(spec["noise"])
    if spec["montecarlo"]:
        validate_montecarlo(spec["montecarlo"])
    if spec["schematic"]:
        check(
            list(spec["schematic"]) == ["enabled"]
            and spec["schematic"]["enabled"] is True,
            "schematic requires enabled=true",
        )
    if spec["technology"]:
        from . import geom
        from .technology import resolve

        routes, _ = resolve(spec)
        rules = spec["rules"]
        if rules:
            grid = number(spec["technology"]["grid_um"])
            for rname, r in rules.items():
                if r[0] == "disjoint":
                    continue
                val = number(r[-1])
                check(
                    abs(val / grid - round(val / grid)) < 1e-8,
                    f"off-grid rule {rname}={val:g} for grid={grid:g}",
                )
                if r[0] == "exact_width":
                    check(
                        abs(val / (2 * grid) - round(val / (2 * grid))) < 1e-8,
                        f"off-grid cut center {rname}={val:g} for grid={grid:g}",
                    )
            m = geom.metrics(spec)
            for w_key, enc_key in (
                ("NW.W", "NW.ENC.OD"),
                ("NP.W", "NP.ENC.OD"),
                ("PP.W", "PP.ENC.OD"),
            ):
                if w_key in rules and enc_key in rules:
                    check(
                        m["min_wf"] + 2 * number(rules[enc_key][-1]) >= number(rules[w_key][-1]) - 1e-9,
                        f"min_wf + 2*{enc_key} < {w_key}",
                    )
            beol = [ml for ml in ("M1", "M2", "M3", "M4") if ml in routes]
            for a, b in zip(beol, beol[1:]):
                if f"{a}.W" in rules and f"{b}.W" in rules:
                    check(
                        number(rules[f"{a}.W"][-1]) <= number(rules[f"{b}.W"][-1]) + 1e-9,
                        f"non-monotonic BEOL width {a}.W > {b}.W",
                    )
                if f"{a}.S" in rules and f"{b}.S" in rules:
                    check(
                        number(rules[f"{a}.S"][-1]) <= number(rules[f"{b}.S"][-1]) + 1e-9,
                        f"non-monotonic BEOL spacing {a}.S > {b}.S",
                    )
    return dict(spec, history=history)
