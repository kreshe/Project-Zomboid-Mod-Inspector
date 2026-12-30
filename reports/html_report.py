from html import escape as esc
from pathlib import Path

from core.engine import GROUPS
from engines.findings import identity, signature
from version import VERSION


def entries(r):
    return [c for group in GROUPS for c in r.get(group, [])]


def comparison(old, new):
    from collections import defaultdict

    a = {signature(c): c for c in entries(old) if c.get("risk")}
    b = {signature(c): c for c in entries(new)}
    off = {m["id"] for m in new.get("snapshot", {}).get("mods", []) if not m["active"]}
    rows = defaultdict(list)
    for k, c in a.items():
        d = b.get(k)
        label = identity(c)
        if d and d["risk"]:
            if c["status"] == d["status"] and c["risk"] == d["risk"]:
                state = "Сохранились"
            else:
                state = "Изменена оценка"
                label += f" · {c['status']} → {d['status']}"
        elif any(key[1] in off for key in c.get("keys", []) if len(key) > 1):
            state = "Мод выключен"
        elif d and any(k in x.get("links", []) and x["risk"] for x in b.values()):
            state = "Сигнал скрыт группировкой или вынесен отдельно"
        elif d:
            state = "Изменена оценка"
            label += f" · {c['status']} → {d['status']}"
        elif (
            c.get("rule") in ("receiver", "argument")
            and old.get("snapshot") == new.get("snapshot")
            and old.get("snapshot")
            and not new.get("warnings")
            and c.get("source_hashes")
            and any(
                new.get("indexed_files", {}).get(path) not in (None, digest)
                for path, digest in c["source_hashes"].items()
            )
        ):
            state = "Вероятно исправлено по статической проверке"
        else:
            state = "Не обнаружено повторно · причина не установлена"
        rows[state].append(label)
    rows["Добавлены или выделены отдельно"].extend(
        identity(c) for k, c in b.items() if k not in a and c["risk"]
    )
    lines = [
        f"К проверке: {sum(bool(c.get('risk')) for c in entries(old))} → {new['actionable']}"
    ]
    for title, items in rows.items():
        if items:
            lines.extend(["\n" + title, *["• " + x for x in sorted(items)]])
    return "\n".join(lines)


def save_html(filename, r, old=None, ignored=()):
    page = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Mod Inspector • Workshop</title>
<style>body{background:#18191c;color:#f5f5f5;font:16px/1.5 system-ui;max-width:980px;margin:4% auto;padding:0 4%}b,h2{color:#93baff}details{background:#23262b;padding:12px;border-radius:8px;margin:6px 0;overflow-wrap:anywhere}summary{cursor:pointer;font-weight:600}small{color:#afc7f7;display:block}input,select{background:#303644;color:white;padding:9px;border-radius:5px;border:none;margin:3px}p,li{color:#d4d7de}pre{white-space:pre-wrap;font:inherit}td{padding:6px;border-bottom:1px solid #444}</style>"""
    page += f"<b>PROJECT ZOMBOID MOD INSPECTOR · {VERSION}</b><h1>{r['actionable']} замечаний для проверки</h1><p>Моды: {r['active']} из {r['installed']} · Рецепты: {r['craft']['total']} · Подтверждённые ID: {r['indexed_items']}</p>"
    page += (
        "<p>Профиль: "
        + esc(r.get("profile") or "все установленные, порядок неизвестен")
        + " · Журнал: "
        + esc((r.get("console") or {}).get("file", "не выбран"))
        + "</p>"
    )
    page += "<p>Приоритет отражает результат проверки файлов. Для подтверждения игрового сбоя нужны условия воспроизведения и журнал.</p>"
    if old:
        page += (
            "<details><summary>Сравнение с предыдущим сканированием</summary><pre>"
            + esc(comparison(old, r))
            + "</pre></details>"
        )
    for title, values in [
        ("Сообщения сканера", r["warnings"]),
        (
            "Одинаковые ресурсы под разными путями",
            [" ↔ ".join(v) for v in r["assets"]["aliases"]],
        ),
        ("Различия числа аргументов Lua (допустимы в Lua)", r["flow"]["arity"]),
    ]:
        if values:
            page += (
                f"<details><summary>{title} · {len(values)}</summary><pre>"
                + esc("\n".join(values))
                + "</pre></details>"
            )
    for title, values in [
        ("Внешние ссылки рецептов и возврата", r["craft"]["external"]),
        ("Внешние ресурсы", r["assets"]["external"]),
    ]:
        page += (
            f"<details><summary>{title} · {len(values)}</summary><p>Источники могут быть в базовой игре. Отсутствие не доказано.</p><pre>"
            + esc("\n".join(k + " — " + ", ".join(v) for k, v in values.items()))
            + "</pre></details>"
        )
    allrows = entries(r)
    page += '<h2>Результаты</h2><input placeholder="Поиск" id="query"><select id="type"><option value="">Все категории</option>'
    for cat in sorted({c["category"] for c in allrows}):
        page += "<option>" + esc(cat) + "</option>"
    page += '</select><label><input id="only" type="checkbox" checked>Только замечания</label> <b id="num"></b>'
    for c in sorted(allrows, key=lambda v: -v["risk"]):
        category = esc(c["category"])
        page += f"""<details class="row" data-cat="{category}" data-risk="{c["risk"]}"><summary><small>{category} · {c["status"]} · {esc(c["confidence"])} · {esc(c["scope"])}</small>{esc(identity(c))}</summary>"""
        if c.get("ignore_key", c["uid"]) in ignored:
            page += "<b>Игнорируется в приложении</b>"
        page += "<p>" + esc(c.get("reason", "")) + "</p><ol>"
        for s in c.get("locations", []):
            page += "<li>" + esc(s) + "</li>"
        page += "</ol>"
        for s in c.get("details", []) + c.get("evidence", []):
            page += "<p>" + esc(s) + "</p>"
        if c.get("differences"):
            page += "<table>"
            for k, vals in c["differences"].items():
                page += (
                    "<tr><td>"
                    + esc(k)
                    + "</td>"
                    + "".join("<td>" + esc(v or "—") + "</td>" for v in vals)
                    + "</tr>"
                )
            page += "</table>"
        page += "<p>" + esc(c.get("advice", "")) + "</p></details>"
    page += """<script>const q=document.querySelector('#query'),sel=document.querySelector('#type'),only=document.querySelector('#only');function update(){let n=0;for(let row of document.querySelectorAll('.row')){row.hidden=!!((only.checked&&row.dataset.risk==='0')||(sel.value&&sel.value!==row.dataset.cat)||!row.textContent.toLowerCase().includes(q.value.toLowerCase()));if(!row.hidden)n++}document.querySelector('#num').textContent='Показано: '+n}q.oninput=sel.onchange=only.onchange=update;update()</script></html>"""
    Path(filename).write_text(page, encoding="utf-8")
