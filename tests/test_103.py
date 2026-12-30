import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from analyzers.script_analyzer import parse_script
from core.engine import inspect_folder
from core.steam import find_workshops


class Regression(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for mod in "AB":
            self.write(f"{mod}/mod.info", f"name=Same\nid={mod}")

    def write(self, rel, value):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value, encoding="utf-8")
        return p

    def scan(self):
        return inspect_folder(self.root)[1]

    def test_steam(self):
        dirs = [
            "steamapps/workshop/content/108600",
            "steamapps/common/ProjectZomboid/steamapps/workshop/content/108600",
        ]
        for d in dirs:
            self.write(f"{d}/123/mod.info", "id=A")
        with patch("core.steam.get_steam_path", return_value=self.root):
            self.assertEqual(find_workshops(), [self.root / d for d in dirs])

    def test_text(self):
        p = self.write(
            "A/media/scripts/a.txt",
            """module Books {
        item A {DisplayName=Farmer's Diary,}
        /* item Missing { /* } */ } */
        item B {DisplayName=Don't Panic,}
        item C {DisplayName="} item Fake {",}
        }""",
        )
        defs, issues = parse_script(p)
        self.assertEqual(issues, [])
        self.assertEqual(
            [(n, i) for n, i, _ in defs],
            [("Books.A", 2), ("Books.B", 4), ("Books.C", 5)],
        )

    def test_scopes(self):
        self.write("A/media/scripts/a.txt", "module HC { item X {} }\nitem Y {}\n}")
        mods, r = inspect_folder(self.root)
        self.assertNotIn("HC.Y", mods[0].item_ids)
        self.assertEqual(len(mods[0].uncertain), 1)
        self.assertEqual(len(r["structure"]), 1)
        self.assertIn(":3", r["structure"][0]["locations"][1])

    def test_unclosed(self):
        self.write("A/media/scripts/a.txt", "module HC { /* oops")
        self.assertEqual(len(self.scan()["structure"][0]["locations"]), 2)

    def test_internal(self):
        self.write(
            "A/media/scripts/a.txt", "module M {\nitem Y {}\nitem Y {Weight=3,}}"
        )
        r = self.scan()
        self.assertEqual(len(r["internal"]), 1)
        self.assertEqual(len(r["internal"][0]["locations"]), 2)
        self.assertFalse(r["items"])

    def test_globals(self):
        for mod in "AB":
            self.write(
                f"{mod}/main.lua",
                f"""local function private() end
local hidden = function() end
local t={{
field = function() end
}}
-- function comment() end
function test() if true then print('{mod}') end end
foo = function() end""",
            )
        matches = {c["function"]: c for c in self.scan()["lua"]}
        self.assertEqual(set(matches), {"test", "foo"})
        self.assertEqual(matches["foo"]["risk"], 0)
        self.assertGreater(matches["test"]["risk"], 0)

    def test_files(self):
        for mod in "AB":
            self.write(f"{mod}/media/shared.lua", "" if mod == "A" else "x=2")
            self.write(f"{mod}/media/a.txt", "abc")
        r = self.scan()
        self.assertEqual([f["variants"] for f in r["files"]], [2, 1])
        self.assertEqual(r["files"][1]["risk"], 0)

    def test_evidence(self):
        for mod in "AB":
            self.write(
                f"{mod}/media/scripts/{mod}.txt",
                f"module Test {{item X {{Icon={mod},}}}}",
            )
        self.write("A/main.lua", '-- getActivatedMods():contains("B")')
        self.assertEqual(self.scan()["items"][0]["status"], "INFO")
        self.write("A/main.lua", 'if getActivatedMods():contains("B") then end')
        self.assertEqual(self.scan()["items"][0]["status"], "INFO")

    def test_high_risk(self):
        for mod in "AB":
            self.write(
                f"{mod}/test.lua",
                f"function ISInventoryPage:render() print('{mod}') end",
            )
        self.assertEqual(self.scan()["lua"][0]["status"], "HIGH")

    def test_dependency_lines(self):
        self.write("A/mod.info", "id=A\nrequire=Z")
        self.assertTrue(
            self.scan()["missing"][0]["locations"][0].endswith("mod.info:2")
        )
