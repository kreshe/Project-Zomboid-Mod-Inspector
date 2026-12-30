import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.engine import inspect_folder


class Inspector104(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for k in "ab":
            self.write(f"{k}/mod.info", f"id={k}")

    def write(self, rel, value):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(value, encoding="utf-8")
        return p

    def scan(self, log=None):
        return inspect_folder(self.root, console=log)[1]

    def farm(self, call):
        self.write(
            "a/media/lua/Test.lua",
            "function C:grow(x,y) if x.state then return end end\nfunction C:pick(x)\n"
            + call
            + "\nend",
        )

    def test_dot(self):
        self.farm("self.grow(x,nil)")
        self.assertEqual(self.scan()["diagnostics"][0]["status"], "CRITICAL")

    def test_explicit_self(self):
        self.farm("self.grow(self,x,nil)")
        self.assertFalse(self.scan()["diagnostics"])

    def test_colon(self):
        self.farm("self:grow(x,nil)")
        self.assertFalse(self.scan()["diagnostics"])

    def test_event(self):
        for k in "ab":
            self.write(
                k + "/ev.lua",
                f"function init() print('{k}') end\nEvents.OnGameStart.Add(init)",
            )
        self.assertEqual(self.scan()["lua"][0]["status"], "INFO")

    def test_unknown(self):
        self.write(
            "a/test.lua",
            'require "Z"\nEvents.OnGameStart.Add(missingHandler)\nunknownCall()',
        )
        r = self.scan()
        self.assertEqual(r["diagnostics"][0]["name"], "missingHandler")
        self.assertIn("unknownCall", r["references"]["external_calls"])
        self.assertIn("z", r["references"]["external_requires"])

    def test_empty_override(self):
        self.write("a/mod.info", "id=a\nrequire=b")
        self.write("a/a.lua", 'require "b"\nfunction init() end')
        self.write("b/b.lua", "function init() print(1) end")
        self.assertEqual(self.scan()["lua"][0]["status"], "COMPATIBILITY")

    def test_log_match(self):
        self.farm("self.grow(x,nil)")
        p = self.write(
            "console.txt", "ERROR: Lua\nfunction: pick -- file: Test.lua line # 3\n"
        )
        r = self.scan(p)
        self.assertEqual(r["diagnostics"][0]["evidence"], ["console.txt:2"])
        self.assertFalse(r["log"])

    def test_ambiguous(self):
        for k in "ab":
            self.write(k + "/common.lua", "--empty")
        p = self.write("console.txt", "ERROR: common.lua:2\nERROR: common.lua:2")
        c = self.scan(p)["log"][0]
        self.assertEqual(c["occurrences"], 2)
        self.assertIn("неоднозначно", c["reason"])

    def test_log_missing(self):
        p = self.write(
            "console.txt", "ERROR: attempt to call global 'missing' (a nil value)"
        )
        self.assertEqual(self.scan(p)["log"][0]["name"], "missing")

    def test_guid(self):
        for k in "ab":
            self.write(
                k + "/media/fileGuidTable.xml",
                f"<fileGuidTable><files><path>{k}</path><guid>Z</guid></files></fileGuidTable>",
            )
        self.assertEqual(self.scan()["files"][0]["status"], "HIGH")

    def test_perk(self):
        for k in "ab":
            self.write(k + "/media/perks.txt", f"perk {k} {{xp1=5,}}")
        self.assertEqual(self.scan()["files"][0]["status"], "SAFE")
        self.write("b/media/perks.txt", "perk a {xp1=9,}")
        self.assertEqual(self.scan()["files"][0]["status"], "HIGH")

    def test_model(self):
        for k in "ab":
            self.write(
                k + "/media/scripts/def.txt",
                f"module Base {{ model Z {{ mesh=Model,texture={k}, }} }}",
            )
            self.write(k + "/media/models_x/Model.fbx", k)
        r = self.scan()
        self.assertEqual(r["models"][0]["differences"], {"texture": ["a", "b"]})
        self.assertEqual(
            len(
                [
                    s
                    for s in next(c for c in r["files"] if c["file"].endswith(".fbx"))[
                        "details"
                    ]
                    if "Base.Z" in s
                ]
            ),
            2,
        )

    def test_fields(self):
        self.write(
            "a/media/scripts/a.txt", 'module M {item X { Name = "a,b", Weight = 4, }}'
        )
        self.write(
            "b/media/scripts/b.txt", 'module M {item X {Weight=4,/*x*/Name="a,b",}}'
        )
        self.assertEqual(self.scan()["items"][0]["status"], "SAFE")
        self.write(
            "b/media/scripts/b.txt", "module M {item X {Weight=6,Override=true,}}"
        )
        c = self.scan()["items"][0]
        self.assertEqual(c["status"], "COMPATIBILITY")
        self.assertEqual(c["differences"]["weight"], ["4", "6"])

    def test_structure(self):
        self.write("a/media/scripts/x.txt", "module M {} item X{} item Y{} }")
        r = self.scan()
        self.assertEqual(len(r["structure"]), 1)
        self.assertEqual(len(r["uncertain"]), 2)
        self.assertEqual(r["indexed_items"], 0)
