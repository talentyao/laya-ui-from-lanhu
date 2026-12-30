import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dynamic_ui import compact, layout_checks


class LayoutTest(unittest.TestCase):
    def test_partial_grid_and_overlay(self):
        cards = [dict(type="Box", props=dict(x=i%4*177, y=i//4*260, width=170, height=252),
                      children=[dict(type="Label", props=dict(text=t)) for t in ("名称", "限购", str(i))])
                 for i in range(7)]
        root = dict(type="Box", props={}, children=cards)
        self.assertIn("4 列 2 行", next(layout_checks(root)))
        for c in cards:
            c["props"]["y"] = 0
        self.assertEqual([], list(layout_checks(root)))

    def test_nested_scroll(self):
        inner = dict(type="List", props=dict(name="reward", repeatX=3, repeatY=1, scrollType=2))
        outer = dict(type="List", props=dict(name="task"), children=[inner])
        self.assertIn("/task/reward", next(layout_checks(outer)))
        inner["props"]["scrollType"] = 1
        self.assertEqual([], list(layout_checks(outer)))

    def test_common_check_only_once(self):
        reports = [dict(file=f, nodes=[], reference=None, review=["common", f+" only"], changes=[])
                   for f in ("one", "two")]
        text = compact(reports)
        self.assertEqual(text.count("common"), 1)
        self.assertIn("two only", text)
        self.assertIn("one only", text)
