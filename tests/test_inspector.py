"""Run from the project root: python -m unittest discover."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from analyzers.server import analyze_server
from core.engine import ModChecker
from core.indexer import index_mod
from core.models import ModInfo
from core.scanner import scan_workshop


class InspectorTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def mod(self, wid, name, lua="", metadata=""):
        path = self.root / wid / "mods" / name
        path.mkdir(parents=True)
        (path / "mod.info").write_text(
            metadata or f"id={name}\nname={name}", encoding="utf8"
        )
        (path / "main.lua").write_text(lua, encoding="utf8")

    def report(self):
        return ModChecker([index_mod(m) for m in scan_workshop(self.root)]).run()

    def test_two_mods_one_publication(self):
        self.mod("1", "A")
        self.mod("1", "B")
        self.assertCountEqual([m.mod_id for m in scan_workshop(self.root)], ["A", "B"])

    def test_one_owner(self):
        self.mod("1", "A", "function X:render() end\n" * 2)
        self.assertEqual(self.report()["lua"], [])

    def test_comment(self):
        self.mod("1", "A", "-- function X:render() end")
        self.mod("2", "B", "function X:render() end")
        self.assertEqual(self.report()["lua"], [])

    def test_dot_method(self):
        for name in "AB":
            self.mod(name, name, "function X.render(self) end")
        self.assertEqual(len(self.report()["lua"]), 1)

    def test_colon_method(self):
        for name in "AB":
            self.mod(name, name, "function X:render() end")
        self.assertEqual(len(self.report()["lua"]), 1)

    def test_metadata(self):
        self.mod("1", "A", metadata="\ufeffid = A\nname = Alpha")
        self.assertEqual(scan_workshop(self.root)[0].mod_id, "A")

    def test_missing_dependency(self):
        self.mod("1", "A", metadata="id=A\nname=A\nrequire=B")
        self.assertEqual(self.report()["missing"][0]["dependency"], "B")

    def test_server_order(self):
        mods = [
            ModInfo(mod_id="B", name="B"),
            ModInfo(mod_id="A", name="A", dependencies=["B"]),
        ]
        ini = self.root / "server.ini"
        ini.write_text("Mods=B;A", encoding="utf8")
        self.assertFalse(analyze_server(ini, mods)["order"])
        ini.write_text("Mods=A;B", encoding="utf8")
        self.assertTrue(analyze_server(ini, mods)["order"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
