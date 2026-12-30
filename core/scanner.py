import os
import re
from pathlib import Path

from core.parser import parse_mod


def scan_workshop(workshop_path, warn=None, checkpoint=lambda: None, build=None):
    root = Path(workshop_path)

    def failed(exc):
        if warn is None:
            raise exc
        warn(str(exc))

    mods = []
    for pub in sorted(root.iterdir()):
        checkpoint()
        if not pub.is_dir():
            continue
        files = {}
        candidates = []
        for directory, _, names in os.walk(pub, onerror=failed):
            checkpoint()
            folder = Path(directory)
            if any(n.lower() == "mod.info" for n in names):
                files[folder] = []
            paths = [folder / n for n in names]
            if paths:
                candidates.append((folder, paths))
        manifests = sorted(files)
        variants = {
            p for p in manifests if re.fullmatch(r"(?:41|42)(?:[.]\d+)*", p.name)
        }
        for variant in variants:
            files.setdefault(variant.parent / "common", [])
        # Restrict shared assets to actual versioned packages.
        for folder, paths in candidates:
            checkpoint()
            owner = next((p for p in (folder, *folder.parents) if p in files), None)
            if owner:
                files[owner].extend(paths)
        groups = {}
        for folder in manifests:
            try:
                mod = parse_mod(folder)
            except OSError as exc:
                failed(exc)
                continue
            mod.workshop_id = pub.name
            versioned = folder in variants
            base = folder.parent if versioned else folder
            ver = tuple(map(int, folder.name.split("."))) if versioned else ()
            if ver and build and ver[0] != int(build):
                continue
            groups.setdefault((base, mod.mod_id), []).append((ver, mod))
        for (base, _), variants in groups.items():
            ver, mod = max(variants, key=lambda v: v[0])
            if len(variants) > 1:
                mod.warnings.append(
                    f"{mod.name}: выбран вариант {mod.path.name} из {len(variants)}"
                )
            paths = {}
            if ver:
                for p in files.get(base / "common", []):
                    paths[p.relative_to(base / "common")] = p
            for p in files[mod.path]:
                paths[p.relative_to(mod.path)] = p
            for rel, p in sorted(paths.items()):
                if rel.parts[0].lower() == "media":
                    mod.media[rel.as_posix().casefold()] = p
                if p.suffix.lower() == ".lua":
                    mod.lua_files.append(p)
                elif p.suffix.lower() == ".txt" and "scripts" in (
                    x.lower() for x in rel.parts[:-1]
                ):
                    mod.script_files.append(p)
            mods.append(mod)
    return mods
