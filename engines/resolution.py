"""Independent findings tied to a specific call site rather than display text."""

import re
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path

from engines.semantic import decision, lua_key, record


def providers(mods, r, edges):
    pool = defaultdict(list)
    for m in mods:
        for path, meta in m.lua_meta.items():
            pool[lua_key(path)].append((m, path, {x[0] for x in meta["flow"]}))
    lookup = defaultdict(list)
    for key, rel, caller, line, fn in edges:
        lookup[key, rel].append((caller, line, fn))
    for m in mods:
        for rel, meta in m.lua_meta.items():
            for module, n in meta["requires"]:
                variants = [
                    v
                    for v in pool[module]
                    if any(
                        v[1].casefold() == u[1].casefold() and u[0].key != v[0].key
                        for u in pool[module]
                    )
                ]
                if len(variants) < 2:
                    continue
                for caller, line, fn in lookup[m.key, rel]:
                    yes = [o for o, p, fns in variants if fn in fns]
                    no = [o for o, p, fns in variants if fn not in fns]
                    if not yes or not no:
                        continue
                    c = record(
                        "provider",
                        f"{module} → {fn}",
                        [m, *yes, *no],
                        [f"{m.label} — {rel}:{line}"],
                    )
                    c["locations"].extend(f"{o.label} — {p}:1" for o, p, _ in variants)
                    c.update(
                        rule="availability",
                        caller=caller,
                        callee=fn,
                        module=rel,
                        required=module,
                        details=[
                            f"{rel}:{n} · require {module} → {caller} → {fn}",
                            "Определяют: " + ", ".join(o.mod_id for o in yes),
                            "Нет определения: " + ", ".join(o.mod_id for o in no),
                        ],
                    )
                    r["diagnostics"].append(
                        decision(
                            c,
                            "HIGH",
                            "Не все варианты загружаемого модуля содержат вызываемую функцию",
                        )
                    )
    for c in r["files"]:
        if not c["file"].endswith(".lua"):
            continue
        if any(
            c.get("file") and lua_key(c["file"]) == x.get("required")
            for x in r["diagnostics"]
        ):
            decision(
                c, "INFO", "Пути совпадают. Доступность функции проверена отдельно"
            )
    # Distinguish repeated calls by ordinal within the same function, not line.
    seen = Counter()
    for c in r["diagnostics"]:
        if c.get("rule"):
            key = (
                c["keys"][0],
                c["rule"],
                c["module"],
                c["caller"],
                c["callee"],
                c.get("required"),
            )
            c["site"] = seen[key]
            seen[key] += 1


def enrich(mods, r, groups, checkpoint):
    from engines.findings import identity

    order = r["server"]["enabled"] if r["server"] else []
    by_id = Counter(m.mod_id for m in mods)
    names = defaultdict(list)
    for m in mods:
        for scope, name, rel, line, body, kind in m.recipes:
            for part in re.split(r"[,\n]", body):
                part = part.strip()
                result = bool(re.match(r"(?i)^result\s*:", part))
                if ":" in part and not result:
                    continue
                value = re.sub(r"(?i)^(?:result\s*:|keep\s+|destroy\s+)", "", part)
                for x in value.split("=")[0].split("/"):
                    x = x.strip()
                    if not x:
                        continue
                    names[x if "." in x else scope + "." + x].append(
                        ("Создаёт" if result else "Вход")
                        + f" · {name} · {m.mod_id} · {rel}:{line}"
                    )
    allrows = [c for g in groups for c in r[g]]
    cache = {}
    for c in allrows:
        checkpoint()
        details = c.setdefault("details", [])
        if c.get("item"):
            weights = c.get("differences", {}).get("weight", [])
            try:
                values = [float(v) for v in weights]
                if values and min(values) > 0:
                    c["weight_ratio"] = round(max(values) / min(values), 3)
                    details.append(
                        f"Отношение максимального веса к минимальному: {c['weight_ratio']:g}×"
                    )
            except (TypeError, ValueError):
                pass
            details.extend(sorted(set(names[c["item"]])))
        if c.get("type") == "structure":
            for m in mods:
                if m.key not in c["keys"]:
                    continue
                for rel, line, msg in m.structure:
                    if rel == c["name"] and "вне блока" in msg:
                        p = m.media.get(rel.lower())
                        if p:
                            try:
                                lines = p.read_text(
                                    encoding="utf-8-sig", errors="replace"
                                ).splitlines()
                                boundary = next(
                                    (
                                        i
                                        for i in range(line - 1, 0, -1)
                                        if "}" in lines[i - 1]
                                    ),
                                    None,
                                )
                                if boundary:
                                    details.insert(
                                        0,
                                        f"Проверить границу блока на строке {boundary} перед объявлением {line}",
                                    )
                            except OSError:
                                pass
                        break
        if c.get("type") == "file" and any("различия: UV" in d for d in details):
            c["reason"] = "Визуальное отличие UV. Проверить текстуру в игре"
        if c.get("type") == "lua" and c.get("linked_calls"):
            decision(
                c, "INFO", "Пересечение реализаций. Ошибка вызова показана отдельно"
            )
            c["category"] = "INFO"
        ids = list(dict.fromkeys(k[1] for k in c.get("keys", [])))
        if len(ids) > 1:
            if all(order.count(k) == 1 and by_id[k] == 1 for k in ids):
                c["order_hint"] = (
                    "Порядок INI: "
                    + " → ".join(sorted(ids, key=order.index))
                    + ". Фактический выбор загрузчика не подтверждён."
                )
            else:
                c["order_hint"] = (
                    "Порядок неизвестен. Сравните запуск с разной очередностью."
                )
            details.insert(0, c["order_hint"])
        if c.get("rule") == "availability":
            details.append(
                "При выборе поставщика без функции вызов может завершиться ошибкой. При выборе полной копии этот риск ниже."
            )
        if c.get("rule"):
            c["links"] = [
                x["uid"]
                for x in allrows
                if x is not c
                and (
                    (
                        x.get("rule")
                        and c["keys"][0] == x["keys"][0]
                        and x.get("module") == c["module"]
                        and x.get("caller") == c["caller"]
                        and x.get("callee") == c["callee"]
                        and x.get("site") == c.get("site")
                    )
                    or (
                        x.get("type") == "file"
                        and lua_key(x["file"]) == c.get("required")
                    )
                    or (
                        x.get("type") == "lua"
                        and (
                            identity(x) == c["caller"]
                            or (
                                x["function"] == c["callee"]
                                and c["caller"].startswith(x["class"] + ".")
                            )
                        )
                    )
                )
            ]
            if c["links"]:
                details.append(
                    "Связанные записи: "
                    + ", ".join(identity(x) for x in allrows if x["uid"] in c["links"])
                )
        c["static_status"] = c["status"]
        c["reachability"] = (
            "Условная ветка"
            if c.get("condition")
            else "Не установлена"
            if c.get("rule")
            else "Не применимо"
        )
        c["runtime"] = (
            "Есть совпадение в журнале"
            if c.get("evidence") or c.get("type") == "log"
            else "Не проверено в игре"
        )
        if c.get("condition"):
            details.append("Ближайшее условие (эвристика): " + c["condition"])
        if c.get("rule") or c.get("evidence"):
            details.append(c["reachability"] + " · " + c["runtime"])
        fingerprints = []
        for path in c.get("sources", []):
            if path not in cache:
                try:
                    from hashlib import file_digest

                    with Path(path).open("rb") as stream:
                        cache[path] = file_digest(stream, "sha256").hexdigest()
                except OSError:
                    cache[path] = "?"
            fingerprints.append(cache[path])
        c["source_hashes"] = {p: cache[p] for p in c.get("sources", [])}
        c["revision"] = sha256(
            repr(
                (
                    c["status"],
                    sorted(fingerprints),
                    c.get("binding"),
                    bool(c.get("evidence")),
                )
            ).encode()
        ).hexdigest()[:16]
        c["ignore_key"] = c["uid"] + "-" + c["revision"]
    for m in mods:
        for path in m.lua_files:
            checkpoint()
            if str(path) not in cache:
                try:
                    from hashlib import file_digest

                    with path.open("rb") as stream:
                        cache[str(path)] = file_digest(stream, "sha256").hexdigest()
                except OSError:
                    continue
    r["indexed_files"] = {k: v for k, v in cache.items() if v != "?"}
