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
    edges = []
    for m, rel, caller, line, fn, args, prior in uses:
        edges.append((m.key, rel, caller, line, fn))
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
        c = record("call", caller + " → " + fn, [m], [f"{m.label} — {rel}:{line}"])
        c["locations"].extend(
            f"{v[0].label} — {v[1]}:{v[2]}" for v in variants if v[0].key == m.key
        )
        c.update(
            rule="argument",
            module=rel,
            caller=caller,
            callee=fn,
            binding={
                param: args[i] if i < len(args) else "nil (пропущен)"
                for i, param in enumerate(params)
            },
            condition=next(
                (
                    x.strip()[:180]
                    for x in reversed(prior.splitlines())
                    if x.strip().startswith(("if ", "elseif "))
                ),
                "",
            ),
        )
        c["details"] = [
            note,
            "Аргументы: " + ", ".join(f"{p} ← {v}" for p, v in c["binding"].items()),
        ] + [f"{v[0].mod_id} · {v[1]}:{v[2]} · {fn}" for v in variants]
        r["diagnostics"].append(
            decision(
                c,
                "HIGH" if any("nil" in x for x in messages) else "MEDIUM",
                " · ".join(messages),
            )
        )
    from engines.resolution import providers

    providers(mods, r, edges)
    for c in r["lua"]:
        name = c["function"]
        for caller, targets in graph.items():
            if name in targets:
                c.setdefault("details", []).append(f"Вызов: {caller} → {name}")
    return {"graph": {k: sorted(v) for k, v in graph.items()}, "arity": mismatches}
