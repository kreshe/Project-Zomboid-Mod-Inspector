import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from core.config import load_config
from core.engine import inspect_folder
from reports.html_report import comparison, save_html
from ui.main_window import MainWindow
from ui.results import nodes


class Inspector105(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for mod in "AB":
            self.put(mod + "/mod.info", "id=" + mod)

    def put(self, rel, value):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")
        return path

    def script(self, mod, body):
        self.put(mod + "/media/scripts/" + mod + ".txt", "module Z { " + body + " }")

    def scan(self, profile=None):
        return inspect_folder(self.root, profile)[1]

    def test_return(self):
        self.script(
            "A", "item X {ReplaceOnUse=Z.Empty,} recipe R {keep Hammer, X, Result:Z.Y,}"
        )
        data = self.scan()["craft"]
        self.assertIn("Hammer", data["kept_tools"])
        self.assertIn("Возврат · Z.Empty", data["external"])
        self.assertIn("Результат · Z.Y", data["external"])

    def test_duplicates(self):
        for mod in "AB":
            self.script(mod, "recipe T { A, Result:Z." + mod + ",}")
        self.assertEqual(self.scan()["recipes"][0]["status"], "MEDIUM")
        self.script("B", "recipe T { A, Result:Z.A,}")
        self.assertEqual(self.scan()["recipes"][0]["status"], "SAFE")

    def test_disabled(self):
        self.script("B", "item X {}")
        self.script("A", "recipe T { Z.X, Result:Z.X, OnCreate:custom, }")
        self.put("B/main.lua", "function custom() end")
        c = self.scan(self.put("test.ini", "Mods=A"))["recipes"][0]
        self.assertEqual(c["risk"], 70)
        for title in ("Обработчик", "Ингредиент", "Результат"):
            self.assertIn(title, c["reason"])

    def test_craft(self):
        self.script(
            "A",
            "craftRecipe Create { inputs { item 1 [Base.Tool] mode:keep, } outputs { item 1 Z.Output, } }",
        )
        self.assertEqual(self.scan()["craft"]["total"], 1)

    def test_resource(self):
        self.script("A", "model K {mesh=Kit,}")
        self.put("B/media/models_X/Kit.fbx", "mesh")
        c = self.scan(self.put("s.ini", "Mods=A"))["diagnostics"][0]
        self.assertEqual(c["category"], "VISUAL")

    def test_equivalent(self):
        for mod in "AB":
            self.script(mod, "model K {mesh=" + mod + ",scale=1,}")
            self.put(mod + "/media/models_X/" + mod + ".fbx", "same")
        r = self.scan()
        self.assertEqual(r["models"][0]["status"], "SAFE")
        self.assertEqual(len(r["assets"]["aliases"]), 1)

    def test_png(self):
        for mod, color in zip("AB", [0xFF0000FF, 0xFFFF0000]):
            p = self.put(mod + "/media/textures/x.png", "")
            pic = QImage(2, 2, QImage.Format_ARGB32)
            pic.fill(color)
            self.assertTrue(pic.save(str(p)))
        c = self.scan()["files"][0]
        self.assertIn("4 из 4", c["details"][-1])
        self.assertEqual(c["status"], "INFO")

    def test_fields(self):
        self.script("A", "item X {Icon=A,Icon=A,}")
        self.script("B", "item X {Icon=A,}")
        self.assertEqual(self.scan()["items"][0]["differences"], {})

    def test_flow(self):
        self.put(
            "A/main.lua",
            "function check(x) return x.field end\nfunction run() check(nil) end",
        )
        r = self.scan()
        self.assertEqual(r["flow"]["graph"]["run"], ["check"])
        self.assertIn("nil", r["diagnostics"][0]["reason"])

    def test_nested(self):
        self.put(
            "A/main.lua",
            "function save(items,y) return items:get(0) end\nfunction run(item) if item:getCategory() then save(item,getPlayer()) end end",
        )
        self.assertIn("коллекцию", self.scan()["diagnostics"][0]["reason"])

    def test_source(self):
        self.put(
            "A/main.lua",
            "function C:g(x,y) if x.state then return end end\nfunction C:h(x) self.g(x,nil) end",
        )
        self.put("B/other.lua", "function C:h(x) end")
        self.assertEqual(self.scan()["lua"][0]["isolated_mods"], ["A"])

    def test_compare(self):
        old = self.scan()
        self.script("A", "item X {Weight=2,} item X {Weight=1,}")
        r = self.scan()
        self.assertIn("Z.X", comparison(old, r))
        r["warnings"] = ["<script>test</script>"]
        save_html(self.root / "r.html", r, old)
        self.assertIn(
            "&lt;script&gt;", (self.root / "r.html").read_text(encoding="utf-8")
        )

    def test_ignore(self):
        app = QApplication.instance() or QApplication([])
        self.script("A", "item X {Weight=2,} item X {Weight=1,}")
        r = self.scan()
        with patch("core.config.CONFIG_FILE", self.root / "test.json"):
            win = MainWindow(False)
            win.conflicts.addTopLevelItems(list(nodes(r)))
            win.review.refresh()
            win.review.toggle(r["internal"][0])
            self.assertTrue(win.conflicts.topLevelItem(0).isHidden())
            self.assertEqual(len(load_config()["ignored"]), 1)
            win.review.muted.setChecked(True)
            self.assertFalse(win.conflicts.topLevelItem(0).isHidden())
            win.close()
            app.processEvents()
