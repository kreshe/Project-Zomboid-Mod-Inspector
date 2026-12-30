import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from core.engine import inspect_folder
from core.indexer import index_mod
from reports.json_report import save_json_report
from ui.main_window import MainWindow


class Release(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def write(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def pair(self):
        for mid in ("A", "B"):
            self.write(f"{mid}/mod.info", "name=Same\nid=" + mid)
            self.write(
                f"{mid}/main.lua",
                "--[=[function C:render() end]=]\nISInventoryPage.render = function() end",
            )

    def test_risk(self):
        self.pair()
        mods, r = inspect_folder(self.root)
        self.assertEqual(len(r["lua"]), 1)
        self.assertEqual(r["lua"][0]["risk"], 0)  # identical bodies
        self.assertEqual(len(r["lua"][0]["mods"]), 2)
        self.assertTrue(r["lua"][0]["locations"][0].endswith(":2"))
        self.assertEqual(len(index_mod(mods[0]).lua_functions), 1)

    def test_modules(self):
        self.pair()
        for mid in "AB":
            self.write(
                f"{mid}/media/scripts/a.txt",
                f"module {mid} {{ item Foo {{}} }} module Base {{ item XY {{}} /* item Fake {{}} */ }}",
            )
        _, r = inspect_folder(self.root)
        self.assertEqual([x["item"] for x in r["items"]], ["Base.XY"])

    def test_build(self):
        for ver in ("41", "42", "42.10"):
            self.write(f"1/mods/A/{ver}/mod.info", "id=A")
            self.write(f"1/mods/A/{ver}/media/main.lua", "function A:render() end")
        self.write("1/mods/A/common/media/main.lua", "function B:render() end")
        self.write("1/mods/A/common/media/shared.lua", "function C:render() end")
        for build, expected in [(None, "42.10"), ("41", "41"), ("42", "42.10")]:
            mods, _ = inspect_folder(self.root, build=build)
            self.assertEqual(len(mods), 1)
            self.assertEqual(mods[0].path.name, expected)
            self.assertCountEqual(
                [f.class_name for f in mods[0].lua_functions], ["A", "C"]
            )

    def test_profile(self):
        self.pair()
        self.write("A/mod.info", "id=A\nrequire=B")
        ini = self.write("server.ini", "\ufeffMods=\\A;\\C\nWorkshopItems=A;C")
        _, r = inspect_folder(self.root, ini)
        self.assertEqual(r["lua"], [])
        self.assertEqual(r["server"]["missing_mods"], ["C"])
        self.assertEqual(r["server"]["missing_workshop"], ["C"])
        self.assertEqual(r["missing"][0]["dependency"], "B")
        self.assertEqual(inspect_folder(self.root)[1]["order"], [])
        out = self.root / "report.json"
        save_json_report(out, r)
        self.assertEqual(json.loads(out.read_text(encoding="utf8"))["version"], "1.0.6")

    def test_duplicate(self):
        self.pair()
        self.write("B/mod.info", "id=A")
        self.assertEqual(len(inspect_folder(self.root)[1]["duplicates"]), 1)

    def test_invalid_ini(self):
        with self.assertRaises(ValueError):
            inspect_folder(self.root, self.write("bad.ini", ""))

    def test_window(self):
        app = QApplication.instance() or QApplication([])
        self.pair()
        for mid in "AB":
            self.write(
                f"{mid}/media/scripts/a.txt",
                "module Base {" + "".join(f"item X{i} {{}}" for i in range(175)) + "}",
            )
        w = MainWindow(False)
        w.show()
        w.workshop_path = self.root
        w.build = None

        def wait():
            until = monotonic() + 10
            while (w.worker or not w.options.isEnabled()) and monotonic() < until:
                app.processEvents()
                QTest.qWait(5)
            self.assertTrue(w.options.isEnabled())

        try:
            self.assertEqual(w.tabs.count(), 3)
            for _ in range(2):
                w.scan_btn.click()
                wait()
                self.assertEqual(w.progress.value(), 100, w.log.toPlainText())
                self.assertEqual(w.conflicts.topLevelItemCount(), 177)
                self.assertIn(
                    "LUA", [w.conflicts.topLevelItem(i).text(0) for i in range(177)]
                )
                w.mods.sortItems(1, Qt.DescendingOrder)
                for i in range(2):
                    self.assertEqual(
                        w.mods.item(i, 0).data(Qt.UserRole).mod_id,
                        w.mods.item(i, 1).text(),
                    )
            w.server = self.write("p.ini", "Mods=A")
            w.start_scan()
            wait()
            self.assertEqual(w.conflicts.topLevelItemCount(), 0)
            w.start_scan()
            w.start_scan()
            wait()
            self.assertEqual(w.progress.value(), 0)
        finally:
            w.close()
