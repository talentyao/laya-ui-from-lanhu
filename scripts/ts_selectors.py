"""Recover repeated select rows after geometric grouping. Keep overlays separate."""
from copy import deepcopy
from pathlib import Path
import re

import ts_config as C


def _raw_groups(nodes):
    for n in nodes:
        if n.get("type") == "container" and n.get("visible", True):
            yield n
            yield from _raw_groups(n.get("children", []))


def _label(node, name, x, y):
    props = dict(node["props"], name=name, x=x, y=y, anchorX=0, anchorY=.5, align="left")
    return {"type": "Label", "props": props, "_export": True}


def _list(name, x, y, w, h, pitch, children, values, scroll=False):
    template = {"type": "Box", "props": dict(name=C.NAMING["template_name"], x=0, y=0,
                width=w, height=h), "children": children}
    # Data examples stay outside props. The editor never receives them as node attributes.
    return {"type": "List", "props": dict(name=name, x=x, y=y, width=w,
            height=h+pitch*(len(values)-1), repeatX=1, repeatY=len(values),
            spaceX=0, spaceY=pitch-h, scrollType=2 if scroll else 0,
            _comp=deepcopy(C.ITEM_LIST_COMP)), "children":[template], "_samples":values, "_export":True}


def _regular(ys, tolerance):
    pitch = round((ys[-1]-ys[0])/(len(ys)-1))
    if pitch > 0 and all(abs(y-ys[0]-i*pitch) <= tolerance for i,y in enumerate(ys)):
        return pitch


def _menu(menu, rule, geom):
    children = menu["children"]
    bg = next((i for i,n in enumerate(children) if n["type"] == "Image"), None)
    if bg is None or any(n["type"] != "Label" for n in children[:bg]):
        return
    image = children[bg]
    if image["props"].get("skin") != rule["popup"]:
        return
    options, marks = [], []
    for n in children[bg+1:]:
        if n["type"] == "Label":
            options.append(n)
        elif n["type"] == "Image" and n["props"].get("skin") == rule["check"]:
            marks.append(n)
        else:
            return
    if len(options) < geom["min_rows"] or not marks:
        return
    options.sort(key=lambda n:n["props"]["y"])
    ys = [n["props"]["y"] for n in options]
    pitch = _regular(ys, geom["tolerance"])
    w,h = (image["props"][k] for k in ("width","height"))
    if not pitch or pitch*len(ys) > h or any(n["props"]["height"] > pitch for n in options):
        return
    xs = [n["props"]["x"]-n["props"]["width"]*n["props"].get("anchorX",0) for n in options]
    if max(xs)-min(xs) > geom["tolerance"]:
        return
    checked = set()
    for n in marks:
        p = n["props"]
        nearest = [i for i,y in enumerate(ys) if abs(p["y"]+p["height"]/2-y) <= geom["tolerance"]]
        if len(nearest)!=1 or nearest[0] in checked or p["height"]>pitch or p["x"]<w/2:
            return
        checked.add(nearest[0])
    tick = deepcopy(marks[0])
    tick["_export"] = True
    tick["props"].update(name="imgChecked", visible=False, y=(pitch-tick["props"]["height"])/2)
    values = [dict(labOption=n["props"]["text"], imgChecked=i in checked) for i,n in enumerate(options)]
    items = [_label(options[0],"labOption",round(xs[0]),pitch/2),tick]
    ls = _list("listOptions",0,(h-pitch*len(ys))/2,w,pitch,pitch,items,values,True)
    return dict(menu, props=dict(menu["props"], name="boxDrop"), children=[image,ls], _export=True),children[:bg]


def _match(box, raw, rule, geom):
    tol = geom["tolerance"]
    ox,oy = raw["x"],raw["y"]
    layers = [n for n in raw.get("children",[]) if n.get("visible",True)]
    frames = sorted([n for n in layers if n.get("type")=="shape" and
                     n["width"] >= n["height"]*geom["aspect"] and n["height"]>=geom["min_height"]],
                    key=lambda n:n["y"])
    if len(frames)<geom["min_rows"]:
        return
    f = frames[0]
    pitch = _regular([n["y"] for n in frames],tol)
    if not pitch or pitch < f["height"] or any(abs(n[k]-f[k])>tol for n in frames for k in ("x","width","height")):
        return
    children = box.get("children",[])
    labels = [(n,0,0) for n in children if n["type"]=="Label"]
    others = [n for n in children if n["type"]!="Label"]
    overlay = []
    if others:
        if len(others)!=1 or others[0]["type"]!="Box":
            return
        result = _menu(others[0],rule,geom)
        if not result:
            return
        menu, underneath = result
        overlay = [menu]
        labels.extend((n,menu["props"]["x"],menu["props"]["y"]) for n in underneath)
    if len(labels)!=2*len(frames) or any(n.get("children") or n["props"].get("visible") is False for n,_,_ in labels):
        return
    rows = []
    for frame in frames:
        cy = frame["y"]+frame["height"]/2
        aligned = [(n,ox+x+n["props"]["x"]-n["props"]["width"]*n["props"].get("anchorX",0))
                   for n,x,y in labels if abs(oy+y+n["props"]["y"]-cy)<=tol]
        if len(aligned)!=2:
            return
        (title,tx),(value,vx)=sorted(aligned,key=lambda a:a[1])
        arrows = [n for n in layers if n.get("type")=="unknown" and
                  abs(n["width"]-rule["arrow_size"][0])<=tol and abs(n["height"]-rule["arrow_size"][1])<=tol
                  and abs(n["y"]+n["height"]/2-cy)<=tol
                  and frame["x"]+frame["width"]*.5<n["x"]<=frame["x"]+frame["width"]-n["width"]]
        if len(arrows)!=1 or abs(tx-ox)>tol or not frame["x"]<=vx<arrows[0]["x"]:
            return
        rows.append((title,value,vx,arrows[0]))
    titles=[re.fullmatch(r"(.+?)([0-9]+)",r[0]["props"]["text"]) for r in rows]
    if not all(titles) or len({m[1] for m in titles})!=1 or [int(m[2]) for m in titles]!=list(range(1,len(rows)+1)):
        return
    title,value,vx,arrow=rows[0]
    if any(abs(x-vx)>tol or abs(a["x"]-arrow["x"])>tol for _,_,x,a in rows):
        return
    h=f["height"]
    bg={"type":"Image","props":dict(name="imgBg",x=f["x"]-ox,y=0,width=f["width"],height=h,
                                    skin=rule["background"],sizeGrid=rule["size_grid"]),"_export":True}
    icon={"type":"Image","props":dict(name="imgArrow",x=arrow["x"]-ox,y=(h-arrow["height"])/2,
                                      width=arrow["width"],height=arrow["height"],skin=rule["arrow"])}
    template=[_label(title,"labName",0,h/2),bg,_label(value,"labSelect",vx-ox,h/2),icon]
    values=[dict(labName=t["props"]["text"],labSelect=v["props"]["text"]) for t,v,_,_ in rows]
    ls=_list("listComboBox",0,f["y"]-oy,raw["width"],h,pitch,template,values)
    return [ls]+overlay


def promote_selectors(kids, nodes, ctx, stats):
    rule=C.STYLES.get("selector")
    geom=C.GEOM.get("selector")
    if not rule or not geom or not C.AUTO_GROUP or not rule.get("enabled",True):
        return
    groups=[g for g in _raw_groups(nodes) if sum(n.get("type")=="shape" for n in g.get("children",[]))>=geom["min_rows"]]
    if not groups or not getattr(ctx, "project", None) or not all((Path(ctx.project)/"assets"/rule[k]).is_file() for k in ("background","arrow")):
        return
    promoted = []
    for box in kids:
        if box["type"]!="Box":
            continue
        p=box["props"]
        candidates=[g for g in groups if all(abs(g[k]-p.get(k,0))<=geom["tolerance"] for k in ("x","y","width","height"))]
        if len(candidates)!=1:
            continue
        result=_match(box,candidates[0],rule,geom)
        if result:
            promoted.append((box,result))
    # Do not introduce ambiguous exported field names in multi-form views.
    if len(promoted)!=1:
        return
    box,result=promoted[0]
    def occupied(nodes):
        for n in nodes:
            if n is box:
                continue
            if n["props"].get("name") in {"listComboBox","boxDrop","listOptions"}:
                return True
            if occupied(n.get("children",[])):
                return True
        return False
    if occupied(kids):
        return
    box["children"]=result
    lists = [result[0]]
    if len(result)>1:
        lists.append(result[1]["children"][1])
    for ls in lists:
        stats["lists"].append("%s ×%d"%(ls["props"]["name"],len(ls["_samples"])))
    stats.setdefault("list_notes",[]).append(
        "编号行、等距输入框及箭头对齐。样式引用 %s 和 %s。逐行设计值见 _samples，需业务赋值。"
        % (rule["background"],rule["arrow"]))

def sample_view(unit, actual, resolve):
    """Expand only sampled list templates in a temporary offline tree, never in .lh."""
    def sampled(n):
        return bool(n.get("_samples")) or any(sampled(c) for c in n.get("children", []))

    if not sampled(unit["tree"]):
        return None
    result = deepcopy(actual)
    count = 0

    def visit(spec, node):
        nonlocal count
        data = spec.get("_samples")
        if data and spec["type"] == "List" and node.get("_$type") == "List":
            children = node.get("_$child", [])
            if len(children) != 1 or node.get("repeatX",1)!=1 or node.get("repeatY")!=len(data):
                return
            template = children[0]
            if template.get("_$prefab"):
                template = resolve(template["_$prefab"])
            if not template or template.get("_$type") != "Box":
                return
            pitch = template.get("height",0) + node.get("spaceY",0)
            rows = []
            for i, fields in enumerate(data):
                row = deepcopy(template)
                row.update(x=0, y=i*pitch)
                targets = {c.get("name"): c for c in row.get("_$child",[])}
                for key, value in fields.items():
                    child = targets.get(key)
                    if not child:
                        return
                    if isinstance(value, bool):
                        child["visible"] = value
                    elif isinstance(value, str) and child.get("_$type") == "Label":
                        child["text"] = value
                    else:
                        return
                rows.append(row)
            node.update({"_$type":"Panel", "_$child":rows})
            count += 1
        elif not node.get("_$prefab"):
            for child in spec.get("children", []):
                matches = [c for c in node.get("_$child",[]) if c.get("name")==child["props"]["name"]]
                if len(matches)==1:
                    visit(child, matches[0])

    visit(unit["tree"],result)
    return result if count else None
