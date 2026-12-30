import json
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

CONFIG_FILE = (
    Path(sys.executable).parent
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parents[1]
) / "config.json"


def load_config():
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(data):
    with NamedTemporaryFile(
        mode="w", encoding="utf8", dir=CONFIG_FILE.parent, delete=False
    ) as f:
        temp = Path(f.name)
        json.dump(data, f, ensure_ascii=False, indent=2)
    try:
        temp.replace(CONFIG_FILE)
    finally:
        temp.unlink(missing_ok=True)
