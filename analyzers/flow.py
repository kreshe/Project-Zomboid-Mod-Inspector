import re
from collections import defaultdict

from engines.semantic import decision, record

CALL = re.compile(r"(?<![\w.:])([A-Za-z_]\w*)\s*\(((?:[^()\n]|\([^()\n]*\))*)\)")


def analyze(mods, r):
    defs = defaultdict(list)
    uses = []
    graph = defaultdict(set)
    for m in mods:
        for rel, meta in m.lua_meta.items():
            for name, line, params, text in meta["flow"]:
                defs[name].append((m, rel, line, params, text))
                for match in CALL.finditer(text):
                    fn = match[1]
                    if fn in meta["locals"] or re.search(
                        r"\bfunction\s*$",
                        text[max(0, match.start() - 20) : match.start()],
                    ):
                        continue
                    args = (
                        [x.strip() for x in match[2].split(",")]
                        if match[2].strip()
                        else []
                    )
                    uses.append(
                        (
                            m,
                            rel,
                            name,
                            line + text.count("\n", 0, match.start()),
                            fn,
                            args,
                            text[: match.start()],
                        )
                    )
    mismatches = []
    for m, rel, caller, line, fn, args, prior in uses:
        if fn not in defs:
            continue
        graph[caller].add(fn)
        variants = defs[fn]
        if len({v[3] for v in variants}) != 1:
            continue
        params = variants[0][3]
        if "..." in params or any(not re.fullmatch(r"\w+", v) for v in params):
            continue
        messages = []
        for i, param in enumerate(params):
            arg = args[i] if i < len(args) else "nil"
            pat = r"\b" + re.escape(param)
            if arg == "nil" and all(
                re.match(
                    r"\s*(?:local\s+\w+\s*=\s*|if\s+|return\s+)?" + pat + r"\s*[.:]",
                    v[4],
                )
                for v in variants
            ):
                messages.append(
                    f"{param}: передан nil либо пропущен аргумент перед доступом к полю"
                )
            if (
                re.fullmatch(r"\w+", arg)
                and all(
                    re.search(pat + r"\s*:\s*get\s*\(\s*0\s*\)", v[4]) for v in variants
                )
                and re.search(r"\b" + re.escape(arg) + r":getCategory\s*\(", prior)
            ):
                messages.append(
                    f"{arg} используется как предмет, но {param}:get(0) ожидает коллекцию"
                )
            if re.fullmatch(r"true|false|-?\d+(?:\.\d+)?", arg) and all(
                re.search(pat + r":\w+\(", v[4]) for v in variants
            ):
                messages.append(
                    f"{param}: вызов метода у вероятного числа или булева значения"
                )
        if len(args) != len(params):
            mismatches.append(
                f"{m.mod_id} · {rel}:{line} · {caller} → {fn} · передано {len(args)}, объявлено {len(params)}"
            )
        if not messages:
            continue
        note = f"{m.mod_id} · {rel}:{line} · {caller} → {fn} · " + "; ".join(messages)
        existing = next(
            (
                x
                for x in r["files"]
                if any(fn in s for s in x.get("details", []))
                and x["file"].endswith(".lua")
            ),
            None,
        )
        if existing:
            existing.setdefault("details", []).append(note)
        else:
            c = record("call", caller + " → " + fn, [m], [f"{m.label} — {rel}:{line}"])
            r["diagnostics"].append(decision(c, "HIGH", note))
    for c in r["lua"]:
        name = c["function"]
        for caller, targets in graph.items():
            if name in targets:
                c.setdefault("details", []).append(f"Вызов: {caller} → {name}")
    return {"graph": {k: sorted(v) for k, v in graph.items()}, "arity": mismatches}
