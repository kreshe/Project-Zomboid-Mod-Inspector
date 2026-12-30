import re

# Quoted values cannot span a line. Apostrophes in unquoted names are ordinary text.
IGNORE = re.compile(
    r"""//[^\n]*|/\*|\*/|"(?:\\.|[^"\\\n])*"|(?<![\w])'(?:\\.|[^'\\\n])*'(?!\w)""",
    re.DOTALL,
)
COMMENT = re.compile(r"/\*|\*/")
TOKEN = re.compile(
    r"\b(module|item|model)\s+([\w.-]+)\s*\{|\b(recipe|craftRecipe)\s+([^{}\n]+?)\s*\{|[{}]",
    re.IGNORECASE,
)


def fields(body, mask):
    # Split only on field boundaries outside quoted strings.
    result = {}
    keys = list(re.finditer(r"(?:^|[,\n])\s*([\w.-]+)\s*=", mask))
    for i, k in enumerate(keys):
        end = keys[i + 1].start() if i + 1 < len(keys) else len(body)
        key = k[1].casefold()
        value = body[k.end() : end].strip().rstrip(",").strip()
        if key in result and result[key] != value:
            result[key] += " → " + value
        else:
            result[key] = value
    if not keys and body.strip():
        result["$raw"] = body.strip()
    return result


def parse_script(file, models=None, relative="", recipes=None):
    raw = file.read_text(encoding="utf-8-sig", errors="replace")
    issues = []
    # Resolve nested block comments before looking at structural braces.
    spans = []
    position = 0
    while match := IGNORE.search(raw, position):
        begin, position = match.span()
        if match[0] == "/*":
            depth = 1
            for marker in COMMENT.finditer(raw, position):
                depth += 1 if marker[0] == "/*" else -1
                if depth == 0:
                    position = marker.end()
                    break
            else:
                position = len(raw)
                issues.append((raw.count("\n", 0, begin) + 1, "Незакрытый комментарий"))
        elif match[0] == "*/":
            issues.append((raw.count("\n", 0, begin) + 1, "Лишний конец комментария"))
        spans.append((begin, position))
    chars = list(raw)
    clean = list(raw)
    for begin, end in spans:
        chars[begin:end] = re.sub(r"[^\n]", " ", raw[begin:end])
        if raw[begin] not in ("'", '"'):
            clean[begin:end] = chars[begin:end]
    content = "".join(clean)
    text = "".join(chars)
    stack = []
    items = []
    prev, line = 0, 1
    last_module = None
    for m in TOKEN.finditer(text):
        line += text.count("\n", prev, m.start())
        prev = m.start()
        if m[0] == "}":
            if not stack:
                issues.append((line, "Лишняя закрывающая скобка }"))
                continue
            kind, name, start, first = stack.pop()
            if kind in ("recipe", "craftrecipe") and recipes is not None:
                scope = next(
                    (x[1] for x in reversed(stack) if x[0] == "module"), "Base"
                )
                recipes.append(
                    (
                        scope,
                        name.strip(),
                        relative,
                        first,
                        content[start : m.start()],
                        kind,
                    )
                )
            if kind in ("item", "model"):
                data = fields(content[start : m.start()], text[start : m.start()])
                if kind == "item":
                    items.append((name, first, data))
                elif models is not None:
                    models.setdefault(name, []).append((relative, first, data))
            continue
        kind = (m[1] or m[3] or "block").lower()
        name = m[2] or m[4]
        if kind == "module":
            last_module = name
        if kind in ("item", "model") and "." not in name:
            module = next((x[1] for x in reversed(stack) if x[0] == "module"), None)
            if not module and last_module:
                issues.append(
                    (
                        line,
                        f"{name} вне блока module. Последний модуль {last_module}, принадлежность неизвестна",
                    )
                )
            name = f"{module or last_module or 'Base'}.{name}"
        stack.append((kind, name, m.end(), line))
    for kind, name, _, first in stack:
        issues.append((first, f"Не закрыт блок {kind} {name or ''}".strip()))
    return items, issues


def analyze_script(file):
    return {name for name, _, _ in parse_script(file)[0]}
