import json
from hashlib import sha256
from pathlib import Path

from engines.conflict_engine import check_lua_conflicts
from engines.semantic import inspect_calls


def identity(c):
    return (
        c.get("name")
        or c.get("file")
        or c.get("item")
        or c.get("dependency")
        or c.get("id")
        or ".".join(filter(None, [c.get("class"), c.get("function")]))
        or c.get("reason", "")
    )


def signature(c):
    if c.get("anchor"):
        return c["anchor"]
    owners = c.get("keys") or [c.get("key", [])]
    fields = [c.get("type"), identity(c), sorted(tuple(k[:2]) for k in owners)]
    if c.get("type") in ("file", "lua", "model"):
        fields = fields[:2]
    if c.get("rule"):
        fields = [
            c["rule"],
            owners[0][:2],
            c.get("module"),
            c.get("caller"),
            c.get("callee"),
            c.get("site", 0),
        ]
    elif c.get("type") in ("recipe", "callback", "log"):
        import re

        fields.append([re.sub(r":\d+$", "", s) for s in c.get("locations", [])[:1]])
    return sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()[:24]


def decorate(mods, r, groups):
    isolated = {}
    paths = {}
    for m in mods:
        for rel, p in m.media.items():
            paths[m.key, rel] = str(p)
        for path in m.lua_files + m.script_files:
            root = m.path if path.is_relative_to(m.path) else m.path.parent / "common"
            paths[m.key, path.relative_to(root).as_posix().casefold()] = str(path)
        isolated[m.key] = inspect_calls([m], check_lua_conflicts([m]))[0]
    for group in groups:
        for c in r[group]:
            c["uid"] = signature(c)
            owners = c.get("keys") or [c.get("key", ())]
            solo = [
                m.mod_id
                for m in mods
                if m.key in owners
                and any(
                    x.get("caller") == identity(c) and x.get("caller")
                    for x in isolated[m.key]
                )
            ]
            if c.get("rule") in ("argument", "receiver"):
                solo = (
                    [owners[0][1]]
                    if any(
                        x.get("name") == c.get("name")
                        for x in isolated.get(owners[0], [])
                    )
                    else []
                )
            if solo:
                c["isolated_mods"] = solo
                c["details"] = c.get("details", []) + [
                    "Воспроизводится при статической проверке отдельно: "
                    + ", ".join(solo)
                ]
            c["scope"] = (
                "Отдельный мод" if solo or len(owners) == 1 else "Совместная проверка"
            )
            kind = c.get("type", "")
            diff = set(c.get("differences", {}))
            if c["status"] in ("SAFE", "COMPATIBILITY"):
                cat = c["status"]
            elif group == "recipes":
                cat = "RECIPE"
            elif group == "log":
                cat = "LOG"
            elif group in ("missing", "order", "duplicates"):
                cat = "DEPENDENCY"
            elif kind in ("call", "callback", "require") or (solo and group != "lua"):
                cat = "LUA ERROR"
            elif (
                kind in ("model", "resource")
                or c.get("file", "").endswith((".fbx", ".png"))
                or diff
                and diff
                <= {
                    "icon",
                    "displaycategory",
                    "displayname",
                    "tooltip",
                    "staticmodel",
                    "worldstaticmodel",
                }
            ):
                cat = "VISUAL"
            elif "weight" in diff and diff <= {"weight", "displaycategory", "icon"}:
                cat = "BALANCE"
            elif c["status"] == "INFO":
                cat = "INFO"
            elif len(owners) == 1:
                cat = "INTERNAL ERROR"
            else:
                cat = "MOD CONFLICT"
            c["category"] = cat
            c["confidence"] = (
                "Совпадение с журналом"
                if c.get("evidence") or group == "log"
                else "Подтверждено анализом"
                if c["status"] in ("CRITICAL", "SAFE")
                or group in ("structure", "internal", "duplicates")
                else "Вероятная проблема"
                if c["risk"]
                else "Требуется проверка"
            )
            c["sources"] = []
            for loc in c.get("locations", []):
                if " — " not in loc:
                    continue
                label, tail = loc.split(" — ", 1)
                rel = tail.split(":")[0].split(" (")[0]
                for key in owners:
                    if not key or f"[{key[1]} · {key[0]}]" not in label:
                        continue
                    file = paths.get((key, rel.casefold()))
                    if not file and rel == "mod.info":
                        file = str(Path(key[2]) / "mod.info")
                    if file and file not in c["sources"]:
                        c["sources"].append(file)
            if c["status"] == "CRITICAL":
                c["advice"] = (
                    "Проверьте получатель метода и порядок аргументов. Воспроизведите ветку на тестовом сохранении."
                )
            elif group == "structure":
                c["advice"] = (
                    "Сверьте границы блоков и журнал загрузки. Не меняйте скобки автоматически."
                )
            elif cat == "VISUAL":
                c["advice"] = (
                    "Сравните ресурсы в выбранном профиле и внешний вид в игре."
                )
            elif cat == "RECIPE":
                c["advice"] = (
                    "Сравните входы, результат, обработчик и возврат инструментов."
                )
            elif c["risk"]:
                c["advice"] = (
                    "Проверьте определения отдельно и вместе, затем сопоставьте со свежим журналом."
                )
