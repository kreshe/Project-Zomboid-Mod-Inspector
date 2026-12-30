from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class LuaFunction:
    class_name: str
    function_name: str
    file: Path
    relative_file: str
    line: int
    body: str = ""
    empty: bool = False
    events: tuple = ()
    colon: bool = False
    params: tuple = ()
    calls: tuple = ()
    checks: tuple = ()
    checks_for_nil: tuple = ()


@dataclass
class ModInfo:
    workshop_id: str = ""
    mod_id: str = ""
    name: str = ""
    description: str = ""
    version: str = ""
    path: Path | None = None
    lua_files: list[Path] = field(default_factory=list)
    script_files: list[Path] = field(default_factory=list)
    lua_functions: list[LuaFunction] = field(default_factory=list)
    item_ids: set[str] = field(default_factory=set)
    media: dict[str, Path] = field(default_factory=dict)
    declarations: dict[str, list] = field(default_factory=dict)
    structure: list = field(default_factory=list)
    recipes: list = field(default_factory=list)
    models: dict = field(default_factory=dict)
    lua_meta: dict = field(default_factory=dict)
    uncertain: list = field(default_factory=list)
    info_lines: dict[str, int] = field(default_factory=dict)
    dependencies: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def key(self):
        return (self.workshop_id, self.mod_id, str(self.path))

    @property
    def label(self):
        return f"{self.name} [{self.mod_id or '?'} · {self.workshop_id}]"
