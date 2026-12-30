import re
from collections import defaultdict
from pathlib import Path

from analyzers.lua_analyzer import analyze_lua
from analyzers.script_analyzer import parse_script
from engines.semantic import lua_key


def index_game(folder, checkpoint):
    idx = {
        "items": set(),
        "symbols": set(),
        "modules": set(),
        "media": set(),
        "errors": [],
    }
    if not folder:
        return idx
    media = Path(folder)
    if media.name.casefold() != "media":
        media = media / "media"
    if not media.is_dir():
        raise ValueError("Укажите папку игры с каталогом media")
    for p in media.rglob("*"):
        checkpoint()
        rel = p.relative_to(media.parent).as_posix().casefold()
        idx["media"].add(rel)
        try:
            if rel.startswith("media/scripts/") and rel.endswith(".txt"):
                idx["items"].update(i[0] for i in parse_script(p)[0])
            elif rel.startswith("media/lua/") and rel.endswith(".lua"):
                idx["modules"].add(lua_key(rel))
                idx["symbols"].update(
                    ".".join(filter(None, [f.class_name, f.function_name]))
                    for f in analyze_lua(p)
                )
        except OSError:
            idx["errors"].append(rel)
    return idx


def classify(r, mods, installed, game, checkpoint):
    idx = index_game(game, checkpoint)
    disabled = [m for m in installed if m not in mods]
    off = {i for m in disabled for i in m.item_ids}
    offsymbols = {
        ".".join(filter(None, [f.class_name, f.function_name]))
        for m in disabled
        for f in m.lua_functions
    }
    offmodules = {lua_key(rel) for m in disabled for rel in m.lua_meta}
    offpaths = {rel for m in disabled for rel in m.media}
    result = defaultdict(list)

    def add(label, hit, offline, dynamic=False):
        status = (
            "Динамическая ссылка"
            if dynamic
            else "Есть в игре"
            if hit
            else "Источник отключён"
            if offline
            else "Не найдено в проверенных источниках"
        )
        result[status].append(label)

    def has(items, k):
        return k in items or "." not in k and "Base." + k in items

    for label in r["craft"]["external"]:
        kind, _, value = label.partition(" · ")
        names = value.split("=")[0].split("/")
        lua = kind == "Lua"
        add(
            label,
            any(has(idx["symbols" if lua else "items"], k) for k in names),
            any(has(offsymbols if lua else off, k) for k in names),
            bool(re.search(r"[\[\]{}$]", value)),
        )
    for c in r["recipes"]:
        if "отключённого" in c["reason"] or "отключённом" in c["reason"]:
            add(c["name"] + " · " + c["reason"], False, True)
    for name in r["references"]["external_calls"]:
        add("Lua · " + name, name in idx["symbols"], name in offsymbols)
    for name in r["references"]["external_requires"]:
        add("require · " + name, name in idx["modules"], name in offmodules)
    for m in mods:
        for path, meta in m.lua_meta.items():
            for n in meta.get("dynamic", []):
                add(f"require · {m.mod_id} · {path}:{n}", False, False, True)
    for label in r["assets"]["external"]:
        kind, _, target = label.partition(" · ")
        paths = [
            root + target + suffix
            for root in (
                ["media/models_x/", "media/models/"]
                if kind == "mesh"
                else ["media/textures/"]
            )
            for suffix in ("", ".fbx", ".png", ".x", ".txt", ".dds")
        ]
        add(
            label,
            any(k in idx["media"] for k in paths),
            any(k in offpaths for k in paths),
            "$" in target,
        )
    return {
        "selected": bool(game),
        "counts": {k: len(v) for k, v in idx.items()},
        "errors": idx["errors"],
        "groups": {k: sorted(set(v)) for k, v in result.items()},
    }
