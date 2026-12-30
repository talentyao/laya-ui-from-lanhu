"""Recover card grids and milestone strips only when every slot has an explanation."""
from copy import deepcopy
import re
import ts_config as C


def children(n):
    return n.get("children", [])


def walk(nodes):
    for n in nodes:
        yield n
        yield from walk(children(n))


def prop(n, key):
    return n["props"].get(key, 0)


def xy(n):
    return prop(n, "x"), prop(n, "y")


def size(n):
    return prop(n, "width"), prop(n, "height")


def named(n, name, **kwargs):
    result = deepcopy(n)
    result["props"].update(name=name, **kwargs)
    result["_export"] = True
    return result


def make_list(name, x, y, w, h, cols, rows, sx, sy, content):
    item = dict(type="Box", props=dict(name=C.NAMING["template_name"], x=0, y=0,
                                       width=w, height=h), children=content)
    return dict(type="List", _export=True, children=[item], props=dict(
        name=name, x=x, y=y, width=w*cols+sx*(cols-1), height=h*rows+sy*(rows-1),
        repeatX=cols, repeatY=rows, spaceX=sx, spaceY=sy, scrollType=1 if rows==1 else 2,
        _comp=deepcopy(C.ITEM_LIST_COMP)))


def plain(n):
    p = n["props"]
    return (p.get("visible", True) and not n.get("_export")
            and not any(p.get(k) for k in ("anchorX","anchorY","rotation","_comp"))
            and not any(k in p for k in ("top","bottom","left","right","centerX","centerY"))
            and all(p.get(k,1)==1 for k in ("scaleX","scaleY"))
            and all(isinstance(v,(float,int)) for v in xy(n)+size(n)))


def shop(nodes):
    cards = [n for n in nodes if n["type"] == "Box" and any(
        "限购" in str(prop(c, "text")) for c in children(n))]
    if len(cards) < 5 or len({size(c) for c in cards}) != 1:
        return
    if any(not plain(c) for c in cards):
        return
    w, h = size(cards[0])
    if w<=0 or h<=0:
        return
    xs, ys = [sorted({xy(c)[i] for c in cards}) for i in range(2)]
    if min(len(xs), len(ys)) < 2 or len(xs)*len(ys) != len(cards)+1:
        return
    dx, dy = xs[1]-xs[0], ys[1]-ys[0]
    if not (w <= dx <= w*1.3 and h <= dy <= h*1.3):
        return
    expected = [(xs[0]+i*dx, ys[0]+j*dy) for j in range(len(ys)) for i in range(len(xs))]
    if sorted(map(xy, cards)) != sorted(expected[:-1]):
        return
    # Require the missing last slot to contain only a two-image, inset sold-out mask.
    others = [n for n in nodes if n not in cards]
    if len(others)!=2 or nodes[0]["type"]!="Image":
        return
    mask = others[1]
    if not plain(mask):
        return
    mx, my = (a-b for a,b in zip(xy(mask), expected[-1]))
    if (mask["type"]!="Box" or not (0 <= mx <= 5 and 0 <= my <= 5)
            or size(mask)!=(w-2*mx,h-2*my) or len(children(mask))!=2
            or any(n["type"]!="Image" for n in children(mask))
            or not re.search(r'ysq|sold.?out',str(prop(children(mask)[1],"skin")), re.I)):
        return
    cards.sort(key=lambda n: xy(n)[::-1])
    free, paid, discount, examples = [], [], [], []
    for card in cards:
        parts = children(card)
        if (not parts or parts[0]["type"]!="Image" or size(parts[0])!=size(card)
                or any(c["type"] not in ("Label","Image","Box","Prefab") for c in parts)):
            return
        labels = [n for n in parts if n["type"]=="Label"]
        if len(labels)<2 or "限购" not in str(prop(labels[1],"text")):
            return
        costs = [n for n in walk(parts) if n.get("prefab_path","").endswith("/CostIconText.lh")]
        prices = [n for n in labels if str(prop(n,"text")).startswith("免费")]
        badges = [b for b in parts if any("折" in str(prop(n,"text")) for n in children(b))]
        if len(costs)+len(prices)!=1 or len(badges)>1 or len(labels)!=2+len(prices):
            return
        if any(n["type"] in ("Button","List") or
               (n["type"]=="Prefab" and n not in costs) for n in walk(parts)):
            return
        # Three fixed slots plus the icon, optional price sibling and discount.
        price_sibling = bool(prices or (costs and costs[0] in parts))
        if len(parts) != 4 + int(price_sibling) + len(badges):
            return
        if costs and costs[0] in parts:
            paid.append((card,costs[0],badges))
        free.extend(prices)
        discount.extend(badges)
        examples.append(dict(skin=prop(parts[0],"skin"),free=prop(prices[0],"text") if prices else "",
                             discount=bool(badges),
                             cost=deepcopy(costs[0].get("overrides",[])) if costs else []))
    if not free or not paid or len(discount)!=1:
        return
    card,cost,badges = next((v for v in paid if v[2]),paid[0])
    body = children(card)
    icons = [n for n in body if n["type"]=="Box" and n not in badges]
    if len(icons)!=1 or [n["type"] for n in body[:3]]!=["Image","Label","Label"]:
        return
    item = [named(body[0],"imgQuality"),named(body[1],"labName"),named(body[2],"labLimit"),
            named(icons[0],"boxGoods"),named(cost,"costItem",visible=False),
            named(max(free,key=lambda n: size(n)[0]),"labFree",visible=True),
            named(discount[0],"boxDiscount",visible=False),named(mask,"boxSoldOut",x=mx,y=my,visible=False)]
    item[0]["props"]["skin"]=examples[0]["skin"]
    if examples[0]["free"]:
        item[5]["props"]["text"]=examples[0]["free"]
    item[4]["props"]["visible"]=not bool(examples[0]["free"])
    item[5]["props"]["visible"]=bool(examples[0]["free"])
    item[6]["props"]["visible"]=examples[0]["discount"]
    grid=make_list("listGoods",xs[0],ys[0],w,h,len(xs),len(ys),dx-w,dy-h,item)
    grid["_cardStates"]=examples+[dict(soldOut=True)]
    return [nodes[0],grid]


def milestones(nodes):
    strips=[n for n in nodes if n["type"]=="List"]
    if len(strips)!=1 or len(children(strips[0]))!=1:
        return
    strip=strips[0]
    icon=children(strip)[0]
    if not icon.get("prefab_path","").endswith("/IconItem.lh") or prop(strip,"repeatY")!=1:
        return
    if not isinstance(prop(strip,"repeatX"),int):
        return
    count=prop(strip,"repeatX")+2
    if count<4 or len(nodes)!=count+4:
        return
    first,_,bar,*tail=nodes
    labels,selected=tail[:-1],tail[-1]
    if nodes[1] is not strip or len(children(bar))!=count+1 or len(children(first))!=2 or len(children(selected))!=3:
        return
    if not all(plain(b) for b in [first,selected,bar,*labels]):
        return
    base,claim=children(first)
    frame,focus,dot=children(selected)
    track,*marks=children(bar)
    if (focus["type"]!="Image" or dot["type"]!="Image" or claim["type"]!="Box"
            or not base.get("prefab") or base["prefab"]!=icon.get("prefab") or not track.get("prefab")
            or not re.search("hongd|red.?dot",str(prop(dot,"skin")),re.I)
            or not re.search("daguo|check",str(children(claim)),re.I)
            or any(m["type"]!="Image" for m in marks)):
        return
    if any([n["type"] for n in children(b)]!=["Image","Label"] for b in labels):
        return
    texts=[str(prop(children(b)[1],"text")) for b in labels]
    if len(set(texts))!=count or not all(re.search(r'\d',s) for s in texts) or len({re.sub(r'\d+','#',s) for s in texts})!=1:
        return
    pitch=(prop(strip,"x")-prop(first,"x"))/2
    w,h=size(selected)
    x,y=xy(selected)
    x-=pitch
    if (not 0<w<=pitch or not h or abs(prop(strip,"width")-size(first)[0]-(count-3)*pitch)>3
            or abs(prop(first,"x")-x-prop(frame,"x"))>2 or abs(prop(first,"y")-y-prop(frame,"y"))>2):
        return
    for i,(b,m) in enumerate(zip(labels,marks)):
        center=x+w/2+i*pitch
        if (prop(b,"y")!=prop(labels[0],"y") or size(b)!=size(labels[0])
                or abs(prop(b,"x")+size(b)[0]/2-center)>4 or
                abs(prop(bar,"x")+prop(m,"x")+size(m)[0]/2-center)>4):
            return
    b=labels[0]
    label=named(b,"boxTarget",x=prop(b,"x")-x,y=prop(b,"y")-y)
    label["children"][1]=named(children(b)[1],"labTarget")
    item=[named(icon,"rewardIcon",x=prop(frame,"x"),y=prop(frame,"y")),
          named(claim,"boxClaimed",x=prop(frame,"x"),y=prop(frame,"y"),visible=False),
          named(marks[0],"imgMilestone",x=prop(bar,"x")+prop(marks[0],"x")-x,
                y=prop(bar,"y")+prop(marks[0],"y")-y),label,
          named(focus,"imgSelected",visible=False),named(dot,"imgRedDot",visible=False)]
    result=make_list("listRewards",x,y,w,prop(b,"y")+size(b)[1]-y,count,1,pitch-w,0,item)
    result["_milestoneLabels"]=texts
    return [dict(bar,children=[track]),result]


def promote_cards(kids,stats):
    occupied={prop(n,"name") for n in walk(kids)}
    def visit(nodes,inside=False):
        if not inside and "listGoods" not in occupied:
            new=shop(nodes)
            if new:
                occupied.add("listGoods")
                nodes[:]=new
                stats["lists"].append("listGoods 商品网格")
                stats.setdefault("list_notes",[]).append("商品模板切换品质、价格/免费、折扣、售罄；复用需重置。")
                return
        if inside and "listRewards" not in occupied:
            new=milestones(nodes)
            if new:
                occupied.add("listRewards")
                nodes[:]=new
                stats.setdefault("list_notes",[]).append("横向奖励含领取、选中、红点及目标，进度条固定。")
                return
        for n in nodes:
            if children(n):
                visit(children(n),inside or n["type"]=="List")
    visit(kids)

def card_preview(spec, actual, resolve):
    """Demonstrate captured states on a copy, including strips inside extracted items."""
    if not any("_cardStates" in n or "_milestoneLabels" in n for n in walk([spec])):
        return None
    result = deepcopy(actual)
    changed = False

    def visit(src, dst):
        nonlocal changed
        if dst.get("_$prefab"):
            return
        if src["type"]=="List":
            refs=dst.get("_$child",[])
            if len(refs)!=1:
                return
            ref=refs[0]
            tmpl=resolve(ref["_$prefab"]) if ref.get("_$prefab") else ref
            if not tmpl or tmpl.get("_$type")!="Box":
                return
            states=src.get("_cardStates")
            labels=src.get("_milestoneLabels")
            if not states and not labels:
                if len(children(src))==1:
                    inline=deepcopy(tmpl)
                    visit(children(src)[0],inline)
                    dst["_$child"]=[inline]
                return
            cols=dst.get("repeatX") or 1
            if len(states or labels)!=cols*(dst.get("repeatY") or 1):
                return
            rows=[]
            for i, value in enumerate(states or labels):
                row=deepcopy(tmpl)
                row.update(x=i%cols*(row["width"]+dst.get("spaceX",0)),
                           y=i//cols*(row["height"]+dst.get("spaceY",0)))
                slots={n.get("name"):n for n in row.get("_$child",[])}
                if states:
                    if not {"imgQuality","labFree","costItem","boxDiscount","boxSoldOut"}<=slots.keys():
                        return
                    slots["boxSoldOut"]["visible"]=bool(value.get("soldOut"))
                    if value.get("skin"):
                        slots["imgQuality"]["skin"]=value["skin"]
                        slots["labFree"].update(text=value["free"],visible=bool(value["free"]))
                        slots["costItem"].update(visible=not value["free"])
                        if value.get("cost"):
                            slots["costItem"]["_$child"]=value["cost"]
                        slots["boxDiscount"]["visible"]=value["discount"]
                else:
                    if not {"boxTarget","boxClaimed","imgSelected","imgRedDot"}<=slots.keys():
                        return
                    for n in slots["boxTarget"].get("_$child",[]):
                        if n.get("name")=="labTarget":
                            n["text"]=value
                    slots["boxClaimed"]["visible"]=i==0
                    slots["imgSelected"]["visible"]=i==1
                    slots["imgRedDot"]["visible"]=i==1
                rows.append(row)
            dst.update({"_$type":"Panel","_$child":rows})
            changed=True
            return
        for child in children(src):
            matches=[c for c in dst.get("_$child",[]) if c.get("name")==prop(child,"name")]
            if len(matches)==1:
                visit(child,matches[0])

    visit(spec,result)
    return result if changed else None
