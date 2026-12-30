import re
import struct
import zlib
from collections import defaultdict
from hashlib import file_digest

from PySide6.QtGui import QImage, QImageReader

from engines.semantic import decision


def fbx(path):
    if path.stat().st_size > 64_000_000:
        raise ValueError("FBX > 64 MB")
    data = path.read_bytes()
    if not data.startswith(b"Kaydara FBX Binary"):
        raise ValueError("Не бинарный FBX")
    arrays = {}
    for name in ("Vertices", "PolygonVertexIndex", "UV", "UVIndex", "Normals"):
        marker = bytes([len(name)]) + name.encode()
        offsets = [
            m.end()
            for m in re.finditer(marker, data)
            if data[m.end() : m.end() + 1] in (b"d", b"i", b"f")
        ]
        if len(offsets) != 1:
            raise ValueError("Нет единственного набора " + name)
        off = offsets[0]
        fmt = chr(data[off])
        n, enc, length = struct.unpack_from("<III", data, off + 1)
        if n > 1_000_000 or enc > 1:
            raise ValueError("Лимит массива FBX")
        buf = data[off + 13 : off + 13 + length]
        size = n * struct.calcsize("<" + fmt)
        if enc:
            buf = zlib.decompressobj().decompress(buf, size + 1)
        if len(buf) != size:
            raise ValueError("Размер данных FBX")
        arrays[name] = struct.unpack("<" + str(n) + fmt, buf)
    uv = arrays["UV"]
    indices = arrays["UVIndex"]
    if any(i < 0 or 2 * i + 1 >= len(uv) for i in indices):
        raise ValueError("Индекс UV")
    return (
        arrays["Vertices"],
        arrays["PolygonVertexIndex"],
        arrays["Normals"],
        [(uv[2 * i], uv[2 * i + 1]) for i in indices],
    )


def image(path):
    reader = QImageReader(str(path))
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 16777216:
        raise ValueError("Размер PNG вне лимита")
    pic = reader.read()
    if pic.isNull():
        raise ValueError("Ошибка чтения PNG")
    return pic.convertToFormat(QImage.Format_RGBA8888)


def analyze(mods, r, checkpoint, installed=None):
    from engines.semantic import record

    allpaths = {rel for m in installed or mods for rel in m.media}
    paths = defaultdict(list)
    sizes = defaultdict(list)
    cache = {}

    def digest(p):
        if p not in cache:
            with p.open("rb") as f:
                cache[p] = file_digest(f, "sha256").hexdigest()
        return cache[p]

    for m in mods:
        for rel, p in m.media.items():
            if not rel.endswith((".png", ".fbx", ".x", ".txt", ".dds")):
                continue
            paths[rel].append(p)
            if rel.endswith((".png", ".fbx")):
                try:
                    sizes[p.suffix.lower(), p.stat().st_size].append((m, rel, p))
                except OSError:
                    continue
    twins = []
    for entries in sizes.values():
        if len({rel for m, rel, p in entries}) < 2:
            continue
        groups = defaultdict(list)
        for m, rel, p in entries:
            checkpoint()
            try:
                groups[digest(p)].append((m, rel))
            except OSError:
                continue
        for group in groups.values():
            if len({rel for m, rel in group}) > 1:
                twins.append([m.mod_id + " · " + rel for m, rel in group])
    external = defaultdict(set)
    models = defaultdict(list)
    for m in mods:
        for name, defs in sorted(m.models.items()):
            for rel, line, d in defs:
                item = []
                for k, v in sorted(d.items()):
                    if k not in ("mesh", "texture"):
                        item.append((k, v))
                        continue
                    target = v.strip('"').replace("\\", "/").casefold()
                    roots = (
                        ["media/models_x/", "media/models/"]
                        if k == "mesh"
                        else ["media/textures/"]
                    )
                    extensions = (
                        [".fbx", ".x", ".txt"] if k == "mesh" else [".png", ".dds"]
                    )
                    files = [
                        p
                        for root in roots
                        for ext in (
                            [""] if target.endswith(tuple(extensions)) else extensions
                        )
                        for p in paths.get(root + target + ext, [])
                    ]
                    if not files:
                        if any(
                            root + target + ext in allpaths
                            for root in roots
                            for ext in ["", *extensions]
                        ):
                            r["diagnostics"].append(
                                decision(
                                    record(
                                        "resource",
                                        name + " · " + target,
                                        [m],
                                        [f"{m.label} — {rel}:{line}"],
                                    ),
                                    "HIGH",
                                    "Ресурс найден только в отключённом моде",
                                )
                            )
                        external[k + " · " + target].add(
                            f"{m.mod_id} · {name} · {rel}:{line}"
                        )
                    item.append((k, tuple(files)))
                models[name].append(item)

    def signature(name):
        defs = models.get(name, [])
        result = set()
        for d in defs:
            values = []
            for key, v in d:
                if isinstance(v, tuple):
                    valueset = {digest(p) for p in v}
                    if len(valueset) != 1:
                        return None
                    v = next(iter(valueset))
                values.append((key, v))
            result.add(tuple(values))
        return next(iter(result)) if len(result) == 1 else None

    for c in r["models"] + r["items"]:
        try:
            if c["type"] == "model" and c.get("differences") and signature(c["name"]):
                decision(
                    c,
                    "SAFE",
                    "Пути различаются, но файлы ресурсов и параметры модели совпадают",
                )
            if (
                c["type"] == "item"
                and c["risk"]
                and set(c["differences"])
                <= {
                    "worldstaticmodel",
                    "staticmodel",
                    "displayname",
                    "tooltip",
                    "displaycategory",
                    "icon",
                }
            ):
                vals = c["differences"].get("worldstaticmodel", [])
                resolved = [
                    signature(x if "." in x else "Base." + x) for x in vals if x
                ]
                if (
                    resolved
                    and all(resolved)
                    and len(resolved) == len(vals)
                    and len(set(resolved)) == 1
                ):
                    decision(
                        c,
                        "INFO",
                        "Модели на земле эквивалентны. Сверьте подсказку и модель в руке",
                    )
        except OSError:
            continue
    for c in r["files"]:
        rel = c["file"]
        if not rel.endswith((".png", ".fbx")):
            continue
        checkpoint()
        copies = paths.get(rel, [])
        if rel.endswith(".png"):
            c["previews"] = [str(p) for p in copies]
        if not c["risk"] or len(copies) < 2:
            continue
        details = c.setdefault("details", [])
        try:
            if rel.endswith(".png"):
                a = image(copies[0])
                same = True
                for i, p in enumerate(copies[1:], 2):
                    b = image(p)
                    details.append(
                        f"PNG 1 и {i}: {a.width()}×{a.height()} / {b.width()}×{b.height()}"
                    )
                    if a.size() != b.size():
                        same = False
                        continue
                    if a != b:
                        same = False
                        if a.width() * a.height() <= 1048576:
                            x, y = bytes(a.constBits()), bytes(b.constBits())
                            count = sum(
                                x[j : j + 4] != y[j : j + 4]
                                for j in range(0, len(x), 4)
                            )
                            details.append(
                                f"Разных пикселей RGBA: {count} из {a.width() * a.height()}"
                            )
                if same:
                    decision(c, "SAFE", "Пиксели совпадают после декодирования")
                else:
                    decision(c, "INFO", "Отличается изображение. Проверьте внешний вид")
            else:
                a = fbx(copies[0])
                for i, p in enumerate(copies[1:], 2):
                    b = fbx(p)
                    diff = [
                        label
                        for label, x, y in zip(
                            ("вершины", "полигоны", "нормали", "UV"), a, b
                        )
                        if x != y
                    ]
                    details.append(
                        f"FBX 1 и {i} · различия: "
                        + (", ".join(diff) or "нет в проверенных массивах")
                    )
                    if len(a[3]) == len(b[3]):
                        details.append(
                            f"Разных UV углов: {sum(x != y for x, y in zip(a[3], b[3]))} из {len(a[3])}"
                        )
        except (OSError, ValueError, struct.error, zlib.error) as exc:
            details.append("Глубокое сравнение недоступно: " + str(exc))
    return {
        "aliases": twins,
        "external": {k: sorted(v) for k, v in sorted(external.items())},
    }
