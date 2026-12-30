import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--scan-report":
        from pathlib import Path

        from core.engine import inspect_folder
        from core.steam import find_workshop
        from reports.json_report import save_json_report

        folder = find_workshop()
        out = Path(sys.argv[2])
        if not folder or out.suffix.lower() != ".json" or out.exists():
            return 2
        _, report = inspect_folder(folder)
        save_json_report(out, report)
        return 0
    app = QApplication(sys.argv)
    smoke = "--smoke-test" in sys.argv
    window = MainWindow(updates=not smoke)
    if smoke:
        from PySide6.QtCore import QTimer

        QTimer.singleShot(200, window.close)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
