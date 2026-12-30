import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from core.engine import inspect_folder
from reports.html_report import comparison
from reports.snapshot import public_report


class Inspector106(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for k in "ABC":
            self.put(k + "/mod.info", "id=" + k)

    def put(self, name, value):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value, encoding="utf-8")
        return p

    def scan(self, order="A;B;C", **kw):
        return inspect_folder(
            self.root, self.put("private.ini", "Mods=" + order), **kw
        )[1]

    def copies(self):
        self.put(
            "A/media/lua/client/user.lua",
            'require "lib"\nfunction run(item) if item:getCategory() then save(item) end end',
        )
        for k in "AB":
            self.put(
                k + "/media/lua/client/lib.lua",
                "function save(items) return items:get(0) end",
            )
        self.put("C/media/lua/client/lib.lua", "--empty")

    def test_provider(self):
        self.copies()
        ids = set()
        for order in ["A", "A;B", "A;B;C", "C;B;A"]:
            r = self.scan(order)
            d = {c.get("rule"): c for c in r["diagnostics"]}
            ids.add(d["argument"]["uid"])
            self.assertEqual("availability" in d, "C" in order)
            if "C" in order:
                self.assertIn(
                    order.replace(";", " → "), d["availability"]["order_hint"]
                )
                self.assertEqual(set(d["availability"]["minimal"]), {"A", "C"})
        self.assertEqual(len(ids), 1)
        self.assertIn("Мод выключен", comparison(self.scan(), self.scan("A;B")))

    def test_scope(self):
        self.put(
            "A/media/lua/client/user.lua", 'require "lib"\nfunction run() save() end'
        )
        self.put("A/media/lua/client/lib.lua", "function save() end")
        self.put("A/media/lua/shared/lib.lua", "")
        self.assertFalse(
            any(c.get("rule") == "availability" for c in self.scan()["diagnostics"])
        )

    def test_method(self):
        s = "function C:grow(x,y) if x.state then return end end\nfunction C:pick(x)\nself.grow(x,nil)\nend"
        self.put("A/Test.lua", s)
        self.put("B/Test.lua", "function C:pick(x) return x end")
        c = self.scan("A")["diagnostics"][0]
        self.assertEqual(c["binding"], {"self": "x", "x": "nil", "y": "nil (пропущен)"})
        self.put("A/Test.lua", "\n" + s)
        r = self.scan()
        d = r["diagnostics"][0]
        self.assertEqual(c["uid"], d["uid"])
        self.assertNotEqual(c["ignore_key"], d["ignore_key"])
        self.assertEqual(d["minimal"], ["A"])
        self.put("A/Test.lua", s.replace("self.grow(x,nil)", "self:grow(x)"))
        self.assertIn("исправлено", comparison(r, self.scan()))

    def test_log(self):
        self.put(
            "A/Test.lua",
            "function check(x) return x.field end\nfunction run() check(nil) end",
        )
        log = self.put("private.log", "ERROR: Test.lua:2")
        a = self.scan()["diagnostics"][0]
        r = self.scan(console=log)
        b = r["diagnostics"][0]
        self.assertTrue(b["evidence"])
        self.assertEqual(a["status"], b["static_status"])
        data = json.dumps(public_report(r))
        self.assertNotIn("private", data)
        self.assertNotIn("Test.lua", data)
        self.assertFalse(Path(r["snapshot"]["mods"][0]["path"]).is_absolute())

    def test_game(self):
        self.put(
            "A/test.lua",
            'require "base"\nrequire "other"\nrequire(name)\nrequire "absent"',
        )
        self.put("B/media/lua/shared/other.lua", "")
        self.put("game/media/lua/shared/base.lua", "function base() end")
        self.put("game/media/scripts/a.txt", "module Base {item Test {Weight=1,}}")
        r = self.scan("A", game=self.root / "game", game_version="42")
        self.assertEqual(r["base_game"]["counts"]["items"], 1)
        self.assertEqual(len(r["base_game"]["groups"]), 4)

    def test_limit(self):
        self.copies()
        self.put("A/mod.info", "id=A\nrequire=B")
        self.assertTrue(self.scan(limit=0)["scenarios"]["skipped"])
        self.assertIn(
            ["A", "B"], [x["mods"] for x in self.scan()["scenarios"]["checked"]]
        )
