import re
from collections import defaultdict
from pathlib import Path

from engines.semantic import decision, record

FRAME = re.compile(
    r"([\w.-]+\.lua)\s*(?::|(?:-\s*)?line\s*[#:]?)\s*(\d{1,9})", re.IGNORECASE
)
ERROR = re.compile(
    r"\b(?:error|exception|RuntimeException|LuaException)\b|attempt to |stack traceback|Object tried to call nil",
    re.IGNORECASE,
)
MISSING = re.compile(
    r"""(?:attempt to call (?:global|method|field|function)|undefined function|nil value in)\s+['"]?([\w.]+)""",
    re.IGNORECASE,
)


def analyze_console(path, mods, checks, checkpoint):
    # Keep evidence as file and line numbers. Do not copy raw player logs.
    lookup = defaultdict(list)
    for m in mods:
        for rel in m.lua_meta:
            lookup[Path(rel).name.casefold()].append((m, rel))
    errors = {}
    until = 0
    missing = ""
    count = 0
    with Path(path).open(encoding="utf-8-sig", errors="replace") as stream:
        for i, line in enumerate(stream, 1):
            if i % 500 == 0:
                checkpoint()
            if ERROR.search(line):
                count += 1
                until = i + 12
                match = MISSING.search(line)
                if match or "stack traceback" not in line.lower():
                    missing = match[1] if match else ""
                if missing:
                    errors.setdefault(("", 0, missing), []).append(i)
            if i > until:
                continue
            for match in FRAME.finditer(line):
                errors.setdefault(
                    (match[1].casefold(), int(match[2]), missing), []
                ).append(i)
    results = []
    for (name, num, fn), lines in errors.items():
        candidates = lookup.get(name, [])
        reason = "Строка стека в журнале. Причина требует проверки"
        if len(candidates) > 1:
            reason = "Имя файла неоднозначно. Возможны несколько источников"
        if fn and not name:
            reason = "Журнал сообщает об отсутствующей функции"
            if any(k[2] == fn and k[0] for k in errors):
                continue
        label = (f"{name}:{num} " if name else "") + fn
        c = record(
            "log",
            label,
            [m for m, _ in candidates],
            [f"{Path(path).name}:{i}" for i in lines[:10]]
            + [f"{m.label} — {rel}:{num}" for m, rel in candidates],
        )
        c["occurrences"] = len(lines)
        matched = False
        if len(candidates) == 1:
            m, rel = candidates[0]
            needle = f"{m.label} — {rel}:{num}"
            for check in checks:
                if needle in check.get("locations", []) or (
                    fn
                    and check.get("function") == fn
                    and m.key in check.get("keys", [])
                ):
                    check.setdefault("evidence", []).extend(
                        c["locations"][: min(len(lines), 10)]
                    )
                    if not check.get("risk", 0) and check.get("status") in (
                        "SAFE",
                        "INFO",
                        "COMPATIBILITY",
                    ):
                        decision(
                            check,
                            "HIGH" if fn else "MEDIUM",
                            "Есть запись в журнале. " + check["reason"],
                        )
                    matched = True
        if not matched:
            results.append(
                decision(
                    c, "HIGH" if fn else "MEDIUM" if candidates else "INFO", reason
                )
            )
    return results, {"file": Path(path).name, "markers": count, "entries": len(errors)}
