"""Static recipe index. Unresolved names are not automatically missing game content."""

import re
from collections import defaultdict

from engines.semantic import decision, record


def parse(body, kind):
    data = defaultdict(list)
    if kind == "craftrecipe":
        for segment, block in re.findall(r"(?is)\b(inputs|outputs)\s*\{(.*?)\}", body):
            for qty, value in re.findall(r"(?i)\bitem\s+([\d.]+)\s+([^\n,{}]+)", block):
                names = re.findall(
                    r"[\w.]+", value.split("mode:")[0].split("flags[")[0]
                )
                if names:
                    data[
                        "result"
                        if segment.lower() == "outputs"
                        else "keep"
                        if "keep" in value.lower()
                        else "input"
                    ].append("/".join(names) + "=" + qty)
        for k, v in re.findall(r"(?im)^\s*(on\w+)\s*=\s*([\w.]+)", body):
            data[k.lower()].append(v)
    else:
        for part in re.split(r"[,\n]", body):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                key, _, v = part.partition(":")
                data[key.strip().lower()].append(v.strip())
            else:
                mode = re.match(r"(?i)^(keep|destroy)\s+", part)
                data[mode[1].lower() if mode else "input"].append(
                    part[mode.end() :] if mode else part
                )
    return {k: " | ".join(sorted(v)) for k, v in data.items()}


def analyze(mods, installed, checkpoint):
    from engines.semantic import changes

    index = defaultdict(list)
    active = {x for m in mods for x in m.item_ids}
    available = {x for m in installed for x in m.item_ids}
    short = {x.split(".")[-1] for x in active}
    funcs = lambda group: {
        ".".join(filter(None, [f.class_name, f.function_name]))
        for m in group
        for f in m.lua_functions
    }
    known = funcs(mods)
    all_functions = funcs(installed)
    external = defaultdict(set)
    checks = []
    total = 0
    tools = set()
    for m in mods:
        for scope, name, rel, line, body, kind in m.recipes:
            checkpoint()
            total += 1
            key = f"{scope}.{name}"
            data = parse(body, kind)
            where = f"{m.label} — {rel}:{line}"
            index[key].append((m, where, data))
            missing = []
            if (
                kind == "recipe"
                and not data.get("result")
                and not data.get("oncreate")
                and data.get("remove", "").lower() != "true"
            ):
                missing.append("Нет Result или OnCreate")
            for k, values in data.items():
                for v in values.split(" | "):
                    if k.startswith("on") and v not in known:
                        if v in all_functions:
                            missing.append("Обработчик в отключённом моде: " + v)
                        else:
                            external["Lua · " + v].add(where)
                    if k not in ("input", "result", "keep", "destroy"):
                        continue
                    if k == "keep":
                        tools.add(v)
                    names = [
                        x.strip()
                        for x in re.split(r"[/;]", v.split("=")[0])
                        if re.fullmatch(r"[\w.]+", x.strip())
                    ]
                    if k == "result" and names:
                        names = [names[0]]
                    if not names or any(
                        x in active or ("." not in x and x in short) for x in names
                    ):
                        continue
                    label = {
                        "result": "Результат",
                        "keep": "Инструмент",
                        "input": "Ингредиент",
                        "destroy": "Расход",
                    }[k]
                    if all(
                        x in available or f"{scope}.{x}" in available for x in names
                    ):
                        missing.append(label + " из отключённого мода: " + v)
                    else:
                        external[label + " · " + v].add(where)
            if missing:
                checks.append(
                    decision(
                        record("recipe", key, [m], [where]),
                        "HIGH",
                        " · ".join(sorted(set(missing))),
                    )
                )
    for key, entries in sorted(index.items()):
        if len(entries) < 2:
            continue
        defs = [d for _, _, d in entries]
        c = record(
            "recipe", key, [m for m, _, _ in entries], [w for _, w, _ in entries]
        )
        diff = changes(defs)
        c["differences"] = diff
        if not diff:
            decision(c, "SAFE", "Рецепты совпадают по разобранным полям")
        elif any(
            d.get("override", "").casefold() == "true"
            or d.get("remove", "").casefold() == "true"
            for d in defs
        ):
            decision(c, "COMPATIBILITY", "Явное изменение рецепта")
        elif "ontest" in diff:
            decision(
                c, "INFO", "Разные условия OnTest. Варианты требуют проверки условий"
            )
        elif len(c["keys"]) == 1:
            decision(
                c,
                "INFO",
                "Одноимённые варианты внутри мода. Сравните результаты и стоимость",
            )
        elif (
            set(diff) & {"keep", "destroy", "result", "oncreate", "oncanperform"}
            and ("input" not in diff or "keep" in diff)
            and ("destroy" not in diff or "result" in diff or "keep" in diff)
        ):
            decision(
                c,
                "MEDIUM",
                "Одинаковое имя, различаются результат, возврат инструментов или обработчик. Возможны варианты крафта",
            )
        else:
            decision(c, "INFO", "Варианты рецепта с общим именем")
        checks.append(c)
    returns = defaultdict(set)
    for m in mods:
        for name, defs in m.declarations.items():
            for rel, line, d in defs:
                for k in ("replaceonuse", "replaceondeplete", "replaceonuseon"):
                    if d.get(k):
                        target = d[k].split("-")[-1]
                        returns[name].add(target)
                        if target not in active and target.split(".")[-1] not in short:
                            if target in available:
                                checks.append(
                                    decision(
                                        record(
                                            "recipe",
                                            "Возврат " + name,
                                            [m],
                                            [f"{m.label} — {rel}:{line}"],
                                        ),
                                        "HIGH",
                                        "Возвращаемый предмет найден только в отключённом моде: "
                                        + target,
                                    )
                                )
                            external["Возврат · " + target].add(
                                f"{m.label} — {rel}:{line}"
                            )
    return checks, {
        "total": total,
        "kept_tools": sorted(tools),
        "returns": {k: sorted(v) for k, v in returns.items()},
        "external": {k: sorted(v) for k, v in sorted(external.items())},
    }
