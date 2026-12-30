from PySide6.QtWidgets import (
    QDialog,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
)


def show_details(parent, title, c):
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.resize(870, 500)
    box = QVBoxLayout(dialog)
    text = QTextEdit()
    text.setReadOnly(True)
    import os
    import subprocess
    from pathlib import Path

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (
        QComboBox,
        QHBoxLayout,
        QLabel,
        QMessageBox,
        QPushButton,
    )

    lines = [
        c["category"] + " · " + c["scope"] + " · " + c["confidence"],
        c.get("advice", ""),
        c["status"] + " · " + title,
        c.get("reason", ""),
        *c.get("details", []),
    ]
    lines.extend(f"{i}. {where}" for i, where in enumerate(c.get("locations", []), 1))
    lines.extend("Журнал: " + v for v in c.get("evidence", []))
    text.setPlainText("\n".join(lines))
    box.addWidget(text)
    diff = c.get("differences")
    if diff:
        width = len(next(iter(diff.values())))
        table = QTableWidget(len(diff), width + 1)
        table.setHorizontalHeaderLabels(
            ["Поле"] + [f"Источник {n + 1}" for n in range(width)]
        )
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.verticalHeader().hide()
        for row, (k, values) in enumerate(diff.items()):
            for col, val in enumerate([k, *values]):
                cell = QTableWidgetItem(val if val is not None else "—")
                cell.setToolTip(cell.text())
                table.setItem(row, col, cell)
        table.horizontalHeader().setSectionResizeMode(
            QHeaderView.Interactive if width > 3 else QHeaderView.Stretch
        )
        table.resizeRowsToContents()
        box.addWidget(table)
    if c.get("previews"):
        from analyzers.assets import image

        strip = QHBoxLayout()
        for i, path in enumerate(c["previews"][:4], 1):
            pic = QLabel()
            try:
                pic.setPixmap(
                    QPixmap.fromImage(image(Path(path))).scaled(
                        200, 165, Qt.KeepAspectRatio, Qt.SmoothTransformation
                    )
                )
            except (OSError, ValueError):
                pic.setText("Нет изображения")
            pic.setToolTip(f"{i}. {path}")
            strip.addWidget(pic)
        box.addLayout(strip)
    actions = QHBoxLayout()
    sources = c.get("sources", [])
    if sources:
        select = QComboBox()
        for i, path in enumerate(sources, 1):
            select.addItem(f"{i}. {Path(path).name}", path)
        opener = QPushButton("Открыть файл")

        def open_source():
            path = Path(select.currentData())
            try:
                if path.suffix.casefold() in (
                    ".lua",
                    ".txt",
                    ".info",
                    ".xml",
                    ".ini",
                    ".json",
                ):
                    subprocess.Popen(
                        [
                            str(
                                Path(os.environ["SystemRoot"])
                                / "System32"
                                / "notepad.exe"
                            ),
                            str(path),
                        ]
                    )
                elif path.suffix.lower() == ".png":
                    os.startfile(str(path))
                else:
                    os.startfile(str(path.parent))
            except OSError as exc:
                QMessageBox.warning(dialog, "Файл", str(exc))

        opener.clicked.connect(open_source)
        actions.addWidget(select)
        actions.addWidget(opener)
    actions.addStretch()
    ignore = QPushButton(
        "Вернуть"
        if c.get("ignore_key", c["uid"]) in parent.review.ignored
        else "Игнорировать"
    )

    def toggle():
        parent.review.toggle(c)
        dialog.accept()

    ignore.clicked.connect(toggle)
    actions.addWidget(ignore)
    box.addLayout(actions)
    dialog.exec()
