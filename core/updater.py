import json
import re
import urllib.request

from version import VERSION

REPO = "kreshe/Project-Zomboid-Mod-Inspector"


def check_for_update():
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPO}/releases/latest",
        headers={"User-Agent": "Project-Zomboid-Mod-Inspector"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            tag = json.load(response)["tag_name"]
        if re.fullmatch(r"v?\d+\.\d+\.\d+", tag) and tuple(
            map(int, tag.lstrip("v").split("."))
        ) > tuple(map(int, VERSION.split("."))):
            return tag, f"https://github.com/{REPO}/releases/tag/{tag}"
    except (OSError, ValueError, TypeError, KeyError):
        pass
