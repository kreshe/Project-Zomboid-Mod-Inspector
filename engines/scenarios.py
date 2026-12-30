from itertools import combinations


def isolate(mods, r, groups, checkpoint, limit):
    from core.engine import ModChecker

    indexed = {m.key: m for m in mods}
    candidates = set()
    targets = []
    truncated = False
    for group in groups:
        for c in r[group]:
            if not c["risk"] or group in ("missing", "order", "log"):
                continue
            owners = tuple(k for k in c.get("keys", []) if k in indexed)
            if not owners:
                continue
            targets.append(c)
            for key in owners:
                candidates.add((key,))
            for pair in combinations(sorted(owners), 2):
                if len(candidates) > max(128, limit * 8):
                    truncated = True
                    break
                candidates.add(pair)
            candidates.add(tuple(sorted(owners)))

    def closure(combo):
        result = set(combo)
        while True:
            deps = {d for key in result for d in indexed[key].dependencies}
            extra = {m.key for m in mods if m.mod_id in deps}
            if extra <= result:
                return tuple(sorted(result))
            result.update(extra)

    candidates.update(closure(s) for s in list(candidates))
    trials = sorted(candidates, key=lambda x: (len(x), x))

    def names(trial):
        return [indexed[k].mod_id for k in trial]

    checked = []
    for trial in trials[: max(0, limit)]:
        checkpoint()
        subset = [m for m in mods if m.key in trial]
        probe = ModChecker(subset).run(checkpoint, probe=True)
        hits = {x["uid"] for g in groups for x in probe[g] if x["risk"]}
        for c in targets:
            if c["uid"] in hits and "minimal" not in c:
                c["minimal"] = names(trial)
                c["with_dependencies"] = names(closure(trial))
                c["details"].append(
                    "Минимум среди проверенных: " + " + ".join(c["minimal"])
                )
                if c["minimal"] != c["with_dependencies"]:
                    c["details"].append(
                        "С зависимостями: " + " + ".join(c["with_dependencies"])
                    )
        checked.append({"mods": names(trial), "hits": sorted(hits)})
    for c in targets:
        if "minimal" not in c:
            c["details"].append("Меньший набор не установлен. См. границы проверки.")
    return {
        "truncated": truncated,
        "limit": limit,
        "checked": checked,
        "skipped": [names(t) for t in trials[max(0, limit) :]],
        "note": ("Список пар ограничен. " if truncated else "")
        + "Проверяются владельцы замечаний, их пары, полные группы и наборы с зависимостями. Остальные сочетания и перестановки не проверены.",
    }
