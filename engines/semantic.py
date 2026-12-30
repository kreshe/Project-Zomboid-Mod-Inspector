import re
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET

from analyzers.script_analyzer import fields


def decision(c, status, reason):
    c.update(
        status=status,
        reason=reason,
        risk={"CRITICAL": 95, "HIGH": 70, "MEDIUM": 40}.get(status, 0),
    )
    return c


def changes(defs):
    return {
        k: [d.get(k) for d in defs]
        for k in sorted(set().union(*defs))
        if len({d.get(k) for d in defs}) > 1
    }


def compare_fields(c, defs):
    diff = changes(defs)
    c["differences"] = diff
    if not diff:
        return decision(
            c,
            "SAFE",
            "Значения полей совпадают после исключения комментариев и отступов",
        )
    if any(d.get("override", "").lower() == "true" for d in defs):
        return decision(
            c,
            "COMPATIBILITY",
            "Есть явный Override. Проверьте порядок и итоговые эффекты",
        )
    if set(diff) <= {"displaycategory", "displayname", "tooltip", "icon"}:
        return decision(c, "INFO", "Различия только в отображении")
    high = {
        "type",
        "oneat",
        "oncreate",
        "canstorewater",
        "replaceonuse",
        "otherhandrequire",
        "iscookable",
        "$raw",
    }
    return decision(
        c,
        "HIGH" if high.intersection(diff) else "MEDIUM",
        "Отличаются поля: " + ", ".join(diff),
    )


def record(kind, name, mods, locations):
    owners = {m.key: m.label for m in mods}
    return {
        "type": kind,
        "name": name,
        "mods": list(owners.values()),
        "keys": list(owners),
        "locations": locations,
    }


def lua_key(rel):
    return re.sub(
        r"^media/lua/(?:shared/|server/|client/)?", "", rel.casefold()
    ).removesuffix(".lua")


def lua_evidence(c, entries):
    if c["risk"] == 0:
        return decision(c, "SAFE", "Текст определений совпадает")
    if all(f.events for _, f in entries):
        c["details"] = [
            f"{m.mod_id}: Events.{event}.Add" for m, f in entries for event in f.events
        ]
        return decision(
            c,
            "INFO",
            "Функции переданы обработчикам событий по ссылке. Глобальное имя остаётся общим",
        )
    for m, f in entries:
        requires = {
            v for v, _ in m.lua_meta.get(f.relative_file, {}).get("requires", [])
        }
        for other, g in entries:
            if other.key == m.key:
                continue
            if (
                len({x.key for x, _ in entries}) == 2
                and lua_key(g.relative_file) in requires
                and other.mod_id in m.dependencies
            ):
                msg = "пустая замена" if f.empty else "переопределение"
                return decision(
                    c,
                    "COMPATIBILITY",
                    f"{m.mod_id}: {msg} после require файла зависимости {other.mod_id}. Проверить результат",
                )
    if any(f.empty for _, f in entries):
        return decision(
            c, "HIGH", "Есть пустая реализация наряду с другим определением"
        )
    if any(
        other.mod_id in f.checks
        for m, f in entries
        for other, _ in entries
        if m.key != other.key
    ):
        return decision(
            c,
            "MEDIUM",
            "Внутри функции есть проверка другого мода, но реализация заменяется",
        )
    if c["risk"] >= 90:
        return decision(
            c, "HIGH", "Разные реализации важного метода. Факт сбоя не установлен"
        )
    return c


def inspect_calls(mods, lua):
    methods = defaultdict(list)
    known = set()
    available = set()
    providers = defaultdict(list)
    for m in mods:
        for rel in m.lua_meta:
            available.add(lua_key(rel))
        for f in m.lua_functions:
            methods[f.class_name, f.function_name].append(f)
            known.add(".".join(filter(None, [f.class_name, f.function_name])))
            providers[lua_key(f.relative_file)].append(f)
    by_target = {(c["class"], c["function"]): c for c in lua}
    issues = []
    for m in mods:
        for caller in m.lua_functions:
            for obj, sep, fn, args, line in caller.calls:
                owner = caller.class_name if obj == "self" else obj
                options = methods.get((owner, fn), [])
                if not owner or not options or not caller.colon and obj == "self":
                    continue
                if any("..." in f.params for f in options):
                    continue
                argc = len(args.split(",")) if args else 0
                if (
                    sep == "."
                    and all(f.colon for f in options)
                    and args.split(",")[0].strip() not in ("self", obj)
                    and all(argc == len(f.params) for f in options)
                ):
                    critical = all(
                        any(
                            a.strip() == "nil"
                            and i > 0
                            and i <= len(f.params)
                            and f.params[i - 1] in f.checks_for_nil
                            for i, a in enumerate(args.split(","))
                        )
                        for f in options
                    )
                    message = f"{obj}.{fn} вызван через точку без явного получателя. Объявление через : сдвигает аргументы"
                elif sep == ":" and all(
                    not f.colon
                    and f.params
                    and f.params[0] != "self"
                    and argc == len(f.params)
                    for f in options
                ):
                    critical = False
                    message = f"Вызов {obj}:{fn} добавляет аргумент к функции, объявленной через точку"
                else:
                    continue
                parent = by_target.get((caller.class_name, caller.function_name))
                qualified = ".".join(
                    filter(None, [caller.class_name, caller.function_name])
                )
                c = record("call", qualified + " → " + fn, [m], [])
                issues.append(c)
                if parent:
                    parent.setdefault("linked_calls", []).append(c["name"])
                    parent.setdefault("details", []).append(
                        f"Отдельная проверка вызова: {c['name']}"
                    )
                values = ([obj] if sep == ":" else []) + (
                    [v.strip() for v in args.split(",")] if args else []
                )
                formals = (["self"] if options[0].colon else []) + list(
                    options[0].params
                )
                c.update(
                    rule="receiver",
                    module=caller.relative_file,
                    caller=qualified,
                    callee=fn,
                    binding={
                        param: values[i] if i < len(values) else "nil (пропущен)"
                        for i, param in enumerate(formals)
                    },
                )
                c["details"] = [
                    "Аргументы: "
                    + ", ".join(f"{k} ← {v}" for k, v in c["binding"].items())
                ]
                for n, first, _, text in m.lua_meta.get(caller.relative_file, {}).get(
                    "flow", []
                ):
                    if n == qualified and first == caller.line:
                        guards = [
                            x.strip()
                            for x in text.splitlines()[: line - first]
                            if x.strip().startswith(("if ", "elseif "))
                        ]
                        if guards:
                            c["condition"] = guards[-1][:220]
                c.setdefault("details", []).append(
                    f"{m.mod_id} · {caller.relative_file}:{line} — {message}"
                )
                c["locations"].append(f"{m.label} — {caller.relative_file}:{line}")
                if c.get("status") != "CRITICAL":
                    decision(
                        c,
                        "CRITICAL" if critical else "HIGH",
                        message
                        + (
                            ". В метод передаётся nil вместо объекта"
                            if critical
                            else ". Проверьте сигнатуру"
                        ),
                    )
        for rel, meta in m.lua_meta.items():
            for callback, num in meta["events"]:
                if (
                    callback not in known
                    and callback.split(".")[0] not in meta["locals"]
                ):
                    issues.append(
                        decision(
                            record(
                                "callback", callback, [m], [f"{m.label} — {rel}:{num}"]
                            ),
                            "INFO",
                            "Обработчик не найден в выбранных модах. Возможны API игры и динамические определения",
                        )
                    )
            for target, num in meta["requires"]:
                if target not in available and any(
                    mid.casefold() == target.split("/")[0] for mid in m.dependencies
                ):
                    issues.append(
                        decision(
                            record(
                                "require", target, [m], [f"{m.label} — {rel}:{num}"]
                            ),
                            "MEDIUM",
                            "Модуль зависимости не найден среди выбранных Lua",
                        )
                    )
    return issues, providers


def registries(mods, files):
    for c in files:
        rel = c["file"]
        if rel not in ("media/fileguidtable.xml", "media/perks.txt"):
            continue
        mapping = defaultdict(set)
        reverse = defaultdict(set)
        try:
            for m in mods:
                if rel not in m.media:
                    continue
                path = m.media[rel]
                if rel.endswith(".xml"):
                    root = ET.parse(path)
                    rows = [
                        (
                            el.findtext("path", "").strip().casefold(),
                            el.findtext("guid", "").strip().casefold(),
                        )
                        for el in root.findall(".//files")
                    ]
                else:
                    text = re.sub(
                        r"//[^\n]*|/\*.*?\*/",
                        "",
                        path.read_text(encoding="utf-8-sig", errors="replace"),
                        flags=re.DOTALL,
                    )
                    rows = [
                        (k, str(sorted(fields(body, body).items())))
                        for k, body in re.findall(
                            r"\bperk\s+([\w.-]+)\s*\{([^}]*)\}", text
                        )
                    ]
                if not rows or any(not k or not v for k, v in rows):
                    raise ValueError("пустая запись")
                for k, v in rows:
                    mapping[k].add(v)
                    if rel.endswith(".xml"):
                        reverse[v].add(k)
            bad = [
                k
                for table in (mapping, reverse)
                for k, v in table.items()
                if len(v) > 1
            ]
            c["details"] = bad or sorted(mapping)
            if bad:
                decision(c, "HIGH", "Несовместимые привязки одного ключа")
            else:
                decision(
                    c,
                    "SAFE",
                    f"Проверено ключей: {len(mapping)}. Пересечений с разными значениями нет",
                )
        except (OSError, ValueError, ET.ParseError) as exc:
            decision(c, "MEDIUM", f"Неполная проверка: {exc}")


def resources(mods, files, providers):
    models = defaultdict(list)
    refs = defaultdict(list)
    for m in mods:
        for name, defs in m.models.items():
            for rel, line, data in defs:
                place = f"{m.label} — {rel}:{line}"
                models[name].append((m, place, data))
                for field in ("mesh", "texture"):
                    if field in data:
                        key = data[field].replace("\\", "/").strip('"').lower()
                        refs[field, Path(key).with_suffix("").as_posix()].append(
                            f"{name} · {place} · текстура {data.get('texture', '—')} · материал {data.get('material', data.get('shader', 'не задан'))}"
                        )
    checks = []
    for name, entries in sorted(models.items()):
        if len(entries) > 1:
            c = record("model", name, [v[0] for v in entries], [v[1] for v in entries])
            checks.append(compare_fields(c, [v[2] for v in entries]))
    for c in files:
        rel = c["file"]
        for prefix, kind in [
            ("media/models_x/", "mesh"),
            ("media/models/", "mesh"),
            ("media/textures/", "texture"),
        ]:
            if rel.startswith(prefix):
                key = Path(rel[len(prefix) :]).with_suffix("").as_posix()
                targets = refs.get((kind, key), [])
                if targets:
                    c["details"] = targets
                    if c["risk"]:
                        decision(
                            c,
                            "MEDIUM",
                            "Ресурс различается. Указаны модели, которые его используют",
                        )
        if not rel.endswith(".lua"):
            continue
        key = lua_key(rel)
        names = {f.function_name for f in providers[key]}
        for m in mods:
            for path, meta in m.lua_meta.items():
                for required, line in meta["requires"]:
                    if required != key:
                        continue
                    used = sorted(names & meta["invoked"])
                    c.setdefault("details", []).append(
                        f"{m.mod_id} · {path}:{line} · require {key} · вызовы: "
                        + (", ".join(used) or "не установлены")
                    )
                    if (
                        lua_key(path) == key
                        and any(
                            dep in [k[1] for k in c["keys"]] for dep in m.dependencies
                        )
                        and c["risk"]
                    ):
                        decision(
                            c,
                            "COMPATIBILITY",
                            "Замена файла зависимости с require того же пути. Проверьте порядок",
                        )
    return checks


def unresolved(mods):
    # External game and dynamic names are not evidence of a broken mod.
    available = {lua_key(rel) for m in mods for rel in m.lua_meta}
    known = {f.function_name for m in mods for f in m.lua_functions if not f.class_name}
    builtins = {
        "if",
        "while",
        "for",
        "return",
        "function",
        "not",
        "and",
        "or",
        "elseif",
        "until",
        "in",
        "assert",
        "error",
        "require",
        "dofile",
        "loadfile",
        "loadstring",
        "ipairs",
        "pairs",
        "next",
        "type",
        "tonumber",
        "tostring",
        "print",
        "select",
        "unpack",
        "pcall",
        "xpcall",
        "rawget",
        "rawset",
        "rawequal",
        "setmetatable",
        "getmetatable",
        "collectgarbage",
        "getfenv",
        "setfenv",
    }
    modules = defaultdict(list)
    calls = defaultdict(list)
    for m in mods:
        for rel, meta in m.lua_meta.items():
            for target, line in meta["requires"]:
                if target not in available:
                    modules[target].append(f"{m.mod_id} · {rel}:{line}")
            for name in sorted(meta["invoked"] - known - meta["locals"] - builtins):
                calls[name].append(f"{m.mod_id} · {rel}")
    return {"external_requires": dict(modules), "external_calls": dict(calls)}
