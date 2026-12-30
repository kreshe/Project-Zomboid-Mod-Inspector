from PySide6.QtCore import QThread, Signal

from core.engine import inspect_folder
from core.updater import check_for_update


class Scan(QThread):
    progress = Signal(int)

    def __init__(self, folder, server, build, console=None):
        super().__init__()
        self.console = console
        self.args = (folder, server, build)
        self.result = None
        self.error = None

    def checkpoint(self):
        if self.isInterruptionRequested():
            raise InterruptedError("Сканирование отменено")

    def run(self):
        try:
            self.result = inspect_folder(
                *self.args, self.progress.emit, self.checkpoint, self.console
            )
        except Exception as exc:  # noqa: BLE001 - report worker failures to the UI
            self.error = str(exc) or type(exc).__name__


class Update(QThread):
    result = None

    def run(self):
        self.result = check_for_update()
