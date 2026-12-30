import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QActionGroup, QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import load_config, save_config
from core.steam import find_workshops
from reports.json_report import save_json_report
from ui.results import nodes, rows, summary
from ui.style import STYLE
from ui.widgets import StatCard
from ui.workers import Scan, Update
from version import APP_NAME, VERSION


class MainWindow(QMainWindow):
    def __init__(self, updates=True):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} v{VERSION}")
        self.resize(1100, 700)
        self.previous = self.last_success = None
        self.report = self.worker = self.updater = None
        self.server = self.workshop_path = self.console = None
        self.closing = False
        cfg = load_config()
        self.build = cfg.get("build") if cfg.get("build") in ("41", "42") else None
        self.libraries = find_workshops()
        folder = cfg.get("workshop_path")
        if isinstance(folder, str) and folder and Path(folder).is_dir():
            self.workshop_path = Path(folder)
        elif self.libraries:
            self.workshop_path = self.libraries[0]
        self.game = self.game_version = None
        self.setup_ui()
        self.setStyleSheet(STYLE)
        self.path_label.setTextFormat(Qt.PlainText)
        self.conflicts.header().setStretchLastSection(False)
        self.conflicts.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.conflicts.setUniformRowHeights(True)
        self.conflicts.itemDoubleClicked.connect(self.show_details)
        self.conflicts.setToolTip("Двойной щелчок — подробности и сравнение полей")
        self.statusBar().setStyleSheet("color:#bbbbbb")
        self.statusBar().showMessage("Готов")
        self.refresh_path()
        if updates:
            self.updater = Update()
            self.updater.finished.connect(self.updated)
            self.updater.start()

    def updated(self):
        result = self.updater.result
        if self.closing:
            self.close()
        elif result:
            tag, url = result
            if (
                QMessageBox.question(
                    self,
                    "Доступно обновление",
                    f"Доступна версия {tag}. Открыть страницу загрузки?",
                )
                == QMessageBox.Yes
            ):
                QDesktopServices.openUrl(QUrl(url))

    def closeEvent(self, event):
        self.closing = True
        if self.worker:
            self.worker.requestInterruption()
        if self.worker or (self.updater and self.updater.isRunning()):
            self.setEnabled(False)
            event.ignore()
        else:
            event.accept()

    def setup_ui(self):

        root = QWidget()
        root.setObjectName("root")

        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)

        # TOP BAR

        top = QHBoxLayout()
        top.setSpacing(8)

        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍  Поиск модов...")
        self.search.setMinimumHeight(38)

        btn = QPushButton("📂  Workshop")
        btn.setMinimumHeight(38)
        btn.setMinimumWidth(140)

        self.scan_btn = QPushButton("▶  Сканировать")
        self.scan_btn.setMinimumHeight(38)
        self.scan_btn.setMinimumWidth(150)

        self.search.textChanged.connect(self.filter_mods)

        btn.clicked.connect(self.select_folder)

        self.scan_btn.clicked.connect(self.start_scan)

        top.addWidget(self.search, 1)

        top.addWidget(btn)

        self.folder_btn = btn
        self.options = QPushButton("⋯")
        self.options.setToolTip("Сервер, версия игры и отчёт")
        self.options.setMinimumHeight(38)
        self.setup_options()
        top.addWidget(self.options)
        top.addWidget(self.scan_btn)

        layout.addLayout(top)

        # WORKSHOP PATH

        self.path_label = QLabel("Workshop не выбран")

        self.path_label.setObjectName("pathLabel")

        self.path_label.setMinimumHeight(28)

        layout.addWidget(self.path_label)

        # TABS

        self.tabs = QTabWidget()

        self.tabs.setDocumentMode(True)

        # DASHBOARD

        self.dashboard = QWidget()

        dash_layout = QVBoxLayout(self.dashboard)

        dash_layout.setContentsMargins(4, 12, 4, 4)

        dash_layout.setSpacing(12)

        # STAT CARDS

        cards = QHBoxLayout()
        cards.setSpacing(10)

        self.mods_card = StatCard("Mods")

        self.lua_card = StatCard("Lua matches")

        self.item_card = StatCard("Item matches")

        self.dep_card = StatCard("Missing dependencies")

        cards.addWidget(self.mods_card)

        cards.addWidget(self.lua_card)

        cards.addWidget(self.item_card)

        cards.addWidget(self.dep_card)

        dash_layout.addLayout(cards)

        # PROGRESS

        self.progress = QProgressBar()

        self.progress.setValue(0)

        self.progress.setMinimumHeight(22)

        dash_layout.addWidget(self.progress)

        # LOG

        self.log = QTextEdit()

        self.log.setReadOnly(True)

        self.log.setPlaceholderText("Результаты сканирования...")

        dash_layout.addWidget(self.log, 1)

        # MODS TABLE

        self.mods = QTableWidget()

        self.mods.setColumnCount(5)

        self.mods.setHorizontalHeaderLabels(
            ["Название", "ID", "Workshop", "Risk", "Замечания"]
        )

        self.mods.setSelectionBehavior(QTableWidget.SelectRows)

        self.mods.setSelectionMode(QTableWidget.SingleSelection)

        self.mods.setEditTriggers(QTableWidget.NoEditTriggers)

        self.mods.setAlternatingRowColors(True)

        self.mods.verticalHeader().setVisible(False)

        self.mods.setSortingEnabled(True)

        self.mods.setShowGrid(False)

        header = self.mods.horizontalHeader()

        header.setSectionResizeMode(0, QHeaderView.Stretch)

        header.setSectionResizeMode(1, QHeaderView.ResizeToContents)

        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)

        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)

        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)

        # CONFLICTS

        self.conflicts = QTreeWidget()

        self.conflicts.setHeaderLabels(["Тип", "Объект", "Оценка"])

        self.conflicts.setAlternatingRowColors(True)

        self.conflicts.setRootIsDecorated(True)

        self.conflicts.setColumnWidth(0, 100)

        self.conflicts.setColumnWidth(2, 170)

        # TABS

        self.tabs.addTab(self.dashboard, "📊  Dashboard")

        self.tabs.addTab(self.mods, "🧩  Mods")

        from ui.review import Review

        self.review = Review(self)
        self.tabs.addTab(self.review, "⚠  Conflicts")

        layout.addWidget(self.tabs, 1)

        # CENTRAL WIDGET

        self.setCentralWidget(root)

        # DOUBLE CLICK

        self.mods.cellDoubleClicked.connect(self.open_mod_folder)

    def setup_options(self):
        menu = QMenu(self)
        if self.libraries:
            libraries = menu.addMenu("Библиотеки Workshop")
            for folder in self.libraries:
                libraries.addAction(str(folder)).triggered.connect(
                    lambda checked, p=folder: self.change(workshop_path=p)
                )
        menu.addAction("Выбрать серверный INI…", self.choose_server)
        menu.addAction("Все установленные моды", lambda: self.change(server=None))
        menu.addAction("Выбрать console.txt…", self.choose_console)
        menu.addAction("Без журнала", lambda: self.change(console=None))
        menu.addAction("Выбрать папку базовой игры…", self.choose_game)
        menu.addAction(
            "Без базовой игры", lambda: self.change(game=None, game_version=None)
        )
        versions = menu.addMenu("Версия игры")
        group = QActionGroup(versions)
        for build in (None, "41", "42"):
            action = versions.addAction("Build " + build if build else "Авто")
            action.setCheckable(True)
            action.setChecked(self.build == build)
            group.addAction(action)
            action.triggered.connect(lambda checked, b=build: self.change(build=b))
        self.export = menu.addAction("Сохранить отчёт JSON…", self.save_report)
        self.export.setEnabled(False)
        self.extra_actions = [
            menu.addAction("Снимок сборки…", lambda: self.export_data("snapshot")),
            menu.addAction("JSON для публикации…", lambda: self.export_data("public")),
            menu.addAction("Сравнить с сохранённым JSON…", self.compare_saved),
            menu.addAction("Сохранить HTML…", lambda: self.review.export_html()),
            menu.addAction(
                "Сравнить с предыдущим", lambda: self.review.view("compare")
            ),
            menu.addAction(
                "Рецепты, связи Lua и ресурсы", lambda: self.review.view("refs")
            ),
        ]
        for action in self.extra_actions:
            action.setEnabled(False)
        self.options.setMenu(menu)

    def choose_game(self):
        from PySide6.QtWidgets import QInputDialog

        path = QFileDialog.getExistingDirectory(self, "Project Zomboid или media")
        if path:
            version, ok = QInputDialog.getText(
                self, "Версия игры", "Номер версии (необязательно)"
            )
            if ok:
                self.change(game=path, game_version=version.strip())

    def export_data(self, mode):
        from reports.snapshot import public_report, save_data

        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт", mode + ".json", "JSON (*.json)"
        )
        if path:
            try:
                save_data(
                    path,
                    self.report["snapshot"]
                    if mode == "snapshot"
                    else public_report(self.report),
                )
            except OSError as exc:
                QMessageBox.warning(self, "Ошибка записи", str(exc))

    def compare_saved(self):
        import json

        from reports.html_report import comparison

        path, _ = QFileDialog.getOpenFileName(
            self, "Предыдущий отчёт", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            candidate = json.loads(Path(path).read_text(encoding="utf-8-sig"))
            if (
                not isinstance(candidate.get("lua"), list)
                or "installed" not in candidate
            ):
                raise ValueError("Выберите отчёт Mod Inspector.")
            comparison(candidate, self.report)
        except (
            ValueError,
            OSError,
            KeyError,
            AttributeError,
            TypeError,
            IndexError,
        ) as exc:
            QMessageBox.warning(self, "Ошибка сравнения", str(exc))
            return
        self.previous = candidate
        self.review.view("compare")

    def refresh_path(self):
        parts = [str(self.workshop_path or "Workshop не выбран")]
        if self.game:
            parts.append("Игра " + (self.game_version or self.game))
        if self.build:
            parts.append(f"Build {self.build}")
        if self.server:
            parts.append(self.server.name)
        if self.console:
            parts.append(self.console.name)
        self.path_label.setText("  |  ".join(parts))
        self.path_label.setToolTip(str(self.server or self.workshop_path or ""))

    def change(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)
        self.refresh_path()
        self.reset_results()
        self.statusBar().showMessage("Нажмите «Сканировать»")
        try:
            save_config(
                {
                    **load_config(),
                    "workshop_path": str(self.workshop_path or ""),
                    "build": self.build,
                }
            )
        except OSError as exc:
            self.statusBar().showMessage(f"Не удалось сохранить настройки: {exc}")

    def select_folder(self):
        path = QFileDialog.getExistingDirectory(
            self, "Steam Workshop", str(self.workshop_path or "")
        )
        if path:
            self.change(workshop_path=Path(path))

    def show_details(self, node, column):
        from ui.details import show_details

        if node.parent():
            node = node.parent()
        show_details(self, node.text(1), node.data(0, Qt.UserRole))

    def choose_console(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Журнал игры",
            str(Path.home() / "Zomboid"),
            "Журналы (*.txt *.log);;Все файлы (*)",
        )
        if path:
            self.change(console=Path(path))

    def choose_server(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Профиль сервера",
            str(Path.home() / "Zomboid" / "Server"),
            "INI (*.ini)",
        )
        if path:
            self.change(server=Path(path))

    def save_report(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Отчёт", "pz_report.json", "JSON (*.json)"
        )
        if path:
            try:
                save_json_report(path, self.report)
            except OSError as exc:
                QMessageBox.warning(self, "Ошибка записи", str(exc))

    def reset_results(self):
        self.report = None
        self.export.setEnabled(False)
        self.progress.setValue(0)
        self.mods.setRowCount(0)
        self.review.cache = []
        self.review.count.clear()
        for action in self.extra_actions:
            action.setEnabled(False)
        self.conflicts.clear()
        self.log.clear()
        for card in (self.mods_card, self.lua_card, self.item_card, self.dep_card):
            card.setValue(0)

    def start_scan(self):
        if self.worker:
            self.worker.requestInterruption()
            self.scan_btn.setEnabled(False)
            return
        if not self.workshop_path:
            self.select_folder()
            if not self.workshop_path:
                return
        self.reset_results()
        self.folder_btn.setEnabled(False)
        self.options.setEnabled(False)
        self.search.setEnabled(False)
        self.scan_btn.setText("■  Отменить")
        self.statusBar().showMessage("Сканирование…")
        self.worker = Scan(
            self.workshop_path,
            self.server,
            self.build,
            self.console,
            self.game,
            self.game_version,
        )
        self.worker.progress.connect(self.progress.setValue)
        self.worker.finished.connect(self.scanned)
        self.worker.start()

    def scanned(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        if self.closing:
            self.close()
            return
        if worker.error or not worker.result:
            self.progress.setValue(0)
            self.log.setPlainText(worker.error or "Нет результата")
            self.ready("Сканирование прервано")
            return
        mods, self.report = worker.result
        self.previous, self.last_success = self.last_success, self.report
        r = self.report
        self.log.setPlainText(summary(r))
        self.mods_card.setValue(len(mods))
        self.lua_card.setValue(len(r["lua"]))
        self.item_card.setValue(len(r["items"]))
        self.dep_card.setValue(len(r["missing"]))
        self.mods.setSortingEnabled(False)
        self.mods.setRowCount(len(mods))
        self.mods.horizontalHeader().setSectionsClickable(False)
        self.scan_btn.setEnabled(False)
        self.statusBar().showMessage("Заполнение таблиц…")
        self.pending = self.populate(mods, r)
        self.render_batch()

    def populate(self, mods, r):
        for row, cells in rows(mods, r):
            for col, cell in enumerate(cells):
                self.mods.setItem(row, col, cell)
            yield
        for node in nodes(r):
            self.conflicts.addTopLevelItem(node)
            yield

    def render_batch(self):
        if self.closing:
            return
        for _ in range(150):
            try:
                next(self.pending)
            except StopIteration:
                self.mods.horizontalHeader().setSectionsClickable(True)
                self.mods.setSortingEnabled(True)
                self.filter_mods(self.search.text())
                self.progress.setValue(100)
                self.review.refresh()
                for action in self.extra_actions:
                    action.setEnabled(True)
                self.export.setEnabled(True)
                self.ready(
                    f"Проверено модов: {self.report['active']} | Записей в дереве: {self.conflicts.topLevelItemCount()}"
                )
                return
        QTimer.singleShot(0, self.render_batch)

    def ready(self, text):
        for button in (self.folder_btn, self.options, self.search, self.scan_btn):
            button.setEnabled(True)
        self.scan_btn.setText("▶  Сканировать")
        self.statusBar().showMessage(text)

    def open_mod_folder(self, row, column):
        item = self.mods.item(row, 0)
        if item:
            try:
                os.startfile(str(item.data(Qt.UserRole).path))
            except OSError as exc:
                QMessageBox.warning(self, "Папка недоступна", str(exc))

    def filter_mods(self, text):
        text = text.strip().casefold()
        for row in range(self.mods.rowCount()):
            self.mods.setRowHidden(
                row,
                not any(
                    text in cell.text().casefold()
                    for col in range(3)
                    if (cell := self.mods.item(row, col))
                ),
            )
