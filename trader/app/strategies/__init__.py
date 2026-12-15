from .range_breakout import RangeBreakout

REGISTRY = {
    "range_breakout": RangeBreakout,
}


def build(cfg_list):
    return [REGISTRY[c["type"]](c) for c in cfg_list]
