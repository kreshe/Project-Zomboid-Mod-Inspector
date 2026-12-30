from pathlib import Path

from core.models import ModInfo


def parse_mod(folder: Path):
    m = ModInfo(path=folder, workshop_id=folder.name)
    info = folder / "mod.info"
    for number, line in enumerate(
        info.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1
    ):
        key, sep, value = line.partition("=")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "id":
            m.mod_id = value
            m.info_lines["id"] = number
        elif key in ("name", "version", "description"):
            setattr(m, key, value)
        elif key == "require":
            for dep in value.replace(",", ";").split(";"):
                dep = dep.strip().lstrip("\\")
                if dep and dep not in m.dependencies:
                    m.dependencies.append(dep)
                    m.info_lines["require:" + dep] = number
    if not m.mod_id:
        m.warnings.append(f"Нет ID: {info}")
    m.name = m.name or m.mod_id or folder.name
    return m
