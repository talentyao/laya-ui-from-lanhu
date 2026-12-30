import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dynamic_ui import write_report, inspect_unit
from build_lh import Fixer, EDITOR_CODE


def node(name, typ, **props):
    return {"type": typ, "props": dict(name=name, **props)}


class DynamicTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.tree = node("Root", "Box", width=720, height=1280)
        self.kids = [node("goBtn", "Button", stateNum=1, width=80, height=40, skin="go.png"),
                     node("timeLb", "Label", text="12:30", fontSize=20)]
        self.tree["children"] = self.kids
        self.unit = dict(file="DemoView.lh", tree=self.tree)

    def reference(self):
        src = self.root / "src"
        src.mkdir()
        (src / "DemoView.generated.ts").write_text(
            "/** pages/demo/DemoView.lh */ public goBtn!: Laya.Button; public timeLb!: Laya.Label;")
        (src / "DemoView.ts").write_text("t.goBtn.on(CLICK); this.timeLb.text = timer;")
        pages = self.root / "assets/pages/demo"
        pages.mkdir(parents=True)
        obj = {"_$runtime":"res://example", "_$type":"Box", "width":720, "height":1280,
               "left":0, "right":0, "top":0, "bottom":0,
               "_$child":[{"name":n["props"]["name"], "_$type":n["type"], "_$var":True} for n in self.kids]}
        (pages / "DemoView.lh").write_text(json.dumps(obj))

    def test_no_brief_no_reference(self):
        before = json.dumps(self.unit)
        r = write_report(self.root, [self.unit], self.root/"specs.json", True)[0]
        self.assertEqual(before, json.dumps(self.unit))
        self.assertEqual(r["nodes"][1][1], "时间")
        self.assertTrue((self.root/"specs.dynamic.md").exists())

    def test_complete_contract_and_fix(self):
        self.reference()
        r = inspect_unit(self.root, self.unit, True)
        self.assertEqual(len(r["changes"]), 3)
        actual = {"_$child":[{},{}]}
        Fixer("").fix(actual, self.tree)
        self.assertTrue(all(c["_$var"] for c in actual["_$child"]))
        self.assertNotIn("_$runtime", actual)
        self.assertEqual(actual["bottom"], 0)

    def test_mismatch_does_not_bind(self):
        self.reference()
        self.kids[0]["type"] = "Prefab"
        r = inspect_unit(self.root, self.unit, True)
        self.assertFalse(r["changes"])
        self.assertIn("Prefab", r["review"][0])

    def test_ambiguous(self):
        self.reference()
        self.kids.append(node("timeLb", "Label"))
        self.assertFalse(inspect_unit(self.root, self.unit, True)["changes"])

    def test_hidden_list_state(self):
        li = node("rewards", "List")
        box = node("itemRender", "Box")
        box["children"] = [node("done", "Image", visible=False)]
        li["children"] = [box]
        self.kids.append(li)
        rows = inspect_unit(self.root, self.unit)["nodes"]
        self.assertIn(["/Root/rewards/itemRender/done", "模板隐藏态", "高", "复用时重置"], rows)

    def test_cleanup_targets_owned_only(self):
        self.assertIn("scene.deleteNode(owned)", EDITOR_CODE)
        self.assertNotIn("root.children", EDITOR_CODE)

    def test_prefab_over_list(self):
        from list_check import scan_unlinked
        pages = self.root / "assets/pages/common"
        pages.mkdir(parents=True)
        (pages/"Button1.lh").write_text('{"width":200,"height":73}')
        btn = node("inviteBtn", "Prefab", x=360, y=1084.5, anchorX=.5, anchorY=.5)
        btn["prefab_path"] = "pages/common/Button1.lh"
        self.tree["children"] = [node("friendList", "List", x=2, y=377, width=711, height=866), btn]
        above, _ = scan_unlinked(self.tree, "friendList", self.root)
        self.assertEqual(above[0]["rect"], (260,1048,460,1121))
        btn["props"]["visible"] = False
        self.assertFalse(scan_unlinked(self.tree, "friendList", self.root)[0])

    def test_compact_keeps_all_evidence(self):
        from dynamic_ui import compact
        self.reference()
        self.kids.append(node("backBtn", "Button"))
        report = inspect_unit(self.root, self.unit, True)
        summary = compact([report])
        for path, role, confidence, reason in report["nodes"]:
            for part in (path.removeprefix("/Root/"), role, confidence, reason):
                self.assertIn(part, summary)
        self.assertEqual(summary.count("核对点击范围"), 1)
        for finding in report["changes"] + report["review"]:
            self.assertIn(finding, summary)

    def test_scaled_viewport_and_template(self):
        import list_check as lc
        import render_check as rc
        from PIL import Image
        assets = self.root / "assets"
        assets.mkdir()
        Image.new("RGBA", (20,20), "#ee1155").save(assets / "test.png")
        item = {"_$type":"Box", "width":20,"height":20,"_$child":[
            {"_$type":"Image","width":20,"height":20,"skin":"test.png"}]}
        (assets/"Item.lh").write_text(json.dumps(item))
        (assets/"Item.lh.meta").write_text(json.dumps({"uuid":"item"}))
        view = {"_$child":[{"_$type":"List","name":"scaled","width":60,"height":20,
            "scaleX":0.5,"scaleY":0.5,"x":10,"repeatX":2,"repeatY":1,"spaceX":20,
            "_$child":[{"_$prefab":"item","width":20,"height":20}]}]}
        rect = lc.collect_lists(view)[0]
        self.assertEqual((rect["w"],rect["h"]),(30,10))
        im, _, missing = rc.render_lh(view, str(assets))
        self.assertFalse(missing)
        self.assertEqual(im.getpixel((12,4)),(238,17,85))
        self.assertNotEqual(im.getpixel((25,4)),(238,17,85))
        self.assertEqual(im.getpixel((32,4)),(238,17,85))
