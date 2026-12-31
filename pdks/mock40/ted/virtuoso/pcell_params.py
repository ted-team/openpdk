from ted_pdk_adapter import ParamMapping, PCellRules, PCellRulesRegistry

pcell_rules_registry = PCellRulesRegistry(
    mosfet=PCellRules(
        mappings=[
            ParamMapping("l"),
            ParamMapping("w", "wf"),
            ParamMapping("total_w", "w"),
            ParamMapping("nf"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
    resistor=PCellRules(
        mappings=[
            ParamMapping("l"),
            ParamMapping("w"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
    momcap=PCellRules(
        mappings=[
            ParamMapping("finger_l", "l"),
            ParamMapping("finger_num", "m"),
            ParamMapping("bottom_layer", "botLayer").set_value(lambda p: str(p)[1:]),
            ParamMapping("top_layer", "topLayer").set_value(lambda p: str(p)[1:]),
        ],
        defaults=[],
    ),
    bjt=PCellRules(
        mappings=[
            ParamMapping("we"),
            ParamMapping("le"),
            ParamMapping("m"),
        ],
        defaults=[],
    ),
)
