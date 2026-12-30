from analyzers.lua_analyzer import analyze_lua
from analyzers.script_analyzer import parse_script


def index_mod(mod, checkpoint=lambda: None):
    mod.lua_functions.clear()
    mod.item_ids.clear()
    mod.declarations.clear()
    mod.lua_meta.clear()
    mod.models.clear()
    mod.recipes.clear()
    mod.uncertain.clear()
    mod.structure.clear()
    for path in mod.lua_files + mod.script_files:
        checkpoint()
        try:
            root = (
                mod.path
                if path.is_relative_to(mod.path)
                else mod.path.parent / "common"
            )
            relative = path.relative_to(root).as_posix()
            if path.suffix.lower() == ".lua":
                mod.lua_functions.extend(analyze_lua(path, relative, mod.lua_meta))
            else:
                items, issues = parse_script(path, mod.models, relative, mod.recipes)
                uncertain = {i for i, msg in issues if "вне блока module" in msg}
                for name, line, digest in items:
                    if line in uncertain:
                        mod.uncertain.append((name, relative, line))
                        continue
                    mod.item_ids.add(name)
                    mod.declarations.setdefault(name, []).append(
                        (relative, line, digest)
                    )
                mod.structure.extend(
                    (relative, line, message) for line, message in issues
                )
        except OSError as exc:
            mod.warnings.append(f"{path}: {exc}")
    return mod
