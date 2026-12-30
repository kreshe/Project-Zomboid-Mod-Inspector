from collections import Counter, defaultdict

from analyzers.console import analyze_console
from analyzers.dependency import check_missing_dependencies
from analyzers.server import analyze_server
from core.indexer import index_mod
from core.scanner import scan_workshop
from engines.conflict_engine import (
    check_files,
    check_lua_conflicts,
    item_checks,
    owners_record,
)
from engines.semantic import inspect_calls, registries, resources, unresolved

GROUPS = (
    "lua",
    "items",
    "internal",
    "structure",
    "files",
    "models",
    "diagnostics",
    "duplicates",
    "missing",
    "order",
    "log",
    "recipes",
)


class ModChecker:
    def __init__(self, mods, server_path=None):
        self.mods = mods
        self.server_path = server_path

    def run(
        self, checkpoint=lambda: None, console=None, game=None, probe=False, limit=24
    ):
        server = (
            analyze_server(self.server_path, self.mods) if self.server_path else None
        )
        enabled = set(server["enabled"]) if server else None
        mods = [m for m in self.mods if enabled is None or m.mod_id in enabled]
        ids = defaultdict(dict)
        for m in mods:
            if m.mod_id:
                ids[m.mod_id][m.key] = m
        items, internal, structure = item_checks(mods)
        lua = check_lua_conflicts(mods)
        diagnostics, providers = inspect_calls(mods, lua)
        files = check_files(mods, checkpoint)
        registries(mods, files)
        models = resources(mods, files, providers)

        refs = unresolved(mods)
        report = {
            "references": refs,
            "profile": str(self.server_path) if self.server_path else None,
            "lua": lua,
            "diagnostics": diagnostics,
            "models": models,
            "uncertain": [
                {"mod": m.label, "candidate": name, "file": rel, "line": line}
                for m in mods
                for name, rel, line in m.uncertain
            ],
            "items": items,
            "internal": internal,
            "structure": structure,
            "files": files,
            "indexed_items": sum(len(m.item_ids) for m in mods),
            "missing": check_missing_dependencies(mods),
            "order": server["order"] if server else [],
            "duplicates": [
                dict(
                    id=k,
                    locations=[
                        f"{m.label} — {m.path}/mod.info:{m.info_lines.get('id', '?')}"
                        for m in v.values()
                    ],
                    **owners_record(v),
                )
                for k, v in ids.items()
                if len(v) > 1
            ],
            "server": server,
            "active": len(mods),
            "log": [],
            "console": None,
        }

        from analyzers import assets, flow, recipes

        report["recipes"], report["craft"] = recipes.analyze(
            mods, self.mods, checkpoint
        )
        report["assets"] = assets.analyze(mods, report, checkpoint, self.mods)
        report["flow"] = flow.analyze(mods, report)

        def entries():
            return [c for group in GROUPS for c in report[group]]

        if console:
            report["log"], report["console"] = analyze_console(
                console, mods, entries(), checkpoint
            )
        for c in entries():
            risk = c.setdefault("risk", 70)
            c.setdefault(
                "status",
                "HIGH"
                if risk >= 60
                else "MEDIUM"
                if risk
                else "SAFE"
                if "идентичны" in c.get("reason", "")
                else "INFO",
            )
        from engines.findings import decorate

        if probe:
            from engines.findings import signature

            for c in entries():
                c["uid"] = signature(c)
                if c.get("linked_calls"):
                    c["risk"] = 0
            return report
        from analyzers.base_game import classify
        from engines.resolution import enrich
        from engines.scenarios import isolate

        decorate(mods, report, GROUPS)
        report["base_game"] = classify(report, mods, self.mods, game, checkpoint)
        enrich(mods, report, GROUPS, checkpoint)
        report["scenarios"] = isolate(mods, report, GROUPS, checkpoint, limit)
        report["counts"] = dict(Counter(c["status"] for c in entries()))
        report["actionable"] = sum(c["risk"] > 0 for c in entries())
        return report


def inspect_folder(
    folder,
    server=None,
    build=None,
    progress=lambda n: None,
    checkpoint=lambda: None,
    console=None,
    game=None,
    game_version=None,
    limit=24,
):
    warnings = []
    progress(0)
    mods = scan_workshop(folder, warnings.append, checkpoint, build)
    progress(10)
    total = sum(len(m.lua_files) + len(m.script_files) for m in mods)
    done = 0
    last = 10

    def tick():
        nonlocal done, last
        checkpoint()
        done += 1
        value = 10 + 80 * done // max(1, total)
        if value != last:
            progress(value)
            last = value

    for m in mods:
        checkpoint()
        index_mod(m, tick)
        warnings.extend(m.warnings)
    progress(92)
    checkpoint()
    report = ModChecker(mods, server).run(checkpoint, console, game, limit=limit)
    from reports.snapshot import snapshot

    report["snapshot"] = snapshot(mods, report, folder, build, game_version)
    checkpoint()
    report["warnings"] = warnings
    report["installed"] = len(mods)
    report["build"] = build or "auto"
    return mods, report
