from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.config import load_config, save_config
from reports.html_report import comparison, save_html


class Review(QWidget):
    def __init__(self, parent):
        super().__init__()
        self.host = parent
        self.tree = parent.conflicts
        self.ignored = set(load_config().get("ignored", []) or [])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        bar = QHBoxLayout()
        layout.addLayout(bar)
        self.query = QLineEdit()
        self.query.setPlaceholderText("Поиск по объекту, моду или файлу")
        self.risk = QComboBox()
        self.risk.addItems(
            [
                "Все оценки",
                "CRITICAL",
                "HIGH",
                "MEDIUM",
                "COMPATIBILITY",
                "SAFE",
                "INFO",
            ]
        )
        self.category = QComboBox()
        self.category.addItem("Все типы")
        self.only = QCheckBox("Только проблемы")
        self.only.setChecked(True)
        self.muted = QCheckBox("Игнорируемые")
        self.count = QLabel()
        for widget in (
            self.query,
            self.risk,
            self.category,
            self.only,
            self.muted,
            self.count,
        ):
            bar.addWidget(widget)
        layout.addWidget(self.tree)
        self.setStyleSheet(
            "QCheckBox,QLabel{color:#ddd} QComboBox{background:#292c35;color:#eee;border:1px solid #444;border-radius:6px;padding:7px} QComboBox QAbstractItemView{background:#232630;color:#eee;selection-background-color:#2d7dff}"
        )
        self.query.textChanged.connect(self.apply)
        for combo in (self.risk, self.category):
            combo.currentIndexChanged.connect(self.apply)
        self.risk.currentTextChanged.connect(
            lambda t: (
                self.only.setChecked(False)
                if t in ("INFO", "SAFE", "COMPATIBILITY")
                else None
            )
        )
        self.category.currentTextChanged.connect(
            lambda t: (
                self.only.setChecked(False)
                if t in ("INFO", "SAFE", "COMPATIBILITY", "RECIPE")
                else None
            )
        )
        self.only.toggled.connect(self.apply)
        self.muted.toggled.connect(self.apply)
        self.cache = []

    def refresh(self):
        cats = set()
        self.cache = []
        for i in range(self.tree.topLevelItemCount()):
            node = self.tree.topLevelItem(i)
            c = node.data(0, Qt.UserRole)
            cats.add(c["category"])
            self.cache.append((node, c, (node.text(1) + " " + str(c)).casefold()))
        self.category.blockSignals(True)
        old = self.category.currentText()
        self.category.clear()
        self.category.addItems(["Все типы", *sorted(cats)])
        self.category.setCurrentText(old)
        self.category.blockSignals(False)
        self.apply()

    def apply(self, *args):
        q = self.query.text().casefold().strip()
        n = 0
        for node, c, text in self.cache:
            visible = (
                (c.get("ignore_key", c["uid"]) in self.ignored)
                == self.muted.isChecked()
                and (
                    self.muted.isChecked() or not self.only.isChecked() or c["risk"] > 0
                )
                and (
                    not self.risk.currentIndex()
                    or self.risk.currentText() == c["status"]
                )
                and (
                    not self.category.currentIndex()
                    or self.category.currentText() == c["category"]
                )
                and q in text
            )
            node.setHidden(not visible)
            n += int(visible)
        self.count.setText(str(n) + " / " + str(len(self.cache)))

    def toggle(self, c):
        self.ignored.symmetric_difference_update([c.get("ignore_key", c["uid"])])
        try:
            save_config({**load_config(), "ignored": sorted(self.ignored)})
        except OSError as exc:
            QMessageBox.warning(self, "Настройки", str(exc))
        self.apply()

    def export_html(self):
        if not self.host.report:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Отчёт", "pz_report.html", "HTML (*.html)"
        )
        if path:
            try:
                save_html(path, self.host.report, self.host.previous, self.ignored)
            except OSError as exc:
                QMessageBox.warning(self, "Ошибка записи", str(exc))

    def view(self, mode):
        r = self.host.report
        if not r:
            return
        if mode == "compare":
            if not self.host.previous:
                QMessageBox.information(
                    self, "Сравнение", "Выполните ещё одно сканирование в этом окне."
                )
                return
            content = comparison(self.host.previous, r)
        else:
            sc = r["scenarios"]
            data = {
                "Минимальные наборы": [sc["note"]],
                "Проверенные варианты": [v["mods"] for v in sc["checked"]],
                "Пропущено по лимиту": sc["skipped"],
                "Базовая игра": [
                    str(r["base_game"]["counts"])
                    if r["base_game"]["selected"]
                    else "Не выбрана"
                ],
                **r["base_game"]["groups"],
                "Внешние ссылки рецептов": r["craft"]["external"],
                "Возврат предметов": r["craft"]["returns"],
                "Сохраняемые инструменты": r["craft"]["kept_tools"],
                "Связи Lua": r["flow"]["graph"],
                "Число аргументов": r["flow"]["arity"],
                "Одинаковые файлы": r["assets"]["aliases"],
                "Внешние ресурсы": r["assets"]["external"],
            }
            content = "Внешние имена могут относиться к игре. Разное число аргументов допустимо в Lua.\n"
            for title, values in data.items():
                content += "\n" + title + " · " + str(len(values)) + "\n"
                content += (
                    "\n".join(k + " — " + ", ".join(v) for k, v in values.items())
                    if isinstance(values, dict)
                    else "\n".join(
                        " ↔ ".join(v) if isinstance(v, list) else v for v in values
                    )
                )
                content += "\n"
        dialog = QDialog(self)
        dialog.setWindowTitle(
            "Сравнение сканирований" if mode == "compare" else "Дополнительные проверки"
        )
        box = QVBoxLayout(dialog)
        text = QTextEdit()
        text.setReadOnly(True)
        text.setPlainText(content)
        search = QLineEdit()
        search.setPlaceholderText("Найти · Enter")

        def find_next():
            if not text.find(search.text()):
                text.moveCursor(text.textCursor().MoveOperation.Start)
                text.find(search.text())

        search.returnPressed.connect(find_next)
        box.addWidget(search)
        box.addWidget(text)
        dialog.resize(870, 580)
        dialog.exec()
