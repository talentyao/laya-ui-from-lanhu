import sys
import unittest
from pathlib import Path
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from ts_cards import promote_cards
from build_lh import _extract_item_units


def node(kind, x=0, y=0, width=0, height=0, kids=None, **attrs):
    n = dict(type=kind, props=dict(x=x, y=y, width=width, height=height, name=kind, **attrs))
    if kids:
        n["children"]=kids
    return n


def shop():
    result=[node("Image")]
    for i in range(5):
        price = node("Prefab") if i else node("Label", text="免费")
        if i:
            price.update(prefab_path="pages/common/CostIconText.lh", prefab="price")
        parts=[node("Image",width=100,height=140,skin="bg"), node("Label",text="商品"),
               node("Label",text="限购1"), price, node("Box")]
        if i==2:
            parts.append(node("Box",kids=[node("Label",text="八折")]))
        result.append(node("Box",i%3*104,i//3*142,100,140,parts))
    result.append(node("Box",210,144,96,136,[node("Image"),node("Image",skin="soldOut.png")]))
    return result


def reward():
    icon=dict(node("Prefab"),prefab="icon",prefab_path="pages/common/IconItem.lh")
    claim=node("Box",kids=[node("Image",skin="check")])
    strip=node("List",210,0,180,80,[icon],repeatX=2,repeatY=1)
    bar=node("Box",kids=[dict(node("Prefab"),prefab="bar")]+[node("Image",45+i*100,90,10,10) for i in range(4)])
    labels=[node("Box",5+i*100,110,90,25,[node("Image"),node("Label",text=str(i)+"人")]) for i in range(4)]
    selected=node("Box",100,0,100,90,[node("Box",10),node("Image"),node("Image",skin="redDot")])
    return [node("Box",10,0,80,80,[icon,claim]),strip,bar,*labels,selected]


class CardsTest(unittest.TestCase):
    def test_grid(self):
        nodes=shop()
        promote_cards(nodes,dict(lists=[]))
        self.assertEqual(len(nodes),2)
        ls=nodes[-1]
        self.assertEqual(ls["props"]["repeatX"],3)
        self.assertEqual(ls["props"]["spaceY"],2)
        self.assertEqual(len(ls["_cardStates"]),6)
        slots={c["props"]["name"]:c["props"] for c in ls["children"][0]["children"]}
        self.assertFalse(slots["boxSoldOut"]["visible"])
        self.assertFalse(slots["costItem"]["visible"])
        self.assertTrue(slots["labFree"]["visible"])
        before=deepcopy(nodes)
        promote_cards(nodes,dict(lists=[]))
        self.assertEqual(nodes,before)

    def test_uncertain_geometry(self):
        for change in [lambda ns:ns.pop(),lambda ns:ns[1]["props"].update(x=5),
                       lambda ns:ns[1]["children"].append(node("Button")),
                       lambda ns:ns[-1]["children"][1]["props"].update(skin="unknown"),
                       lambda ns:ns[2]["props"].update(visible=False)]:
            nodes=shop()
            change(nodes)
            before=deepcopy(nodes)
            promote_cards(nodes,dict(lists=[]))
            self.assertEqual(nodes,before)

    def test_nested(self):
        template=node("Box",width=400,height=150,kids=reward())
        template["props"]["name"]="itemRender"
        nodes=[node("List",kids=[template])]
        promote_cards(nodes,dict(lists=[]))
        ls=template["children"][-1]
        self.assertEqual(ls["props"]["scrollType"],1)
        self.assertEqual(ls["props"]["repeatX"],4)
        items,_=_extract_item_units([dict(file="DemoView.lh",tree=nodes[0])],"test")
        self.assertEqual(len(items),2)
        self.assertIs(items[1]["_list"],items[0]["tree"]["children"][-1])

    def test_keep_unmatched(self):
        kids=reward()
        kids[3]["props"]["x"]+=16
        before=deepcopy(kids)
        promote_cards([node("List",kids=kids)],dict(lists=[]))
        self.assertEqual(kids,before)

class PreviewTest(unittest.TestCase):
    def test_constraints_keep_anchor(self):
        from render_check import _fit_constraints
        n=dict(left=0,right=0,top=0,bottom=0,anchorX=.5,anchorY=.5)
        c=_fit_constraints(n,160,58)
        self.assertEqual((c["x"],c["y"]),(80,29))
        self.assertNotIn("x",n)

    def test_preview_does_not_modify_prefab(self):
        from ts_cards import card_preview
        nodes=shop()
        promote_cards(nodes,dict(lists=[]))
        spec=nodes[1]
        tmpl={"_$type":"Box","width":100,"height":140,
              "_$child":[{"name":n["props"]["name"]} for n in spec["children"][0]["children"]]}
        raw={"_$type":"List","repeatX":3,"repeatY":2,"_$child":[{"_$prefab":"id"}]}
        before=deepcopy((raw,tmpl))
        result=card_preview(spec,raw,lambda uid:tmpl)
        self.assertEqual((raw,tmpl),before)
        self.assertEqual(len(result["_$child"]),6)
        self.assertTrue(result["_$child"][-1]["_$child"][-1]["visible"])

    def test_build_order(self):
        from build_lh import _build_order
        child=node("List")
        parent=node("List",kids=[node("Box",kids=[child])])
        items=[{"_list":n} for n in (parent,child,node("List",x=10))]
        self.assertEqual(_build_order(items),[items[1],items[0],items[2]])
