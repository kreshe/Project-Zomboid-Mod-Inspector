import json
import re
from pathlib import Path

from version import VERSION


def snapshot(mods, r, root, build, game_version):
    active = r["server"]["enabled"] if r["server"] else None
    return {
        "rules": VERSION,
        "game_version": game_version or "не указана",
        "build": build or "auto",
        "profile": Path(r["profile"]).name if r["profile"] else None,
        "order": active,
        "mods": [
            {
                "id": m.mod_id,
                "workshop": m.workshop_id,
                "version": m.version,
                "path": m.path.relative_to(root).as_posix(),
                "active": active is None or m.mod_id in active,
            }
            for m in mods
        ],
    }


def public_report(r):
    # Explicit allowlist. No raw messages, settings, log rows, profile or local paths.
    from core.engine import GROUPS
    from engines.findings import identity

    def clean(value):
        s = str(value)
        if re.search(r"(?i)(?:[a-z]:[\\/]|[/\\](?:users|home)[/\\]|\\\\|@)", s):
            return "скрыто"
        return s

    rows = []
    for group in GROUPS:
        if group == "log":
            continue
        for c in r[group]:
            if c["static_status"] in ("INFO", "SAFE", "COMPATIBILITY"):
                continue
            rows.append(
                {
                    "group": group,
                    "object": clean(identity(c)),
                    "status": c["static_status"],
                    "category": c["category"],
                    "mods": [clean(k[1]) for k in c.get("keys", [])],
                    "minimal": [clean(x) for x in c.get("minimal", [])],
                }
            )
    return {"version": VERSION, "installed": r["installed"], "findings": rows}


def save_data(path, data):
    Path(path).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
