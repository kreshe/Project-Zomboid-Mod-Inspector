from collections import defaultdict

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidgetItem, QTreeWidgetItem

from core.engine import GROUPS


class Number(QTableWidgetItem):
    def __init__(self, n, risk=False):
        icon = "🔴" if n >= 90 else "🟠" if n >= 60 else "🟡" if n >= 30 else "🟢"
        super().__init__(f"{icon} {n}" if risk else str(n))
        self.setData(Qt.UserRole, n)
        self.setTextAlignment(Qt.AlignCenter)

    def __lt__(self, other):
        return self.data(Qt.UserRole) < other.data(Qt.UserRole)


def summary(r):
    s = r["server"]
    lines = [
        "PROJECT ZOMBOID MOD INSPECTOR",
        "===========================",
        "Профиль: " + (r["profile"] or "все установленные моды"),
        f"Рецептов: {r['craft']['total']} · Группы одинаковых ресурсов: {len(r['assets']['aliases'])}",
        f"К проверке: {r['actionable']}   ·   Справочно: {sum(r['counts'].values()) - r['actionable']}",
        "   ".join(
            f"{key} {r['counts'].get(key, 0)}"
            for key in ("CRITICAL", "HIGH", "MEDIUM", "COMPATIBILITY", "SAFE", "INFO")
        ),
        f"Модели: {len(r['models'])} · Неопределённый модуль: {len(r['uncertain'])}",
        f"Журнал: {r['console']['file']} · Маркеров ошибок: {r['console']['markers']}"
        if r["console"]
        else "Журнал не выбран (⋯ → Выбрать console.txt)",
        f"Mods: {r['active']} / {r['installed']}",
        f"Совпадения Lua: {len(r['lua'])}",
        f"Совпадения предметов: {len(r['items'])}",
        f"Missing dependencies: {len(r['missing'])}",
        f"ID предметов по модам: {r['indexed_items']} · Повторы внутри модов: {len(r['internal'])}",
        f"Структура скриптов: {len(r['structure'])} · Общие пути: {len(r['files'])}",
        "Нулевой риск — справочная запись. Раскройте строку в Conflicts для подробностей.",
        f"Повторы Mod ID: {len(r['duplicates'])}",
        f"Load order: {len(r['order'])}"
        if s
        else "Load order: не проверен (выберите INI через ⋯)",
    ]
    if s:
        lines.append(f"Неактивных модов: {len(s['unused_mods'])}")
        for key, label in (
            ("missing_mods", "Не установлены"),
            ("missing_workshop", "Нет в Workshop на диске"),
            ("unlisted_workshop", "Отсутствуют в WorkshopItems"),
            ("repeated", "Повтор в Mods"),
        ):
            if s[key]:
                lines.append(label + ": " + ", ".join(s[key]))
    if not r["installed"]:
        lines.append("Моды не найдены. Проверьте папку 108600 и выбранную версию игры.")
    if r["warnings"]:
        lines.extend(["Сообщения сканера:", *r["warnings"]])
    return "\n".join(lines)


def rows(mods, r):
    stats = defaultdict(lambda: [0, 0])
    for key in GROUPS:
        for problem in r[key]:
            for owner in problem["keys"] if "keys" in problem else [problem["key"]]:
                if (
                    problem.get("isolated_mods")
                    and owner[1] not in problem["isolated_mods"]
                ):
                    continue
                state = stats[owner]
                state[0] = max(state[0], problem.get("risk", 0))
                state[1] += int(problem.get("risk", 1) > 0)
    active = set(r["server"]["enabled"]) if r["server"] else None
    for i, m in enumerate(mods):
        name = QTableWidgetItem(m.name)
        name.setData(Qt.UserRole, m)
        name.setToolTip(str(m.path))
        risk, count = stats[m.key]
        cells = [
            name,
            QTableWidgetItem(m.mod_id),
            QTableWidgetItem(m.workshop_id),
            Number(risk, True),
            Number(count),
        ]
        if active is not None and m.mod_id not in active:
            for cell in cells:
                cell.setForeground(Qt.gray)
                cell.setToolTip("Не активен в выбранном INI")
        yield i, cells


COLORS = {
    "CRITICAL": "#ff7777",
    "HIGH": "#ffae60",
    "MEDIUM": "#ffdb68",
    "COMPATIBILITY": "#79b3ff",
    "SAFE": "#74dc9b",
    "INFO": "#b9bdc8",
}


def nodes(r):
    labels = {
        "items": "ITEM",
        "structure": "SCRIPT",
        "internal": "REPEAT",
        "files": "FILE",
        "models": "MODEL",
        "duplicates": "Mod ID",
        "missing": "Require",
        "order": "Order",
        "log": "LOG",
    }
    entries = [(g, c) for g in GROUPS for c in r[g]]
    for group, c in sorted(entries, key=lambda pair: -pair[1]["risk"]):
        label = labels.get(group, c.get("type", "").upper())
        obj = (
            c.get("file")
            or c.get("name")
            or c.get("item")
            or c.get("id")
            or c.get("dependency")
        )
        if group == "lua":
            label = "LUA" if c["class"] else "GLOBAL"
            obj = (c["class"] + ":" if c["class"] else "") + c["function"]
        status = c["status"]
        label = {"recipes": "RECIPE"}.get(group, label)
        node = QTreeWidgetItem([label, obj, status])
        node.setData(0, Qt.UserRole, c)
        node.setForeground(2, QColor(COLORS[status]))
        node.setToolTip(1, obj)
        node.setToolTip(
            2, f"{c['risk']} · {c['reason']}" if c.get("reason") else status
        )

        def detail(tag, text, node=node):
            child = QTreeWidgetItem([tag, text, ""])
            child.setToolTip(1, text)
            node.addChild(child)

        detail("Тип", c["category"] + " · " + c["scope"])
        detail("Оценка", c["confidence"])
        if c.get("occurrences"):
            detail("Повторов", str(c["occurrences"]))
        if c.get("reason"):
            detail("Причина", c["reason"])
        for text in c.get("evidence", []):
            detail("Журнал", text)
        for i, text in enumerate(c.get("locations") or c.get("mods") or [], 1):
            detail(str(i), text)
        for key, vals in c.get("differences", {}).items():
            text = "   |   ".join(
                f"{i}. {v if v is not None else '—'}" for i, v in enumerate(vals, 1)
            )
            detail("Поле", f"{key}     {text}")
        for text in c.get("details", []):
            detail("Детали", text)
        yield node
