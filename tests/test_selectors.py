"""Synthetic fixtures only. No private design or game files are needed."""
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import ts_config as C
from ts_selectors import promote_selectors, sample_view


def label(text, x, y):
    return dict(type="Label", props=dict(name="txt", x=x, y=y, text=text,
                                        width=48, height=22, anchorY=.5))


class SelectorTests(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.ctx = SimpleNamespace(project=root.name)
        self.rule = C.STYLES["selector"]
        self.assets = Path(root.name) / "assets"
        for key in ["background", "arrow"]:
            f = self.assets / self.rule[key]
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
        self.box = dict(type="Box", props=dict(name="priorities", x=16, y=50,
                                               width=400, height=226), children=[])
        self.raw = dict(type="container", x=16, y=50, width=400, height=226, children=[])
        for i, value in enumerate(["A", "B", "C", "D"]):
            y = 60*i
            self.raw["children"].extend([
                dict(type="shape", x=100, y=50+y, width=310, height=40),
                dict(type="unknown", x=360, y=57+y, width=33, height=25)])
            self.box["children"].extend([label("Order"+str(i+1),0,y+20),label(value,102,y+20)])
        self.stats = {"lists":[]}

    def apply(self):
        promote_selectors([self.box],[self.raw],self.ctx,self.stats)

    def test_four_rows_preserve_values(self):
        self.apply()
        ls, = self.box["children"]
        self.assertEqual(ls["props"]["repeatY"],4)
        self.assertEqual(ls["props"]["spaceY"],20)
        self.assertEqual([r["labSelect"] for r in ls["_samples"]],list("ABCD"))
        self.assertNotIn("_samples",ls["props"])

    def test_overlay_does_not_swallow_last_value(self):
        value = self.box["children"].pop()
        value["props"].update(x=18,y=90)
        def image(skin,x,y,w,h):
            return dict(type="Image",props=dict(skin=skin,width=w,height=h,x=x,y=y))
        children=[value,image(self.rule["popup"],0,0,310,120)]
        children.extend(label("Option"+str(i),18,20+40*i) for i in range(3))
        children.append(image(self.rule["check"],250,50,20,20))
        self.box["children"].append(dict(type="Box",props=dict(x=84,y=110),children=children))
        self.apply()
        ls,overlay = self.box["children"]
        self.assertEqual(ls["_samples"][-1]["labSelect"],"D")
        opts = overlay["children"][1]
        self.assertEqual([v["imgChecked"] for v in opts["_samples"]],[False,True,False])

    def unchanged(self):
        old = deepcopy(self.box)
        self.apply()
        self.assertEqual(old,self.box)
        self.assertEqual(self.stats["lists"],[])

    def test_irregular(self):
        self.raw["children"][2]["y"]+=12
        self.unchanged()

    def test_missing_arrow(self):
        self.raw["children"].pop()
        self.unchanged()

    def test_unrelated_text(self):
        self.box["children"][2]["props"]["text"]="Unknown"
        self.unchanged()

    def test_missing_skin(self):
        (self.assets/self.rule["arrow"]).unlink()
        self.unchanged()

    def test_no_group(self):
        with patch.object(C,"AUTO_GROUP",False):
            self.unchanged()

    def test_never_discard_extra_node(self):
        self.box["children"].append(dict(type="Button",props=dict(name="extra")))
        self.unchanged()

    def test_simulation_never_mutates_template(self):
        self.apply()
        spec = self.box["children"][0]
        item = {"_$type":"Box","height":40,"_$child":[
            {"_$type":"Label","name":k,"text":"initial"} for k in ["labName","labSelect"]]}
        view = {"_$type":"List","repeatY":4,"spaceY":20,"_$child":[{"_$prefab":"item"}]}
        snap = deepcopy((view,item))
        result = sample_view({"tree":spec},view,lambda uid:item)
        self.assertEqual((view,item),snap)
        row = result["_$child"][-1]
        self.assertEqual(row["y"],180)
        self.assertEqual(row["_$child"][1]["text"],"D")
        self.assertIsNone(sample_view({"tree":spec},view,lambda uid:None))
