import json
from datetime import datetime
from pathlib import Path

from version import VERSION


def save_json_report(filename, report):
    data = {
        "version": VERSION,
        "created": datetime.now().isoformat(timespec="seconds"),
        **report,
    }
    Path(filename).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
