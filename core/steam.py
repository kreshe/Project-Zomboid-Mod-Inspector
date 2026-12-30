import re
import winreg
from pathlib import Path


def get_libraries(steam_path: Path) -> list[Path]:
    """Возвращает все библиотеки Steam."""

    libraries = [steam_path]

    vdf = steam_path / "steamapps" / "libraryfolders.vdf"

    if not vdf.exists():
        return libraries

    text = vdf.read_text(encoding="utf8", errors="ignore")

    pattern = r'"path"\s*"([^"]+)"'

    for path in re.findall(pattern, text):
        p = Path(path.replace("\\\\", "\\"))

        if p.exists():
            libraries.append(p)

    return libraries


def get_steam_path() -> Path | None:
    """Возвращает путь к Steam."""

    keys = [
        (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam"),
    ]

    for hive, key in keys:
        try:
            with winreg.OpenKey(hive, key) as reg:
                value, _ = winreg.QueryValueEx(
                    reg,
                    "SteamPath" if hive == winreg.HKEY_CURRENT_USER else "InstallPath",
                )
                return Path(value)
        except OSError:
            pass

    return None


def find_workshops():
    steam = get_steam_path()
    if not steam:
        return []
    found = []
    try:
        libraries = get_libraries(steam)
    except OSError:
        libraries = [steam]
    for lib in dict.fromkeys(libraries):
        apps = lib / "steamapps"
        for root in (
            apps,
            apps / "common" / "ProjectZomboid" / "steamapps",
            apps / "common" / "Project Zomboid Dedicated Server" / "steamapps",
        ):
            folder = root / "workshop" / "content" / "108600"
            try:
                if folder.is_dir() and any(p.is_dir() for p in folder.iterdir()):
                    found.append(folder)
            except OSError:
                continue
    return found


def find_workshop():
    return next(iter(find_workshops()), None)
