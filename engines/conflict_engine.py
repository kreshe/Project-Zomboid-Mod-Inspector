from collections import defaultdict
from hashlib import file_digest

from core.rules import CRITICAL_CLASSES, IMPORTANT_FUNCTIONS
from engines.semantic import compare_fields, decision, lua_evidence


def owners_record(owners):
    return {"mods": [m.label for m in owners.values()], "keys": list(owners)}


def assess(owners, bodies, base):
    if bodies and all(bodies) and len(set(bodies)) == 1:
        return 0, "Одинаковые определения"
    return base, "Разные определения" if all(
        bodies
    ) else "Проверьте определения вручную"


def check_lua_conflicts(mods):
    index = defaultdict(list)
    for m in mods:
        for f in m.lua_functions:
            index[f.class_name, f.function_name].append((m, f))
    results = []
    for (cls, fn), entries in sorted(index.items()):
        owners = {m.key: m for m, _ in entries}
        if len(owners) < 2:
            continue
        paths = defaultdict(set)
        for m, f in entries:
            paths[f.relative_file.casefold()].add(m.key)
        same = any(len(keys) > 1 for keys in paths.values())
        base = (
            (40 if cls in CRITICAL_CLASSES else 0)
            + (30 if fn in IMPORTANT_FUNCTIONS else 0)
            + (30 if same else 0)
        )
        risk, reason = assess(
            owners, [f.body for _, f in entries], max(45 if not cls else 30, base)
        )
        results.append(
            {
                "type": "lua",
                "class": cls,
                "function": fn,
                "risk": risk,
                "same_file": same,
                "reason": reason,
                "locations": [
                    f"{m.label} — {f.relative_file}:{f.line}" for m, f in entries
                ],
                **owners_record(owners),
            }
        )
        lua_evidence(results[-1], entries)
    return results


def item_checks(mods):
    index = defaultdict(list)
    internal = []
    structure = []

    def record(name, entries, kind):
        owners = {m.key: m for m, _, _, _ in entries}
        return compare_fields(
            {
                "type": kind,
                "item": name,
                **owners_record(owners),
                "locations": [
                    f"{m.label} — {rel}:{line}" for m, rel, line, _ in entries
                ],
            },
            [d for _, _, _, d in entries],
        )

    for m in mods:
        for name, defs in sorted(m.declarations.items()):
            entries = [(m, *entry) for entry in defs]
            index[name].extend(entries)
            if len(defs) > 1:
                internal.append(record(name, entries, "internal"))
        grouped = defaultdict(list)
        for rel, line, message in m.structure:
            grouped[rel].append((line, message))
        for rel, rows in grouped.items():
            summary = f"{rel} · сообщений: {len(rows)}"
            structure.append(
                decision(
                    {
                        "type": "structure",
                        "name": rel,
                        "locations": [
                            f"{m.label} — {rel}:{line} · {message}"
                            for line, message in sorted(rows)
                        ],
                        **owners_record({m.key: m}),
                    },
                    "HIGH",
                    summary,
                )
            )
    items = [
        record(name, entries, "item")
        for name, entries in sorted(index.items())
        if len({e[0].key for e in entries}) > 1
    ]
    return items, internal, structure


def check_item_conflicts(mods):
    return item_checks(mods)[0]


def check_files(mods, checkpoint):
    paths = defaultdict(list)
    for m in mods:
        for rel, path in m.media.items():
            paths[rel].append((m, path))
    result = []
    for rel, entries in sorted(paths.items()):
        if len(entries) < 2:
            continue
        checkpoint()
        owners = {m.key: m for m, _ in entries}
        groups = {}
        locations = []
        first = None
        empty = False
        unreadable = False
        for m, path in entries:
            try:
                size = path.stat().st_size
                empty |= size == 0
                with path.open("rb") as stream:
                    digest = file_digest(stream, "sha256").digest()
                number = groups.setdefault(digest, len(groups) + 1)
                detail = f"{size} Б, вариант {number}"
                if (
                    path.suffix.casefold() in (".lua", ".txt", ".xml", ".json")
                    and size <= 8_000_000
                ):
                    lines = path.read_bytes().splitlines(keepends=True)
                    if first is None:
                        first = lines
                    elif first != lines:
                        line = next(
                            (
                                i
                                for i, (a, b) in enumerate(zip(first, lines), 1)
                                if a != b
                            ),
                            min(len(first), len(lines)) + 1,
                        )
                        detail += f", отличие от первого со строки {line}"
            except OSError as exc:
                unreadable = True
                detail = str(exc)
            locations.append(f"{m.label} — {rel} ({detail})")
        if unreadable:
            risk, reason = 30, "Не удалось сравнить все копии"
        elif len(groups) == 1:
            risk, reason = 0, "Файлы идентичны"
        elif empty:
            risk, reason = 65, "Пустая копия рядом с непустой"
        elif "/translate/" in rel or rel == "media/sandbox-options.txt":
            risk, reason = 0, "Общий путь данных. Содержимое различается"
        else:
            risk, reason = assess(
                owners, list(groups), 60 if rel.endswith(".lua") else 35
            )
            if risk > 25:
                reason = "Файлы различаются"
        result.append(
            {
                "type": "file",
                "file": rel,
                "variants": len(groups),
                "risk": risk,
                "reason": reason,
                "locations": locations,
                **owners_record(owners),
            }
        )
    return sorted(result, key=lambda c: -c["risk"])
