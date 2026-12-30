from collections import Counter
from pathlib import Path

from analyzers.dependency import check_load_order


def split_list(value):
    return [v for part in value.split(";") if (v := part.strip().lstrip("\\").strip())]


def analyze_server(server_path, mods):
    fields = {}
    for line in (
        Path(server_path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    ):
        key, sep, val = line.partition("=")
        if sep:
            fields[key.strip().lower()] = val.strip()
    if "mods" not in fields:
        raise ValueError("В выбранном INI нет строки Mods=")
    order = split_list(fields["mods"])
    active = set(order)
    workshops = set(split_list(fields.get("workshopitems", "")))
    installed = {m.mod_id for m in mods}
    available = {m.workshop_id for m in mods}
    return {
        "enabled": order,
        "missing_mods": sorted(active - installed),
        "missing_workshop": sorted(workshops - available),
        "unlisted_workshop": sorted(
            {m.workshop_id for m in mods if m.mod_id in active and m.workshop_id}
            - workshops
        ),
        "unused_mods": [m.label for m in mods if m.mod_id not in active],
        "repeated": [mid for mid, count in Counter(order).items() if count > 1],
        "order": check_load_order(mods, order),
    }
