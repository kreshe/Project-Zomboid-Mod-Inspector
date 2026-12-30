from collections import Counter


def issue(kind, mod, dep):
    line = mod.info_lines.get("require:" + dep, "?")
    return {
        "locations": [f"{mod.label} — mod.info:{line}"],
        "type": kind,
        "mod": mod.label,
        "key": mod.key,
        "dependency": dep,
    }


def check_missing_dependencies(mods):
    installed = {m.mod_id for m in mods if m.mod_id}
    return [
        issue("missing_dependency", m, d)
        for m in mods
        for d in m.dependencies
        if d not in installed
    ]


def check_load_order(mods, order=None):
    if order is None:
        return []
    counts = Counter(order)
    counts_installed = Counter(m.mod_id for m in mods)
    positions = {
        mid: i
        for i, mid in enumerate(order)
        if counts[mid] == counts_installed[mid] == 1
    }
    return [
        issue("load_order", m, d)
        for m in mods
        if m.mod_id in positions
        for d in m.dependencies
        if d in positions and positions[d] > positions[m.mod_id]
    ]
