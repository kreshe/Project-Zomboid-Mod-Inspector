import re
from hashlib import sha256

from core.models import LuaFunction

IGNORED = re.compile(
    r"""(?:--)?\[(=*)\[.*?(?:\]\1\]|\Z)|--[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""",
    re.DOTALL,
)
NAME = r"[a-zA-Z_]\w*"
TARGET = rf"{NAME}(?:\s*[.:]\s*{NAME})*"
METHOD = re.compile(
    rf"\b(function)\s+({TARGET})\s*\(|(?<![\w.:])({TARGET})\s*=\s*(function)\s*\("
)
BLOCK = re.compile(r"\b(function|if|do|repeat|end|until)\b")
ACTIVE = re.compile(
    r"""getActivatedMods\s*\(\s*\)\s*:\s*contains\s*\(\s*["']([^"']+)["']\s*\)"""
)


def function_ends(code):
    stack = []
    ends = {}
    for token in BLOCK.finditer(code):
        if token[0] in ("end", "until"):
            if stack:
                start = stack.pop()
                if start[0] == "function":
                    ends[start.start()] = token.end()
        else:
            stack.append(token)
    return ends


REQUIRE = re.compile(r"""\brequire\s*\(?\s*["']([^"']+)["']""")
EVENT = re.compile(r"\bEvents\.(\w+)\.Add\s*\(\s*([\w.]+)\s*\)")
CALL = re.compile(r"\b(self|[A-Za-z_]\w*)\s*([.:])\s*(\w+)\s*\(([^()\n]*)\)")


def analyze_lua(file, relative=None, metadata=None):
    raw = file.read_text(encoding="utf-8-sig", errors="replace")
    code = IGNORED.sub(lambda m: re.sub(r"[^\n]", " ", m[0]), raw)
    checks = [
        (m.start(), m[1])
        for m in ACTIVE.finditer(raw)
        if code.startswith("getActivatedMods", m.start())
    ]
    events = list(EVENT.finditer(code))
    if metadata is not None:
        requires = [
            (
                m[1].replace("\\", "/").removesuffix(".lua").casefold(),
                raw.count("\n", 0, m.start()) + 1,
            )
            for m in REQUIRE.finditer(raw)
            if code.startswith("require", m.start())
        ]
        metadata[relative] = {
            "requires": requires,
            "dynamic": [
                code.count("\n", 0, x.start()) + 1
                for x in re.finditer(r"\brequire\s*\(", code)
                if not REQUIRE.match(raw, x.start())
            ],
            "events": [(e[2], code.count("\n", 0, e.start()) + 1) for e in events],
            "locals": set(re.findall(r"\blocal\s+(?:function\s+)?(\w+)", code)),
            "invoked": set(re.findall(r"(?<![\w.:])([A-Za-z_]\w*)\s*\(", code)),
            "empty": not code.strip(),
            "flow": [],
        }
    ends = function_ends(code)
    locals_ = {
        m[1] for m in re.finditer(r"\blocal\s+(?:function\s+)?(" + NAME + r")", code)
    }
    result = []
    prev, line = 0, 1
    table_depth = 0
    for m in METHOD.finditer(code):
        table_depth += code.count("{", prev, m.start()) - code.count(
            "}", prev, m.start()
        )
        line += code.count("\n", prev, m.start())
        prev = m.start()
        target = re.sub(r"\s+", "", m[2] or m[3]).replace(":", ".")
        owner, _, name = target.rpartition(".")
        if not owner and m[3] and table_depth > 0:
            continue
        if not owner:
            prefix = code[code.rfind("\n", 0, m.start()) + 1 : m.start()].strip()
            if name in locals_ or (
                m[3] and prefix and not prefix.endswith((";", "then", "do", "else"))
            ):
                continue
        end = ends.get(m.start(1 if m[1] else 4))
        digest = sha256(raw[m.start() : end].encode()).hexdigest() if end else ""
        close = code.find(")", m.end())
        params = tuple(x.strip() for x in code[m.end() : close].split(",") if x.strip())
        inner = code[close + 1 : end - 3] if end else ""
        registered = tuple(
            e[1] for e in events if end and e.start() >= end and e[2] == target
        )
        calls = tuple(
            (
                a[1],
                a[2],
                a[3],
                a[4].strip(),
                line + code.count("\n", m.start(), close + 1 + a.start()),
            )
            for a in CALL.finditer(inner)
        )
        if metadata is not None and end:
            # Preserve statement boundaries; replace quoted arguments with a type marker.
            sample = raw[close + 1 : end - 3]
            sample = IGNORED.sub(
                lambda a: (
                    "\n" * a[0].count("\n")
                    if a[0].startswith("--")
                    else "STR_LITERAL" + "\n" * a[0].count("\n")
                ),
                sample,
            )
            metadata[relative]["flow"].append((target, line, params, sample))
        result.append(
            LuaFunction(
                owner,
                name,
                file,
                relative or file.name,
                line,
                digest,
                bool(end and not inner.strip(" \t\n;")),
                registered,
                ":" in (m[2] or m[3]),
                params,
                calls,
                tuple(
                    mid for offset, mid in checks if end and m.start() < offset < end
                ),
                tuple(
                    v
                    for v in params
                    if v
                    and re.match(r"\s*if\s*\(?\s*" + re.escape(v) + r"\s*[.:]", inner)
                ),
            )
        )
    return result
