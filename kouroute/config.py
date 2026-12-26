"""The one settings file.  Everything has a default; a board can be routed with no settings file at all."""
import copy
import fnmatch
import json

DEFAULTS = {
    "grid_mm": 0.05,             # cell size
    "margin_mm": 0.02,           # added to every spacing to absorb grid rounding
    "routing_layers": None,      # e.g. ["F.Cu", "In2.Cu", "B.Cu"]; None = every copper layer that is not a plane
    "planes": {},                # {"GND": "In1.Cu"}: these nets are joined by dropping a via onto that layer
    "layer_cost": {},            # cost of one step per layer; default 1.15 on the outer layers, 1.0 inside
    "net_rules": [],             # first match wins; anything not given comes from the board's net class
    "skip_nets": [],             # patterns of nets to leave alone
    "fixed_zones": [],           # patterns: zones of these nets on routing layers are kept as solid obstacles/copper
    "edge_clearance_mm": None,   # None = the value in the board's design rules
    "hole_clearance_mm": None,
    "hole_to_hole_mm": None,
    "npth_clearance_mm": None,   # copper to unplated holes; None = the larger of clearance and hole clearance
    "via_in_pad": False,         # True needs filled and capped vias at the board house
    "vias_through_fixed_zones": True,
    "router": {
        "iterations": 150, "time_limit_s": 600,
        "pf_start": 0.5, "pf_mul": 1.5, "pf_max": 2000, "history": 0.3, "via_cost": 10,
        "max_expand": 6000000, "greedy": False, "reroute_all": False,
    },
    "cycles": 8,                 # route -> import -> DRC -> remove violations -> route what is left
    "ripup_mm": 1.0,             # from the 3rd cycle: rip nets this close to an open pad (grows when stuck)
    "pours": [],                 # after routing: [{"net": "GND", "layers": ["F.Cu", "B.Cu"]}]
}
RULE_KEYS = {"nets", "width", "retry_width", "clearance", "via", "drill"}
POUR_KEYS = {"net", "layers", "clearance", "min_width", "priority", "pads"}


class ConfigError(Exception):
    pass


def _check(given, allowed, where):
    bad = sorted(k for k in given if k not in allowed and not k.startswith("_"))
    if bad:
        raise ConfigError("unknown key in %s: %s" % (where, ", ".join(bad)))


def load(path=None):
    cfg = copy.deepcopy(DEFAULTS)
    if not path:
        return cfg
    with open(path, encoding="utf-8") as f:
        try:
            user = json.load(f)
        except ValueError as e:
            raise ConfigError("%s is not valid JSON: %s" % (path, e))
    _check(user, DEFAULTS, path)
    _check(user.get("router", {}), DEFAULTS["router"], '"router"')
    for r in user.get("net_rules", []):
        _check(r, RULE_KEYS, '"net_rules"')
        if "nets" not in r:
            raise ConfigError('every entry of "net_rules" needs "nets"')
    for p in user.get("pours", []):
        _check(p, POUR_KEYS, '"pours"')
    for k, v in user.items():
        if k == "router":
            cfg["router"].update({a: b for a, b in v.items() if not a.startswith("_")})
        elif not k.startswith("_"):
            cfg[k] = v
    if len(cfg["planes"]) > 8:
        raise ConfigError("at most 8 plane nets")
    return cfg


def matches(name, patterns):
    """Shell-style patterns (* and ?), tried on the full name and on the part after the last '/'."""
    if isinstance(patterns, str):
        patterns = [patterns]
    short = name.rsplit("/", 1)[-1]
    return any(name == p or fnmatch.fnmatchcase(name, p) or fnmatch.fnmatchcase(short, p) for p in patterns)


def rule_for(cfg, name):
    for r in cfg["net_rules"]:
        if matches(name, r["nets"]):
            return r
    return {}
