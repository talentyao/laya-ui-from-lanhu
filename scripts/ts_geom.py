# -*- coding: utf-8 -*-
"""几何计算与纯判定辅助函数。"""
import copy
import os
import re

import ts_config as C
from ts_config import _name_eq
from ts_names import clean_name, norm_base, num, dedup


def _degenerate(n):
    """空容器/零尺寸容器（如跨屏残留的 `组 271 拷贝` -2300,0 0x0）：不参与包围盒，也不生成节点。"""
    if n.get("type") != "container":
        return False
    if not (n.get("children") or []):
        return True
    return (n.get("width") or 0) <= 0 or (n.get("height") or 0) <= 0


def extent(n):
    x, y, w, h = n.get("x", 0), n.get("y", 0), n.get("width", 0), n.get("height", 0)
    box = [x, y, x + w, y + h]
    if n.get("type") == "container" and n.get("children"):
        # 容器尺寸/原点取「子节点递归包围盒」（与工程惯例一致）。raw 里 Sketch 编组的 bounds 偶尔是整块画板
        # （如 5198x2584 的 天赋详情/队伍调整 组，子层才是真实绝坐标），此时不能用自身矩形兜底，否则会生成
        # 一个覆盖全画板的巨 Box。
        kids = [extent(c) for c in n["children"] if c.get("visible", True) and not _degenerate(c) and not _off_canvas(c)]
        if kids:
            cb = [min(k[0] for k in kids), min(k[1] for k in kids),
                  max(k[2] for k in kids), max(k[3] for k in kids)]
            cbw, cbh = cb[2] - cb[0], cb[3] - cb[1]
            # 「紧贴子层」= 自身矩形不比子层包围盒多出 max(pad_px, pad_frac*)：编组 bounds 被撑大时退回子层包围盒
            exr = C.GEOM["extent"]
            tight = (w <= cbw + max(exr["pad_px"], exr["pad_frac"] * cbw)) and (h <= cbh + max(exr["pad_px"], exr["pad_frac"] * cbh))
            et = exr["edge_tol"]
            own_ok = (w > 0 and h > 0 and cbw > 0 and cbh > 0
                      and x - et <= cb[0] and y - et <= cb[1] and cb[2] <= x + w + et and cb[3] <= y + h + et
                      and (w * h) <= cbw * cbh * exr["area_ratio"] and tight)
            # 容器自身矩形正常（紧贴子层）就用它；矩形明显畸大（整板 bounds）或子层越界时退回子节点包围盒
            if not own_ok:
                box = cb
    return box


def _off_canvas(n):
    """整层落在画板竖向范围之外（y≥画板高 或 y+h≤0）：设计稿里常把多余状态/重复图层堆在屏下方，渲染不到也不该进 .lh。"""
    e = extent(n)
    return e[1] >= C.CANVAS_H or e[3] <= 0


CANVAS_W, CANVAS_H = C.CANVAS_W, C.CANVAS_H


def _node_wh(n, ctx=None):
    p = n.get("props") or {}
    w, h = p.get("width"), p.get("height")
    if (w is None or h is None) and n.get("type") == "Prefab":
        if ctx is not None and n.get("prefab_path"):
            pd = ctx.prefab_def(n.get("prefab_path"))
            r = (pd or {}).get("root") or {}
            if w is None:
                w = r.get("width", 0)
            if h is None:
                h = r.get("height", 0)
    return num(w or 0), num(h or 0)


def _rect(n, ctx=None):
    """节点在父坐标系里的包围盒 [x0,y0,x1,y1]（Label/Prefab 的 x,y 是锚点不是左上角，要换算）。"""
    p = n.get("props") or {}
    w, h = _node_wh(n, ctx)
    x, y = num(p.get("x", 0) or 0), num(p.get("y", 0) or 0)
    ax, ay = num(p.get("anchorX", 0) or 0), num(p.get("anchorY", 0) or 0)
    x0, y0 = x - w * ax, y - h * ay
    return [x0, y0, x0 + w, y0 + h]


def _rarea(r):
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _rinter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _runion(rs):
    return [min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)]


def _shift_node(n, dx, dy):
    """节点整体平移 (dx,dy)：x/y 是锚点/左上角，平移量相同直接减；children 是相对坐标不动。"""
    m = dict(n)
    p = dict(n.get("props") or {})
    p["x"] = num(num(p.get("x", 0) or 0) - dx)
    p["y"] = num(num(p.get("y", 0) or 0) - dy)
    m["props"] = p
    if id(n) in C.AUTO_NODE_IDS:
        C.AUTO_NODE_IDS.add(id(m))
    return m


def _group_stem(nm):
    s = clean_name(nm or "")
    for pre in C.NAMING["group_stem_prefixes"]:
        if s.lower().startswith(pre):
            s = s[len(pre):]
            break
    return s or "grp"


def _srect(n):
    """规格节点在父坐标系里的矩形（考虑 anchorX/Y：x/y 是锚点位置）。"""
    p = n.get("props") or {}
    x, y = num(p.get("x", 0) or 0), num(p.get("y", 0) or 0)
    w, h = num(p.get("width", 0) or 0), num(p.get("height", 0) or 0)
    ax, ay = num(p.get("anchorX", 0) or 0), num(p.get("anchorY", 0) or 0)
    return (x - w * ax, y - h * ay, x - w * ax + w, y - h * ay + h)


def _shift_spec(n, dx, dy):
    """深拷贝规格节点并把 props.x/y 平移 (dx,dy)（子节点是相对父坐标不动）。"""
    m = copy.deepcopy(n)
    p = dict(m.get("props") or {})
    p["x"] = num(num(p.get("x", 0) or 0) + dx)
    p["y"] = num(num(p.get("y", 0) or 0) + dy)
    m["props"] = p
    return m


def _spec_kind(n):
    t = n.get("type")
    if t == "Label":
        return "text"
    if t == "Box" and (n.get("children") or []):
        return "container"
    return "image"


def _spec_des(n):
    """变体/去重用的描述：皮肤或文本。"""
    p = n.get("props") or {}
    if n.get("type") == "Label":
        return "文本 %r" % (p.get("text") or "")
    return str(p.get("skin") or p.get("name") or "")


def _prefab_name(rule):
    return rule.get("name") or os.path.splitext(os.path.basename(rule.get("prefab", "")))[0]


def _text_center(n):
    return (n.get("x", 0) + (n.get("width", 0) or 0) / 2.0, n.get("y", 0) + (n.get("height", 0) or 0) / 2.0)


def _det_hit(n, det, ctx, tol):
    if det.get("name") is not None and not _name_eq(n.get("name", ""), det["name"]):
        return False
    if det.get("skin") is not None:
        nm = clean_name(n.get("name", ""))
        if nm != det["skin"]:
            sk, _via = ctx.atlas.lookup(nm)
            if not sk or os.path.splitext(os.path.basename(sk))[0] != det["skin"]:
                return False
    w, h = n.get("width") or 0, n.get("height") or 0
    if det.get("w") is not None and abs(w - det["w"]) > tol:
        return False
    if det.get("h") is not None and abs(h - det["h"]) > tol:
        return False
    return True


def _ibox(n):
    """节点 bbox（绝对坐标）：raw 节点用 x/y/width/height。"""
    x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
    w, h = n.get("width", 0) or 0, n.get("height", 0) or 0
    return (x, y, x + w, y + h)


def _isame_slot(a, b):
    """两个节点是否占据同一槽位（位置/尺寸近似，含轻微位移的缩放态变体）。"""
    ss = C.GEOM["same_slot"]
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    aw, ah, bw, bh = ax1 - ax0, ay1 - ay0, bx1 - bx0, by1 - by0
    if aw <= 0 or ah <= 0 or bw <= 0 or bh <= 0:
        return False
    tol = ss["center_tol"]
    if abs((ax0 + ax1) / 2.0 - (bx0 + bx1) / 2.0) > tol or abs((ay0 + ay1) / 2.0 - (by0 + by1) / 2.0) > tol:
        return False
    iw = min(ax1, bx1) - max(ax0, bx0)
    ih = min(ay1, by1) - max(ay0, by0)
    if iw <= 0 or ih <= 0:
        return False
    inter = iw * ih
    return inter / float(min(aw * ah, bw * bh)) >= ss["min_cover"] or inter / float(max(aw * ah, bw * bh)) >= ss["max_cover"]


def _vkind(n):
    t = n.get("type")
    if t == "text":
        return "text"
    if t == "container":
        return "container"
    return "image"


_EFFECT_RE = C.rx(C.NAMING["effect_re"], re.I)


def _effect_re():
    return C.rx(C.NAMING["effect_re"], re.I)


def _vbase(nm):
    """变体归族键：去拷贝/缩放NN%/括号描述/尾数字、手滑下划线（img_phb_mq01缩放70% -> img_phb_mq）。"""
    vb = C.NAMING["vbase"]
    x = C.rx(vb["underscore_clean"]).sub("_", clean_name(nm or ""))
    x = C.rx(vb["scale_re"]).sub("", x)
    x = C.rx(vb["percent_re"]).sub("", x)
    return norm_base(x).lower()


def _compat(e, c):
    """同类同槽位但不同名（不同状态皮肤/文本）的两个元素能否算同一元素的变体，而不是两个独立元素。"""
    k = e["kind"]
    cm = C.GEOM["compat"]
    n1 = str(e["node"].get("name") or "")
    n2 = str(c.get("name") or "")
    if k == "text":
        s1, s2 = e["node"].get("textStyle") or {}, c.get("textStyle") or {}
        return abs((s1.get("size") or 0) - (s2.get("size") or 0)) <= cm["text_size_tol"] and \
            (s1.get("color") or "").lower() == (s2.get("color") or "").lower()
    if k == "image":
        bp = C.NAMING["button_prefix"]
        if n1.startswith(bp) != n2.startswith(bp):
            return False                       # 按钮 vs 状态章/图标：同槽位不同状态元素（都要进模板）
        b1, b2 = e["rel"], c["_rel"]
        w1, h1, w2, h2 = b1[2] - b1[0], b1[3] - b1[1], b2[2] - b2[0], b2[3] - b2[1]
        return abs(w1 - w2) <= max(cm["image_min_tol"], cm["image_frac"] * max(w1, w2)) and \
            abs(h1 - h2) <= max(cm["image_min_tol"], cm["image_frac"] * max(h1, h2))
    return False


def _fact_script(ctx, kind):
    """从项目事实里取脚本组件定义（uuid + scriptPath）；事实里没有时退回 rules/scripts.json 的定义。"""
    pats = C.SCRIPT_RULES["fact_script_patterns"]
    pat = pats.get(kind or "", "$^")
    facts = getattr(ctx, "facts", None) if ctx is not None else None
    if facts:
        for u, inf in (facts.get("scripts") or {}).items():
            sp = str(inf.get("scriptPath") or "")
            if re.search(pat, sp):
                if kind == "reddot":
                    d = dict(C.REDDOT_SCRIPT)
                    d["_$type"] = u
                    d["scriptPath"] = sp
                    return d
                d = {"_$type": u, "scriptPath": sp}
                return d
    return dict(C.BUTTON_SCRIPT if kind == "button" else C.REDDOT_SCRIPT)


def _button_comps(base, ctx=None):
    """生成的 Button 一律挂 Button.ts（工程 1032 个 Button 里 824 个带它）；
    Reddot.ts **不靠名字猜**：只有模型通过 --reddot 点名的（层名/切图基名）才挂。"""
    comps = [_fact_script(ctx, "button")]
    rd = getattr(ctx, "reddot_names", None) or set()
    if base and base in rd:
        comps.append(_fact_script(ctx, "reddot"))
    return comps


def detect_button_selected(ctx, n, skin, nat, states, w, h):
    """双态/多态按钮：拿设计稿预览图里该按钮区域和各 state 切图比，判断当前显示的是第 2 态（选中/按下）。
    例：装备/专武切换（btn_com_qh01/qh03 140x120），设计稿里「装备」是蓝色选中态。"""
    if states < 2 or not nat:
        return False
    prev = ctx.preview()
    if prev is None:
        return False
    try:
        from PIL import Image
        import numpy as np
    except Exception:
        return False
    nw, nh = int(nat[0]), int(nat[1])
    sh = nh // states
    ox, oy = getattr(ctx, "origin", (0, 0))
    x, y = int(round(n.get("x", 0) + ox)), int(round(n.get("y", 0) + oy))
    w, h = int(round(w)), int(round(h))
    if w <= 0 or h <= 0 or sh <= 0:
        return False
    x, y = max(0, x), max(0, y)
    w, h = min(w, prev.width - x), min(h, prev.height - y)
    if w <= 0 or h <= 0:
        return False
    try:
        im = Image.open(os.path.join(ctx.atlas.assets, skin.replace("/", os.sep))).convert("RGBA")
    except Exception:
        return False
    bs = C.GEOM["button_selected"]
    d = np.asarray(prev.crop((x, y, x + w, y + h)), dtype=np.float32)
    errs = []
    for k in range(states):
        st = im.crop((0, k * sh, nw, (k + 1) * sh)).resize((w, h), Image.LANCZOS)
        a = np.asarray(st, dtype=np.float32)
        al = a[..., 3:4] / 255.0
        if float(al.mean()) < bs["alpha_min"]:
            errs.append(999.0)
            continue
        err = float((np.abs(a[..., :3] - d) * al).sum() / (al.sum() * 3.0))
        errs.append(err)
    best = int(min(range(len(errs)), key=lambda i: errs[i]))
    if best == 0:
        return False
    others = [e for i, e in enumerate(errs) if i != best]
    return bool(errs[best] < min(others) * bs["best_ratio"] and (min(others) - errs[best]) > bs["min_delta"])


def find_button_label(ctx, n, w, h):
    """按钮（多态/单态）上的设计稿文本层 → Button.label 或 Button 子 Label（工程标准 BagEquipView.barEquip/barHeroEquip 写法及子 Label 先例）。
    返回 (text_node, txt, size, color)；中心在按钮矩形 ±12 内、非进度数字、未被吸收。"""
    bx, by = n.get("x", 0), n.get("y", 0)
    pad = C.GEOM["button_label"]["center_tol"]
    label_re = C.PREFAB_CFG.get("progress", {}).get("label_re") or r"^\d+\s*/\s*\d+\s*%?$"
    for t in getattr(ctx, "siblings", None) or []:
        if id(t) in ctx.absorbed or id(t) in (getattr(ctx, "prefab_absorbed", None) or set()) or t.get("type") != "text":
            continue
        ts = t.get("textStyle") or {}
        txt = (ts.get("text") or "").strip()
        if not txt or C.rx(label_re).match(txt):
            continue
        cx = t.get("x", 0) + t.get("width", 0) / 2.0
        cy = t.get("y", 0) + t.get("height", 0) / 2.0
        if bx - pad <= cx <= bx + w + pad and by - pad <= cy <= by + h + pad:
            return t, txt, int(round(ts.get("size") or 24)), (ts.get("color") or "#ffffff").lower()
    return None


def _is_multistate(nat, w, h):
    """竖排多态按钮图：宽≈节点宽、整图高≈节点高×2/3/4（上下叠了 up/down 态）。"""
    nw, nh = nat
    ms = C.GEOM["multistate"]
    if w <= 0 or h <= 0 or nw <= 0 or nh <= 0:
        return False
    rx, ry = nw / float(w), nh / float(h)
    return abs(rx - 1) <= ms["rx_tol"] and ms["min_states"] <= round(ry) <= ms["max_states"] and abs(ry - round(ry)) <= ms["ry_tol"]


def _size_mismatch(nat, w, h):
    """raw bbox 与素材自然尺寸「宽高比」明显不符（阈值见 geometry.size_mismatch_ratio）。"""
    nw, nh = nat
    if w <= 0 or h <= 0 or nw <= 0 or nh <= 0 or _is_multistate(nat, w, h):
        return False
    rx, ry = nw / float(w), nh / float(h)
    return abs(rx - ry) / max(rx, ry) >= C.GEOM["size_mismatch_ratio"]


def count_nodes(ns):
    c = 0
    for n in ns:
        c += 1
        if n.get("type") == "List":
            c += count_nodes(n["children"][0].get("children", []))
        else:
            c += count_nodes(n.get("children", []))
    return c


def walk_names(ns):
    for n in ns:
        yield n["props"]["name"]
        if n.get("type") == "List":
            yield from walk_names(n["children"][0].get("children", []))
        else:
            yield from walk_names(n.get("children", []))
