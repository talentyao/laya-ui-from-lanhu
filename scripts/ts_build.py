# -*- coding: utf-8 -*-
"""节点构造、预制体绑定与 List 合成（convert_children / make_node 递归簇）。"""
import json
import os
import re

import ts_config as C
from ts_config import _name_eq, alias_lookup
from ts_assets import SearchIndex, canvas_half_fit
from ts_geom import (extent, _degenerate, _off_canvas, _rarea, _rinter, _fact_script,
                     _button_comps, detect_button_selected, find_button_label,
                     _is_multistate, _size_mismatch, _prefab_name, _text_center, _det_hit)
from ts_lists import (_parent_info, find_groups, find_vstack_groups, merge_contained_stacks,
                      absorb_inside_rows, find_flat_rows, merge_row_variants)
from ts_layout import auto_group, promote_grids
from ts_names import clean_name, dedup, num


def make_vlist(g, ox, oy, used, stats, ctx, parent=None):
    """变高纵向 List：itemRender 模板 = 第 1 个 container 的内容（Box 尺寸取其高度，运行时按数据改 item 高度）。"""
    mem = g["members"]
    tpl = mem[0]
    tx, ty = extent(tpl)[0], extent(tpl)[1]
    tw, th = extent(tpl)[2] - tx, extent(tpl)[3] - ty
    totalH = extent(mem[-1])[3] - ty
    extras, _vn = merge_row_variants(tpl.get("children", []), mem[1:], (tx, ty, tx + tw, ty + th), stats, "r1x%d" % len(mem))
    # raw 列表是「上层在前」（convert_children 会 reversed 成绘制序）；并进来的状态元素要画在行底图等之上 → 放最前
    item_kids = convert_children(extras + list(tpl.get("children") or []), tx, ty, stats, ctx,
                                 {"name": "List", "w": num(tw), "h": num(th)})
    item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                     "width": num(tw), "height": num(th)}, "children": item_kids}
    props = {"name": dedup(used, "rowList"), "x": num(tx - ox), "y": num(ty - oy),
             "width": num(tw), "height": num(totalH),
             "repeatX": 1, "repeatY": len(mem), "spaceX": 0, "spaceY": num(g["gap"]),
             "scrollType": 2, "_comp": C.ITEM_LIST_COMP}
    hs = [num(extent(m)[3] - extent(m)[1]) for m in mem]
    stats["lists"].append("%s %s r1x%d %dx%d 变高[%s]" % (props["name"], g["base"], len(mem), num(tw), num(totalH), ",".join(str(h) for h in hs)))
    return {"type": "List", "props": props, "children": [item]}


def make_flat_list(f, ox, oy, used, stats, ctx, parent=None):
    """把 find_flat_rows 的结果生成 List：itemRender 用第 1 行的图标/底条/按钮/文本，
    repeatY = 行数、spaceY = 行距 - 行高（与工程 LimitGiftView.giftList 的 spaceY=7 同写法）。"""
    rows = f["rows"]
    tpl, comps = f["template"], f["template_companions"]
    w, h, pitch = f["w"], f["h"], f["pitch"]
    x, y = extent(tpl)[0], extent(tpl)[1]
    li = list_item_rule(f["base"], w, h, raw_name=tpl.get("name"))
    li_uuid = ctx.prefab_uuid(li.get("prefab") or "") if li else None
    if li and li_uuid:
        # 行模板命中工程已有列表项 prefab（如 限时礼包行 = LimitGiftItem.lh）：itemRender 直接用 prefab 实例
        pname = li.get("name_en") or os.path.splitext(os.path.basename(li["prefab"]))[0]
        item = {"type": "Prefab", "prefab": li_uuid, "prefab_path": li["prefab"],
                "props": {"name": pname, "x": 0, "y": 0, "width": num(w), "height": num(h)}}
        # 第 1 行模板里的文本（礼包名/次数/领取…）填进 prefab 占位 Label/Button，静态预览就能看到设计稿内容
        tpl_kids = (tpl.get("children") or []) if tpl.get("type") == "container" else []
        texts = [n for n in (list(tpl_kids) + list(comps)) if n.get("type") == "text"]
        ovs_raw, _used_txt = fill_text_overrides(ctx, li["prefab"], texts, x, y)
        ovs = ctx.resolve_overrides(li["prefab"], ovs_raw)
        if ovs:
            item["overrides"] = ovs
        stats["prefab"].append("%s(itemRender) <- %s" % (pname, li["prefab"]))
    else:
        item_parent = {"name": "List", "w": num(w), "h": num(h)}
        kids = []
        if tpl.get("type") == "container":
            kids += convert_children(tpl.get("children", []), x, y, stats, ctx, item_parent)
        else:
            c = make_node(tpl, x, y, used, stats, ctx, item_parent)
            if c:
                kids.append(c)
        for comp in comps:
            c = make_node(comp, x, y, used, stats, ctx, item_parent)
            if c:
                kids.append(c)
        item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                         "width": num(w), "height": num(h)}, "children": kids}
    totalH = pitch * (len(rows) - 1) + h
    props = {"name": dedup(used, "rowList"), "x": num(x - ox), "y": num(y - oy),
             "width": num(w), "height": num(totalH),
             "repeatX": 1, "repeatY": len(rows), "spaceX": 0, "spaceY": num(pitch - h),
             "scrollType": 2, "_comp": C.ITEM_LIST_COMP}
    stats["lists"].append("%s %s r1x%d %dx%d" % (props["name"], f["base"] or "(num)", len(rows), num(w), num(totalH)))
    return {"type": "List", "props": props, "children": [item]}


def fill_text_overrides(ctx, rel, texts, ox, oy):
    """用设计稿的文本层填 prefab 里留给运行时赋值的占位 Label / Button 文案（方便开发时静态预览）。
    texts: raw 文本节点（绝对坐标）；ox,oy: prefab 实例左上角。返回 (raw_overrides, 已匹配文本节点 id 集合)。"""
    pd = ctx.prefab_def(rel)
    if not pd or not texts:
        return [], set()
    ph = C.NAMING["placeholder_texts"]
    targets = []
    for nd in pd["nodes"]:
        tv = nd.get("text")
        if nd["type"] == "Label" and (tv is None or tv in ph["prefab_label"]):
            targets.append((nd, "label"))
        elif nd["type"] == "Button" and (nd.get("label") is None or nd.get("label") in ph["prefab_button"]):
            targets.append((nd, "button"))
    ft = C.GEOM["build"]
    bx_pad, b_dist, l_dist = ft["fill_text_button_box_pad"], ft["fill_text_button_dist"], ft["fill_text_label_dist"]
    pairs = []
    for ti, t in enumerate(texts):
        cx, cy = _text_center(t)
        rx, ry = cx - ox, cy - oy
        for nd, kind in targets:
            if kind == "button":
                inside = (nd["x"] - bx_pad <= rx <= nd["x"] + nd["w"] + bx_pad and nd["y"] - bx_pad <= ry <= nd["y"] + nd["h"] + bx_pad)
                d = ((rx - nd["cx"]) ** 2 + (ry - nd["cy"]) ** 2) ** 0.5
                if inside or d <= b_dist:
                    pairs.append((d, ti, nd, kind))
            else:
                d = abs(rx - nd["cx"]) + abs(ry - nd["cy"])
                if d <= l_dist:
                    pairs.append((d, ti, nd, kind))
    pairs.sort(key=lambda x: x[0])
    used_t, used_n, ovs, matched = set(), set(), [], set()
    for d, ti, nd, kind in pairs:
        if ti in used_t or nd["name"] in used_n:
            continue
        used_t.add(ti)
        used_n.add(nd["name"])
        matched.add(id(texts[ti]))
        txt = (texts[ti].get("textStyle") or {}).get("text") or ""
        txt = txt.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not txt:
            continue
        if kind == "button":
            ovs.append({"target": nd["name"], "label": txt})
        else:
            ovs.append({"target": nd["name"], "text": txt})
    return ovs, matched


def _stretch_grid(ctx, skin, w, h):
    """切图被拉伸（目标尺寸≠切图自然尺寸）时取九宫格：grid_db 经验库优先，其次切图 .meta 自带。
    prefab 里 image 的 overrides 没有默认 sizeGrid（如 PanelProgressBar 的 pbImg），漏了会被引擎硬拉伸变形。"""
    if not getattr(ctx, "use_grid", True) or not skin:
        return None
    nat = ctx.atlas.natural_size(skin)
    tol = C.GEOM["natural_size_tol"]
    if not nat or (abs(nat[0] - w) <= tol and abs(nat[1] - h) <= tol):
        return None
    base = os.path.splitext(os.path.basename(skin))[0]
    return ctx.grid_db.get(base) or ctx.atlas.meta_grid(skin)


def find_progress_binds(nodes, ctx):
    """进度条组件：同级里成对出现 `<底图>` 与 `<底图>$bar`（+ 覆盖其上的 `15/20` 文本）→ PanelProgressBar 预制体。
    按工程 BagFragmentItem.lh 的写法，用 overrides 改 bgImg/pbPl/pbImg/pbLb；静态预览把 pbPl 宽设成设计稿的已完成宽度。"""
    cfg = C.PREFAB_CFG.get("progress") or {}
    rel = cfg.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    if not uuid:
        return []
    suffix = cfg["suffix"]
    label_re = re.compile(cfg["label_re"])
    slots = cfg["slots"]
    label_pad = cfg["label_pad"]
    out = []
    for bar in nodes:
        bn = clean_name(bar.get("name", ""))
        if not bn.endswith(suffix) or len(bn) <= len(suffix):
            continue
        base = bn[:-len(suffix)]
        bg = None
        for n in nodes:
            if n is bar or n.get("type") == "text":
                continue
            if clean_name(n.get("name", "")) == base:
                bg = n
                break
        if bg is None:
            continue
        bg_skin, _ = ctx.atlas.lookup(base)
        bar_skin, _ = ctx.atlas.lookup(bn)
        if not bg_skin or not bar_skin:
            continue
        gx, gy, gx2, gy2 = extent(bg)
        bx, by, bx2, by2 = extent(bar)
        gw, gh = gx2 - gx, gy2 - gy
        if gw <= 0 or gh <= 0:
            continue
        label = None
        for n in nodes:
            if n is bar or n is bg or n.get("type") != "text":
                continue
            txt = ((n.get("textStyle") or {}).get("text") or "").strip()
            if not label_re.match(txt):
                continue
            cx, cy = _text_center(n)
            if gx - label_pad <= cx <= gx2 + label_pad and gy - label_pad <= cy <= gy2 + label_pad:
                label = n
                break
        absorbed = [bg, bar] + ([label] if label is not None else [])
        # 按工程真实用法（BagFragmentItem / CorpsAidAIView 等）：底图=外框尺寸；pbPl 贴内缩边（x,y）并设成设计稿已完成宽度；
        # pbImg 宽度给「内槽满宽」（运行时 set value 只改 pbPl.width，pbImg 不跟着变）；文本用设计稿 bbox 居中。
        ix, iy = num(bx - gx), num(by - gy)
        ih = num(by2 - by)
        iw_full = num(max(bx2 - bx, gw - 2 * ix))
        ov_bg = {"target": slots["bg"], "skin": bg_skin, "width": num(gw), "height": num(gh), "useSourceSize": False}
        g_bg = _stretch_grid(ctx, bg_skin, gw, gh)
        if g_bg:
            ov_bg["sizeGrid"] = g_bg
        ov_bar = {"target": slots["bar_img"], "skin": bar_skin, "width": iw_full, "height": ih, "useSourceSize": False}
        g_bar = _stretch_grid(ctx, bar_skin, iw_full, ih)
        if g_bar:
            ov_bar["sizeGrid"] = g_bar
        ovs = [
            ov_bg,
            {"target": slots["bar_region"], "x": ix, "y": iy, "width": num(bx2 - bx), "height": ih},
            ov_bar,
        ]
        if label is not None:
            txt = ((label.get("textStyle") or {}).get("text") or "").strip()
            lx, ly, lx2, ly2 = extent(label)
            lw, lh = num(lx2 - lx), num(ly2 - ly)
            # 单行居中文案：x/y 按中心对齐到设计稿文本中心（Label fitContent 运行时会微调宽度，中心不变）
            ovs.append({"target": slots["label"], "text": txt,
                        "x": num((lx + lx2) / 2.0 - gx - lw / 2.0), "y": num((ly + ly2) / 2.0 - gy - lh / 2.0),
                        "width": lw, "height": lh, "fontSize": int(round((label.get("textStyle") or {}).get("size") or cfg["default_font_size"])),
                        "stroke": cfg["stroke"], "strokeColor": cfg["stroke_color"]})
        out.append({"rule": {"id": "progress_bar"}, "uuid": uuid, "rel": rel, "name": cfg["name"],
                    "x": gx, "y": gy, "width": num(gw), "height": num(gh),
                    "absorbed": absorbed, "overrides": ovs, "done": False})
    return out


def find_head_binds(nodes, ctx, rule):
    """头像组件：头像框(如 img_mp_lan/img_zjm_txk) + 叠在框内的头像(如 img_wj_head*/head_*/角色头像) → CommonHeadItem 预制体。
    用 overrides 把框/头像贴图、位置、尺寸写进 prefab 的 img_zjm_txk2 / headImg，隐藏 prefab 里的等级/VIP/默认头像框。"""
    rel = rule.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel)
    if not uuid or not pd:
        return []
    fb = pd["by_name"].get(rule.get("frame_target"))
    hb = pd["by_name"].get(rule.get("head_target"))
    if not fb or not hb or not rule.get("frame_name_re") or not rule.get("head_name_re"):
        return []
    fre = re.compile(rule["frame_name_re"])
    hre = re.compile(rule["head_name_re"])
    out, claimed = [], set()
    for fr in nodes:
        nm = clean_name(fr.get("name", ""))
        if not fre.match(nm):
            continue
        fx, fy, fx2, fy2 = extent(fr)
        fw, fh = fx2 - fx, fy2 - fy
        fr_lo, fr_hi = rule["frame_range"]
        if not (fr_lo <= fw <= fr_hi and fr_lo <= fh <= fr_hi):
            continue
        hd_lo, hd_hi = rule["head_range"]
        cpad = rule["center_pad"]
        head = None
        for n in nodes:
            if n is fr or id(n) in claimed:
                continue
            hn = clean_name(n.get("name", ""))
            if not hre.match(hn):
                continue
            hw, hv = n.get("width") or 0, n.get("height") or 0
            if not (hd_lo <= hw <= hd_hi and hd_lo <= hv <= hd_hi):
                continue
            hx, hy = _text_center(n)
            if fx - cpad <= hx <= fx2 + cpad and fy - cpad <= hy <= fy2 + cpad:
                head = n
                break
        if head is None or id(fr) in claimed or id(head) in claimed:
            continue
        claimed.add(id(fr))
        claimed.add(id(head))
        frame_skin, _ = ctx.atlas.lookup(nm)
        if not frame_skin:
            continue
        head_skin, _ = ctx.atlas.lookup(clean_name(head.get("name", "")))
        hx0, hy0, hx1, hy1 = extent(head)
        ox, oy = fx - fb["x"], fy - fb["y"]
        ovs = [
            {"target": fb["name"], "skin": frame_skin, "x": num(fb["x"]), "y": num(fb["y"]),
             "width": num(fw), "height": num(fh), "useSourceSize": False},
            {"target": hb["name"], "skin": head_skin or "", "x": num(hx0 - ox), "y": num(hy0 - oy),
             "width": num(hx1 - hx0), "height": num(hy1 - hy0), "useSourceSize": False},
        ]
        for hide in rule.get("hide") or ["quaImg", "frameImg", "lvBgImg", "vipBgImg"]:
            ovs.append({"target": hide, "visible": False})
        out.append({"rule": rule, "uuid": uuid, "rel": rel, "name": _prefab_name(rule),
                    "x": ox, "y": oy, "absorbed": [fr, head], "overrides": ovs, "done": False})
    return out


def find_star_rows(nodes, ctx, claimed):
    """横排等距的同尺寸 img_com_star -> HeroStarListItem 预制体实例（rules/prefab_rules.json 的 star_row）。
    人类写法：一个实例 + anchor 0.5 + scale=单星尺寸÷48，星数/星距用 overrides 调内部 listStar（repeatX/spaceX/width）。"""
    cfg = C.PREFAB_CFG.get("star_row") or {}
    rel = cfg.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel) if uuid else None
    if not uuid or not pd:
        return []
    lc = pd["by_name"].get(cfg.get("list_child"))
    if not lc or not lc.get("id"):
        return []
    skin = cfg.get("skin")
    if not skin:
        return []
    cands = []
    for n in nodes:
        if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
            continue
        nm = clean_name(n.get("name", ""))
        sk, _v = ctx.atlas.lookup(nm)
        if not sk:
            continue
        if os.path.splitext(os.path.basename(sk))[0] != skin:
            continue
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if w <= 0 or h <= 0 or w > cfg["max_size"] or h > cfg["max_size"]:
            continue
        cands.append((n, ex, w, h))
    cands.sort(key=lambda t: (round((t[1][1] + t[1][3]) / 2.0), t[1][0]))
    out, used = [], set()
    star_size = cfg["star_size"]
    for n, ex, w, h in cands:
        if id(n) in used:
            continue
        cy = (ex[1] + ex[3]) / 2.0
        peers = [(m, e, ww, hh) for (m, e, ww, hh) in cands
                 if id(m) not in used and abs((e[1] + e[3]) / 2.0 - cy) <= max(cfg["row_tol_px"], h * cfg["row_tol_frac"])
                 and abs(ww - w) <= cfg["size_tol"] and abs(hh - h) <= cfg["size_tol"]]
        peers.sort(key=lambda t: t[1][0])
        runs, cur = [], [peers[0]]
        for a, b in zip(peers, peers[1:]):
            if b[1][0] - a[1][0] > w * cfg["gap_break_mul"]:
                runs.append(cur)
                cur = [b]
            else:
                cur.append(b)
        runs.append(cur)
        for run in runs:
            if len(run) < cfg["min_count"]:
                continue
            xs = [e[0] for _, e, _, _ in run]
            gaps = [xs[k + 1] - xs[k] for k in range(len(xs) - 1)]
            pitch = sum(gaps) / float(len(gaps))
            if pitch <= 0 or any(abs(g - pitch) > max(cfg["pitch_tol_px"], pitch * cfg["pitch_tol_frac"]) for g in gaps):
                continue
            nstar = len(run)
            scale = round(w / float(star_size), 4)
            spaceX = round(pitch / scale - star_size, 2)
            tw_ = round(nstar * star_size + (nstar - 1) * spaceX, 2)
            cx = (xs[0] + xs[-1] + w) / 2.0
            cyy = run[0][1][1] + run[0][3] / 2.0
            members = [m for m, _, _, _ in run]
            for m in members:
                used.add(id(m))
                claimed.add(id(m))
            out.append({"rule": {"id": "star_row", "why": cfg.get("why", "")[:60]}, "uuid": uuid, "rel": rel,
                        "name": cfg["name"], "x": cx, "y": cyy, "width": tw_, "height": star_size,
                        "props_extra": {"anchorX": 0.5, "anchorY": 0.5, "scaleX": scale, "scaleY": scale},
                        "overrides": [{"target": lc["name"], "repeatX": nstar, "spaceX": spaceX, "width": tw_}],
                        "absorbed": members, "done": False})
    return out


def find_button_binds(nodes, ctx, claimed):
    """通用按钮皮肤 -> Button1/Button2 预制体实例（rules/prefab_rules.json 的 buttons）。
    人类写法：实例 x,y 取按钮中心 + anchor 0.5；按钮文字用 overrides 写进内部 btn.label/labelSize/labelColors；
    红点由模型 --reddot 点名时挂到 prefab 实例的 _$comp（BtnSummon/btnAct 就是这样写的）。"""
    out = []
    for rule in C.PREFAB_CFG.get("buttons", []):
        rel = rule.get("prefab") or ""
        uuid = ctx.prefab_uuid(rel)
        pd = ctx.prefab_def(rel) if uuid else None
        if not uuid or not pd:
            continue
        rw, rh = pd["root"].get("width") or 0, pd["root"].get("height") or 0
        skin = rule.get("skin")
        for n in nodes:
            if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
                continue
            nm = clean_name(n.get("name", ""))
            sk, _v = ctx.atlas.lookup(nm)
            if not sk or os.path.splitext(os.path.basename(sk))[0] != skin:
                continue
            ex = extent(n)
            w, h = ex[2] - ex[0], ex[3] - ex[1]
            if w < C.STYLES["button"]["prefab_bind_min_w"] or h < C.STYLES["button"]["prefab_bind_min_h"]:
                continue
            cx, cy = (ex[0] + ex[2]) / 2.0, (ex[1] + ex[3]) / 2.0
            extra = {"anchorX": 0.5, "anchorY": 0.5}
            stol = C.STYLES["button"]["size_tol"]
            if rw and abs(w - rw) > stol:
                extra["width"] = num(w)
            if rh and abs(h - rh) > stol:
                extra["height"] = num(h)
            absorbed = [n]
            ovs = []
            hit = find_button_label(ctx, n, w, h)
            if hit:
                tnode, txt, fsize, col = hit
                ctx.absorbed.add(id(tnode))
                absorbed.append(tnode)
                lc = rule["label_child"]
                ovs.append({"target": lc, "label": txt, "labelSize": fsize})
                if col:
                    ovs.append({"target": lc, "labelColors": "%s,%s,%s" % (col, col, col)})
            if skin in (ctx.reddot_names or set()) or nm in (ctx.reddot_names or set()):
                extra["_comp"] = [_fact_script(ctx, "reddot")]
            for m in absorbed:
                claimed.add(id(m))
            out.append({"rule": {"id": "button_prefab:" + skin, "why": rule.get("why", "")[:60]}, "uuid": uuid,
                        "rel": rel, "name": nm or skin, "x": cx, "y": cy,
                        "props_extra": extra, "absorbed": absorbed, "overrides": ovs, "done": False})
    return out


def find_cost_binds(nodes, ctx, claimed):
    """消耗显示：小图标(≤56×56) + 紧挨着的数量文本（10万/54万、1200…）→ CostIconText 预制体（icon + decLb）。
    人类写法（FairnessTalentView/FairnessSummonView 的 costItem）：实例放消耗位，图标 skin 与数量写 overrides。"""
    rule = C.PREFAB_CFG.get("cost") or {}
    rel = rule.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel) if uuid else None
    if not uuid or not pd:
        return []
    ic, tc = rule["icon_child"], rule["text_child"]
    if ic not in pd["by_name"] or tc not in pd["by_name"]:
        return []
    min_i, maxi = rule["icon_min"], rule["icon_max"]
    tre = re.compile(rule["text_re"])
    icons = []
    for n in nodes:
        if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
            continue
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if not (min_i <= w <= maxi and min_i <= h <= maxi):
            continue
        nm = clean_name(n.get("name", ""))
        if any(nm.startswith(pre) for pre in C.ASSET_RULES["icon_exclude_prefix"]):
            continue
        icons.append((n, ex))
    out, used = [], set()
    for t in nodes:
        if id(t) in claimed or t.get("type") != "text":
            continue
        ts = t.get("textStyle") or {}
        txt = (ts.get("text") or "").strip()
        if not tre.match(txt):
            continue
        tx0, ty0, tx1, ty1 = extent(t)
        tcy = (ty0 + ty1) / 2.0
        ep, gmin, gmax = rule["edge_pad"], rule["gap_min"], rule["gap_max"]
        best = None
        for n, ex in icons:
            if id(n) in used or ex[0] > tx0 + ep or ex[2] < tx0 - gmax:
                continue
            if not (ex[1] - ep <= tcy <= ex[3] + ep):
                continue
            gap = tx0 - ex[2]
            if gmin <= gap <= gmax:
                d = abs((ex[1] + ex[3]) / 2.0 - tcy) + gap
                if best is None or d < best[0]:
                    best = (d, n, ex)
        if best is None:
            continue
        _, inode, iex = best
        used.add(id(inode))
        claimed.add(id(inode))
        claimed.add(id(t))
        ovs = []
        sk, _v = ctx.atlas.lookup(clean_name(inode.get("name", "")))
        if sk:
            ovs.append({"target": ic, "skin": sk, "useSourceSize": False})
        col = (ts.get("color") or "").lower()
        ov = {"target": tc, "text": txt, "fontSize": int(round(ts.get("size") or rule["default_font_size"]))}
        if col:
            ov["color"] = col
        ovs.append(ov)
        out.append({"rule": {"id": "cost_icon_text", "why": rule.get("why", "")[:60]}, "uuid": uuid, "rel": rel,
                    "name": rule["name"], "x": iex[0], "y": round(tcy - rule["y_offset"], 2),
                    "absorbed": [inode, t], "overrides": ovs, "done": False})
    return out


def find_prefab_binds(nodes, ctx):
    """在兄弟节点里找公共 prefab 的触发特征（rules/prefab_rules.json 的 bind / progress / kind=head_cluster）：
    detect 里每一项都要在同级找到一个对得上的层（名字+尺寸 / 切图名）；命中后 absorb 列出的层换成 prefab 实例节点，
    并用 overrides 填入设计值（进度、文本、头像贴图等）。"""
    out = []
    claimed = set()
    for rule in C.PREFAB_CFG.get("bind", []):
        rel = rule.get("prefab") or ""
        uuid = ctx.prefab_uuid(rel)
        if not uuid:
            continue
        if rule.get("kind") == "head_cluster":
            for b in find_head_binds(nodes, ctx, rule):
                if any(id(m) in claimed for m in b["absorbed"]):
                    continue
                for m in b["absorbed"]:
                    claimed.add(id(m))
                out.append(b)
            continue
        dets = rule.get("detect") or []
        if not dets:
            continue
        matched, ids, ok = [], set(), True
        for det in dets:
            tol = det.get("tol", C.GEOM["build"]["detect_tol"])
            hit = None
            for n in nodes:
                if id(n) in ids or id(n) in claimed:
                    continue
                if not _det_hit(n, det, ctx, tol):
                    continue
                hit = n
                break
            if hit is None:
                ok = False
                break
            ids.add(id(hit))
            matched.append(hit)
        if not ok:
            continue
        anames = rule.get("absorb") or [d.get("name") for d in dets]
        detnames = {re.sub(r"\s+", "", str(d.get("name") or "")) for d in dets}
        absorbed = []
        for n in nodes:
            raw = str(n.get("name") or "")
            rn = clean_name(raw)
            if not any(_name_eq(raw, an) or re.fullmatch(re.escape(clean_name(an)) + r"\d*", rn) for an in anames):
                continue
            # detect 重名的层只吸收真正命中的那个，避免误伤
            if re.sub(r"\s+", "", raw) in detnames and id(n) not in ids:
                continue
            absorbed.append(n)
        place = rule.get("place") or {}
        if "x" in place and "y" in place:
            x, y = place["x"], place["y"]
        else:
            src = None
            for n in absorbed + matched:
                if _name_eq(n.get("name", ""), place.get("from", "")):
                    src = n
                    break
            if src is None:
                src = matched[0]
            ex = extent(src)
            x, y = ex[0] + place.get("dx", 0), ex[1] + place.get("dy", 0)
        if any(id(m) in claimed for m in absorbed + matched):
            continue
        b = {"rule": rule, "uuid": uuid, "rel": rel, "name": _prefab_name(rule),
             "x": x, "y": y, "absorbed": absorbed, "matched": matched, "overrides": [], "done": False}
        if rule.get("size_from_detect"):
            ex = extent(matched[0])
            b["width"], b["height"] = num(ex[2] - ex[0]), num(ex[3] - ex[1])
        if rule.get("fill_text"):
            region = extent(matched[0])
            texts = []
            for n in nodes:
                if id(n) in ids or n.get("type") != "text":
                    continue
                cx, cy = _text_center(n)
                if region[0] <= cx <= region[2] and region[1] <= cy <= region[3]:
                    texts.append(n)
            ovs, used = fill_text_overrides(ctx, rel, texts, x, y)
            b["overrides"] += ovs
            absorbed += [n for n in texts if id(n) in used]
        if rule.get("override_bg") and b.get("width"):
            b["overrides"].append({"target": rule["bg_target"],
                                   "width": b["width"], "height": b["height"], "useSourceSize": False})
        for m in absorbed + matched:
            claimed.add(id(m))
        out.append(b)
    out += find_button_binds(nodes, ctx, claimed)
    out += find_cost_binds(nodes, ctx, claimed)
    out += find_star_rows(nodes, ctx, claimed)
    out += find_progress_binds([n for n in nodes if id(n) not in claimed], ctx)
    for b in out:
        if b["rule"].get("id") == "progress_bar":
            for m in b["absorbed"]:
                claimed.add(id(m))
    return out


def make_prefab_node(b, ox, oy, used, stats, ctx):
    nm = dedup(used, b["name"])
    stats["prefab"].append("%s <- %s" % (nm, b["rel"]))
    props = {"name": nm, "x": num(b["x"] - ox), "y": num(b["y"] - oy)}
    if b.get("width") is not None:
        props["width"] = num(b["width"])
    if b.get("height") is not None:
        props["height"] = num(b["height"])
    for k, v in (b.get("props_extra") or {}).items():
        props[k] = v
    node = {"type": "Prefab", "prefab": b["uuid"], "prefab_path": b["rel"], "props": props}
    ovs = ctx.resolve_overrides(b["rel"], b.get("overrides") or [])
    if ovs:
        node["overrides"] = ovs
    rule = b.get("rule") or {}
    stats.setdefault("decisions", []).append({
        "kind": "prefab", "node": nm, "prefab": b["rel"], "rule": rule.get("id") or "progress_bar",
        "absorbed": [m.get("name") for m in (b.get("absorbed") or []) if m is not None],
        "overrides": ["%s:%s" % (o.get("target"), ",".join(sorted(k for k in o if k != "target"))) for o in (b.get("overrides") or [])],
        "note": rule.get("why", "")[:60]})
    return node


def list_item_rule(base, w, h, tol=None, raw_name=None):
    """平铺行模板 -> 工程列表项 prefab。base 是 norm_base 后的基名（会去掉尾部数字，如 组 1 -> 组），
    所以同时用模板原始层名（clean_name 后）再比一次，规则里写的是设计稿里的真实层名。"""
    if tol is None:
        tol = C.GEOM["build"]["list_item_tol"]
    cands = [base]
    if raw_name:
        cands.append(clean_name(raw_name))
    for r in C.PREFAB_CFG.get("list_items", []):
        if not any(_name_eq(nm, r.get("name")) for nm in cands):
            continue
        if abs((w or 0) - r.get("w", -99)) <= tol and abs((h or 0) - r.get("h", -99)) <= tol:
            return r
    return None


def _prefab_and_merge(nodes, ctx, stats):
    # 公共 prefab 自动装配：命中特征（如 顶部 693x124 / 元宝资源+铜钱资源 散件）的层换成 prefab 实例
    pbinds = find_prefab_binds(nodes, ctx)
    by_abs = {}
    for b in pbinds:
        # 触发层（matched）也算在内：prefab 实例落在「它所有组成层里 z 序最低的那层」的位置，
        # 否则触发层在底层、被吸收层在上层时整个 prefab 会被画到上层内容之上（盖住行列表等）
        for m in b["absorbed"] + list(b.get("matched") or []):
            by_abs[id(m)] = b
    ctx.prefab_absorbed = set(by_abs)   # 已被 prefab 吸收的层不再作为 Button.label 候选
    rest = [n for n in nodes if id(n) not in by_abs]
    rest, merged_removed = merge_contained_stacks(rest)
    rest, absorbed_rows = absorb_inside_rows(rest)
    if absorbed_rows:
        merged_removed = set(merged_removed) | absorbed_rows   # 被吸进行 item 的根层小层不再单独出节点
    return (by_abs, rest, merged_removed)

def _interleave_nodes(nodes, by_abs, rest, merged_removed):
    # 合并后的行节点是新对象：主循环遍历用合并后的替换（被并掉的内层容器不再单独出节点）
    _nmap = {n.get("_merge_key"): n for n in rest if n.get("_merge_key") is not None}
    it_nodes = []
    for n in nodes:
        if id(n) in by_abs:
            it_nodes.append(n)
        elif id(n) in merged_removed:
            continue
        elif id(n) in _nmap:
            it_nodes.append(_nmap[id(n)])
        else:
            it_nodes.append(n)
    return it_nodes

def _collect_list_groups(rest, by_abs, stats):
    groups = find_groups(rest)

    def _grect(g):
        rs = [extent(m) for m in g["members"]]
        return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))

    # v1.6.6 List 区域严禁多层叠加：候选 List 范围内压着不属于该组的兄弟层（如两卡之间的箭头、行间独立小层）
    # → 滚动时这些层不会跟着联动，不能做成 List，退回普通 Box 组
    kept_groups = []
    for g in groups:
        gr = _grect(g)
        mset = set(id(m) for m in g["members"])
        lp = C.GEOM["build"]
        overlap = [n for n in rest if id(n) not in mset and _rinter(gr, extent(n)) > lp["list_overlap_px"]
                   and _rarea(extent(n)) < lp["list_overlap_area_frac"] * max(1, _rarea(gr))]
        if overlap:
            if stats is not None:
                stats["lists"].append("拒绝成 List(区域叠加): %s 被 %s 压住" % (
                    g["base"], "、".join(str(o.get("name")) for o in overlap[:3])))
            continue
        kept_groups.append(g)
    groups = kept_groups
    gid = {}
    consumed = set()
    for g in groups:
        for m in g["members"]:
            gid[id(m)] = g
            consumed.add(id(m))
    # 变高纵向 List（同宽/同左/间隔一致/主图同一张）——item 高度可以不同
    vgid = {}
    for g in find_vstack_groups([n for n in rest if id(n) not in consumed], exclude_ids=set(by_abs)):
        if any(id(m) in consumed for m in g["members"]):
            continue
        for m in g["members"]:
            vgid[id(m)] = g
            consumed.add(id(m))
    # 平铺散层列表：在常规 container 分组之外再识别一轮
    flat = find_flat_rows([n for n in rest if id(n) not in consumed], exclude_ids=set(by_abs))
    fid = {}
    flat_extra = set()
    for f in flat:
        # 只有行锚点 + 模板行伴生层参与「List 落位」；其它行的伴生层（第 2..N 行内容）整行收进 List 后不再单独生成，
        # 否则它们里 z 序最低的那个会把整个 List 拽到底层（被弹窗底图盖住）
        anchors = set(id(m) for m in f["rows"]) | set(id(m) for m in f["template_companions"])
        for m in f["members"]:
            if id(m) in anchors:
                fid[id(m)] = f
            else:
                flat_extra.add(id(m))
    return (gid, vgid, fid, flat_extra)

def _emit_nodes(it_nodes, ox, oy, stats, ctx, parent, by_abs, gid, vgid, fid, flat_extra):
    used = set()
    out = []
    for n in reversed(it_nodes):
        if id(n) in ctx.absorbed or id(n) in flat_extra:
            continue
        b = by_abs.get(id(n))
        if b is not None:
            if not b["done"]:
                b["done"] = True
                node = make_prefab_node(b, ox, oy, used, stats, ctx)
                if node:
                    out.append((None, node))
            continue
        g = gid.get(id(n))
        if g is not None:
            if g["done"]:
                continue
            g["done"] = True
            node = make_list(g, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        vg = vgid.get(id(n))
        if vg is not None:
            if vg.get("done"):
                continue
            vg["done"] = True
            node = make_vlist(vg, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        f = fid.get(id(n))
        if f is not None:
            if f["done"]:
                continue
            f["done"] = True
            node = make_flat_list(f, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        node = make_node(n, ox, oy, used, stats, ctx, parent)
        if node:
            out.append((id(n), node))
    return out


def convert_children(raw_nodes, ox, oy, stats, ctx, parent=None):
    nodes = [n for n in raw_nodes if n.get("visible", True) and not _degenerate(n) and not _off_canvas(n)]
    # 递归进子容器时保留外层 absorption 状态，返回后恢复
    prev_siblings, prev_absorbed = getattr(ctx, "siblings", None), getattr(ctx, "absorbed", set())
    ctx.siblings = nodes
    ctx.absorbed = set()
    by_abs, rest, merged_removed = _prefab_and_merge(nodes, ctx, stats)
    it_nodes = _interleave_nodes(nodes, by_abs, rest, merged_removed)
    gid, vgid, fid, flat_extra = _collect_list_groups(rest, by_abs, stats)
    out = _emit_nodes(it_nodes, ox, oy, stats, ctx, parent, by_abs, gid, vgid, fid, flat_extra)
    # 文本层可能先于所属 Button 被遍历；统一在遍历结束后剔除被吸收的层
    res = [s for rid, s in out if rid is None or rid not in ctx.absorbed]
    ctx.siblings, ctx.absorbed = prev_siblings, prev_absorbed
    # 视觉上在一起的兄弟层自动收进 Box 组（底板吸收 / 托盘拆分 / 相交合并 / 行带）
    res = auto_group(res, ctx, stats)
    # v1.7.0：规格层的规则网格（4x2 格子 / 3x1 卡片…）就地提升为 gridList（模板合并各格状态特性）
    return promote_grids(res, stats)



def make_list(g, ox, oy, used, stats, ctx, parent=None):
    rows = g["rows"]
    nrows = len(rows)
    cols = max(len(r["items"]) for r in rows)
    tpl = g.get("tmpl") or rows[0]["items"][0]
    tb = extent(tpl)
    itemW = g.get("cellW") or (tb[2] - tb[0])      # v1.7.0 网格：中位格尺寸（被光效撑大的格子不当模板）
    itemH = g.get("cellH") or (tb[3] - tb[1])
    if cols <= 1:
        bs = [extent(r["items"][0]) for r in rows]
        pitchY = (bs[-1][1] - bs[0][1]) / (nrows - 1) if nrows > 1 else itemH
        spaceY = pitchY - itemH
        totalH = pitchY * (nrows - 1) + itemH
        W = max(b[2] - b[0] for b in bs)
        rx, ry, sx, sy = 1, nrows, 0, spaceY
        kind = "rowList"
    else:
        row0 = rows[0]["items"]
        bxs = [extent(m) for m in row0]
        pitchX = (bxs[-1][0] - bxs[0][0]) / (cols - 1) if cols > 1 else 0
        pitchY = (extent(rows[-1]["items"][0])[1] - extent(rows[0]["items"][0])[1]) / (nrows - 1) if nrows > 1 else itemH
        if g.get("pitchX") is not None:            # v1.7.0 网格：按格心距算（格子 bbox 尺寸略有差异时不偏）
            pitchX, pitchY = g["pitchX"], g["pitchY"]
        spaceX = pitchX - itemW
        spaceY = pitchY - itemH
        W = pitchX * (cols - 1) + itemW
        totalH = pitchY * (nrows - 1) + itemH
        rx, ry, sx, sy = cols, nrows, spaceX, spaceY
        kind = "gridList"
    x, y = tb[0], tb[1]
    if g.get("origin"):
        x, y = g["origin"]
    nm_merge = "r%dx%d" % (cols, nrows)
    item = None
    # 奖励/道具格（102×102 左右的格子，格内是道具图+数量）→ itemRender 直接用公共 IconItem 预制体，
    # 工程惯例是 List 名 listAward、repeatX=列数、spaceX=列距-格宽（IconTweenItem 13 处是同款入场动画变体）
    ir = C.PREFAB_CFG["icon_item"]
    iuuid = ctx.prefab_uuid(ir.get("prefab") or "") if ir else None
    if (iuuid and tpl.get("type") == "container" and abs(itemW - ir["w"]) <= ir["tol"]
            and abs(itemH - ir["h"]) <= ir["tol"]):
        iname = os.path.splitext(os.path.basename(ir["prefab"]))[0]
        item = {"type": "Prefab", "prefab": iuuid, "prefab_path": ir["prefab"],
                "props": {"name": iname, "x": 0, "y": 0}}
        stats["prefab"].append("%s(itemRender) <- %s" % (iname, ir["prefab"]))
        stats.setdefault("decisions", []).append({
            "kind": "prefab", "node": iname, "prefab": ir["prefab"], "rule": "icon_item",
            "absorbed": ["(格内 %d 个道具图层)" % len(tpl.get("children") or [])], "overrides": [], "note": ir.get("why", "")[:60]})
    nm = dedup(used, (ir["list_name"] if item is not None else kind))
    if item is None:
        # v1.6.11：合并各 item 的状态特性（独有的状态元素并进模板、同槽位变体记账）
        others = [m for r in rows for m in r["items"] if m is not tpl]   # v1.7.0 模板不一定是首格（网格取中位格）
        extras, _vn = merge_row_variants(tpl.get("children", []), others, (x, y, x + itemW, y + itemH), stats, nm_merge)
        # raw 列表是「上层在前」；并进来的状态元素要画在行底图等之上 → 放最前（放末尾会被底图盖住看不见）
        item_kids = convert_children(extras + list(tpl.get("children") or []), x, y, stats, ctx,
                                     {"name": "List", "w": num(itemW), "h": num(itemH)})
        item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                         "width": num(itemW), "height": num(itemH)}, "children": item_kids}
    props = {"name": nm, "x": num(x - ox), "y": num(y - oy),
             "width": num(W), "height": num(totalH),
             "repeatX": rx, "repeatY": ry, "spaceX": num(sx), "spaceY": num(sy), "scrollType": 2,
             "_comp": C.ITEM_LIST_COMP}
    stats["lists"].append("%s %s r%dx%d %dx%d" % (nm, g["base"] or "(num)", rx, ry, num(W), num(totalH)))
    hit_abs = []
    for r0 in rows:
        for it in r0.get("items") or []:
            hit_abs += [str(x) for x in (it.get("_absorbed") or [])]
    if hit_abs:
        seen_a, uni_a = set(), []
        for x in hit_abs:
            if x not in seen_a:
                seen_a.add(x)
                uni_a.append(x)
        stats.setdefault("list_notes", []).append("%s 行内动态层吸进 item（模板只留首行那份，其余行=同槽位数据变体）: %s" % (
            nm, "、".join(uni_a)))
    return {"type": "List", "props": props, "children": [item]}


def icon_itemize(nodes, stats, ctx):
    """语义识别「道具空壳格」→ 公共 IconItem 实例（v1.6.19，rules/prefab_rules.json 的 icon_item.frame/count_re/pos）。

    命中的结构（缺一不可）：
      · Box 尺寸 ≈ icon_item.w/h（± tol）；
      · 恰好两层：① 底框 Image，切图基名 == icon_item.frame，尺寸铺满格子；
                  ② 右下角 Label（bbox 中心落在格子右半+下半，≥ pos[0]w / ≥ pos[1]h），文案是纯数量（count_re）。
    明确不命中（模型复核案例，别放进来）：
      · 概率公示 item = img_mp_huang + imgIcon(具体道具图) + txtRate("25%") → 三层、文案是概率不是数量，是已实例化的展示格；
      · 时装自选格 = 只有底框没有数量文本；主界面奖励格是 80% 缩放的 82×82 且带 tick/高亮等状态层。
    命中后整格换成 Prefab 节点（x/y=原 Box 左上角、不写宽高，用 prefab 根尺寸；空壳运行时按 itemId 填图标和数量）。
    """
    cfg = C.PREFAB_CFG.get("icon_item") or {}
    rel = cfg.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel) if rel else None
    if not uuid:
        return nodes
    rx, ry = cfg["pos"][:2]
    cre = re.compile(cfg["count_re"])
    w0, h0, tol = float(cfg["w"]), float(cfg["h"]), float(cfg["tol"])
    frame = cfg["frame"]
    fit_tol = C.GEOM["build"]["icon_item_fit_tol"]
    out, used = [], set()
    for n in nodes:
        tp = n.get("type")
        if tp in ("Box", "List") and n.get("children"):
            n["children"] = icon_itemize(n["children"], stats, ctx)
        hit = None
        if tp == "Box":
            p = n.get("props") or {}
            bw, bh = float(p.get("width") or 0), float(p.get("height") or 0)
            kids = n.get("children") or []
            if abs(bw - w0) <= tol and abs(bh - h0) <= tol and len(kids) == 2:
                im = next((k for k in kids if k.get("type") == "Image"), None)
                lb = next((k for k in kids if k.get("type") == "Label"), None)
                if im is not None and lb is not None:
                    ip, lp = im["props"], lb["props"]
                    base = os.path.splitext(os.path.basename(ip.get("skin") or ""))[0]
                    txt = str(lp.get("text") or "").strip()
                    fits = abs(float(ip.get("width") or 0) - bw) <= fit_tol and abs(float(ip.get("height") or 0) - bh) <= fit_tol
                    cx, cy = float(lp.get("x") or 0), float(lp.get("y") or 0)   # Label 存的是 bbox 中心
                    if base == frame and fits and cre.match(txt) and cx >= bw * rx and cy >= bh * ry:
                        hit = (base, txt, p)
        if hit:
            base, txt, p = hit
            nm = dedup(used, cfg["name"])
            used.add(nm)
            stats["prefab"].append("%s <- %s (语义: %s 底框 + 右下角数量 %r)" % (nm, rel, base, txt))
            stats.setdefault("decisions", []).append({
                "kind": "prefab", "node": nm, "prefab": rel, "rule": "icon_item(语义格)",
                "absorbed": [base, txt], "overrides": [],
                "note": cfg.get("why", "")[:60]})
            out.append({"type": "Prefab", "prefab": uuid, "prefab_path": rel,
                        "props": {"name": nm, "x": p.get("x"), "y": p.get("y")}})
        else:
            nm = (n.get("props") or {}).get("name")
            if nm:
                used.add(nm)
            out.append(n)
    return out


_SIG_PROP_KEYS = tuple(C.NAMING["item_reuse"]["signature_prop_keys"])


def _spec_sig(n):
    """节点结构签名（递归）：只比形态 / 贴图 / 文案 / 相对几何，不比节点名。用于「同屏结构一致」复用判定。"""
    if not isinstance(n, dict):
        return None
    p = n.get("props") or {}
    keep = []
    for k in _SIG_PROP_KEYS:
        v = p.get(k)
        if v is not None:
            keep.append((k, round(v, 3) if isinstance(v, float) else v))
    if n.get("prefab"):
        keep.append(("prefab", n["prefab"]))
        keep.append(("ovs", json.dumps(n.get("overrides") or [], sort_keys=True, ensure_ascii=False)))
    elif p.get("_comp"):
        keep.append(("comp", json.dumps(p["_comp"], sort_keys=True, ensure_ascii=False)))
    return (n.get("type"), tuple(keep), tuple(_spec_sig(c) for c in (n.get("children") or [])))


def _item_sig_key(box):
    """item 模板（或同构 Box）的比对键：(宽, 高, 子层结构签名元组)。"""
    p = box.get("props") or {}
    return (p.get("width"), p.get("height"), tuple(_spec_sig(c) for c in (box.get("children") or [])))


def _unit_stem(file):
    stem = file[:-3] if file.endswith(".lh") else file
    suf = C.NAMING["item_reuse"]["view_suffix"]
    return stem[:-len(suf)] if stem.endswith(suf) else stem


def plan_item_reuse(units, stats_list):
    """v1.6.21：同一批画板（同屏 + 跨屏）内结构完全一致的 item 模板只留一份，别处直接共用。

    第一遍（按 unit 顺序登记模板）：每个 List 的内联 itemRender Box 算 key=(宽, 高, 子层签名)：
      · key 没登记过 → 起名 <UnitStem>Item / Item2…（与 build_lh 自动命名一致），写在模板 Box 上 `_itemName: <名>`；
      · key 已登记过（同屏别的 List，或别的屏的模板）→ 模板 Box 标 `_alias: <已有 item 名>`，本屏不再建重复的
        item .lh，build_lh 把该 List 的 itemTemplate 直接指向别屏那份预制体（先登记者为准）。
    第二遍（整棵树）：任何非保护的普通 Box 命中已登记的 key → 换成
      {"type":"Prefab","_itemAlias":<item 名>,"props":{name,x,y,width,height}}，build_lh 解析成同一份 item 预制体实例
      （如概率公示 topAwardBox = FashionGalaProbItem）。
    保护范围：模板 Box 自身及其所有后代、模板的祖先、List 自身；签名只看结构/几何/文案/皮肤/组件，不看节点名。
    units / stats_list 一一对应；本函数就地改写 units 的树并把记账追加进对应 stats。
    """
    reg = {}            # key -> item 名（先登记者为准，决定 item .lh 落在哪一屏）
    used = set()
    iru = C.NAMING["item_reuse"]
    per_unit = []
    for u, st in zip(units, stats_list):
        stem = _unit_stem(u.get("file") or "Unit.lh")
        protected = set()
        k_own = [0]

        def protect(n):
            if isinstance(n, dict):
                protected.add(id(n))
                for c in n.get("children") or []:
                    protect(c)

        def collect(n, anc):
            if not isinstance(n, dict):
                return
            if n.get("type") == "List":
                ch = n.get("children") or []
                it = ch[0] if len(ch) == 1 else None
                if (isinstance(it, dict) and it.get("type") == "Box"
                        and (it.get("props") or {}).get("name") == C.NAMING["template_name"] and not it.get("prefab")):
                    protected.update(anc)
                    protected.add(id(n))
                    protect(it)
                    key = _item_sig_key(it)
                    if key in reg:
                        nm = reg[key]
                        it["_alias"] = nm
                        ln = (n.get("props") or {}).get("name")
                        st["prefab"].append("%s <- %s.lh（itemRender 结构一致，共用模板）" % (ln, nm))
                        st.setdefault("decisions", []).append({
                            "kind": "prefab", "node": ln, "prefab": nm + ".lh", "rule": "item_alias(共用 item 模板)",
                            "absorbed": ["itemRender 与 %s 结构完全一致" % nm],
                            "overrides": [], "note": "本屏不再新建重复的 item .lh，List.itemTemplate 直接指向该模板"})
                    else:
                        k_own[0] += 1
                        nm = stem + (iru["item_suffix"] if k_own[0] == 1 else iru["item_nth_fmt"] % k_own[0])
                        while nm in used:
                            nm += iru["dup_suffix"]
                        used.add(nm)
                        reg[key] = nm
                        it["_itemName"] = nm
            for c in n.get("children") or []:
                collect(c, anc + [id(n)])

        collect(u.get("tree"), [])
        per_unit.append((protected, st))

    def rewrite(lst, protected, st):
        out = []
        for n in lst:
            if not isinstance(n, dict):
                out.append(n)
                continue
            if n.get("children"):
                n["children"] = rewrite(n["children"], protected, st)
            if n.get("type") == "Box" and id(n) not in protected and not n.get("prefab"):
                p = n.get("props") or {}
                nm_item = reg.get(_item_sig_key(n))
                if nm_item:
                    nm = p.get("name")
                    st["prefab"].append("%s <- %s.lh（结构一致，共用 item 预制体）" % (nm, nm_item))
                    st.setdefault("decisions", []).append({
                        "kind": "prefab", "node": nm, "prefab": nm_item + ".lh", "rule": "item_reuse(结构一致)",
                        "absorbed": ["结构与 %s 的 itemRender 模板完全一致" % nm_item],
                        "overrides": [], "note": "不再重复铺静态 Box，直接共用该 item 预制体实例"})
                    out.append({"type": "Prefab", "_itemAlias": nm_item,
                                "props": {"name": nm, "x": p.get("x"), "y": p.get("y"),
                                          "width": p.get("width"), "height": p.get("height")}})
                    continue
            out.append(n)
        return out

    for u, (protected, st) in zip(units, per_unit):
        tr = u.get("tree") or {}
        tr["children"] = rewrite(tr.get("children") or [], protected, st)
    return units


def reuse_item_templates(nodes, stats, ctx, stem="Unit"):
    """单屏便捷入口（v1.6.20 旧接口，内部走 plan_item_reuse）：把 nodes 当成唯一一屏的 children。"""
    units = [{"file": stem + "View.lh", "tree": {"type": "Box", "props": {"name": "Root"}, "children": nodes}}]
    plan_item_reuse(units, [stats])
    return units[0]["tree"]["children"]


def _solid_color_node(n, raw_nm, mcol, ox, oy, used, stats):
    c = mcol.group(1).lower()
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    props = {"name": dedup(used, clean_name(raw_nm) or "colorBox"),
             "x": num(n.get("x", 0) - ox), "y": num(n.get("y", 0) - oy),
             "width": num(n.get("width", 0)), "height": num(n.get("height", 0)),
             "bgColor": "#" + c}
    stats["box"] += 1
    stats.setdefault("colors", []).append("%s -> #%s" % (raw_nm.strip(), c))
    return {"type": "Box", "props": props}

def _text_node(n, ox, oy, used, stats):
    tn = C.NAMING["text_node"]
    ts = n.get("textStyle") or {}
    txt = (ts.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
    if not txt.strip():
        return None
    size = int(round(ts.get("size") or tn["default_size"]))
    cx = n.get("x", 0) + n.get("width", 0) / 2.0
    cy = n.get("y", 0) + n.get("height", 0) / 2.0
    base = tn["prefix"] + C.rx(C.NAMING["patterns"]["text_space"]).sub("", txt)
    props = {"name": dedup(used, base[:tn["max_name"]]),
             "x": num(cx - ox), "y": num(cy - oy),
             "width": num(n.get("width", 0)), "height": num(n.get("height", 0)),
             "anchorX": 0.5, "anchorY": 0.5,
             "text": txt,
             "fontSize": size,
             "color": (ts.get("color") or tn["default_color"]).lower(),
             "fitContent": "yes", "align": "center", "valign": "middle"}
    # 多行段落（含换行符，或文本框明显高于一行字）: 项目现有写法是 wordWrap + fitContent=height（按宽度折行，高度自适应）
    # 行距（leading）引擎语义 = 额外行间距（行推进 = 字号 + leading；见引擎 Label 排版 n += height + leading）。
    # 设计稿/PSD 的 leading 是行距/行高，换算：额外间距 = round(psd_leading) - 字号（≤0 不写）。
    laya_lead = (int(round(ts["leading"])) - size) if ts.get("leading") else 0
    t_align = "left" if (ts.get("align") or "left") == "left" else "center"
    if "\n" in txt:
        # 设计稿已给出显式分行：硬换行，不再 wordWrap（否则引擎按文本框宽度二次折行，"20-10" 被拆行撑高溢出）。
        # 工程既有写法同此：无 wordWrap + fitContent=yes + align=center + anchor 0.5（如 lockLb「开服00天\n解锁」）。
        props.update({"text": "\n".join(ln.strip() for ln in txt.split("\n")).strip(),
                      "fitContent": "yes", "align": t_align})
        if laya_lead > 0:
            props["leading"] = laya_lead
        stats["wrap"] += 1
    elif n.get("height", 0) > size * tn["wrap_height_ratio"]:
        # 无换行符但文本框明显高于一行字：按宽度自动折行，高度自适应（工程既有写法 wordWrap + fitContent=height）
        props.update({"wordWrap": True, "fitContent": "height", "align": t_align})
        if laya_lead > 0:
            props["leading"] = laya_lead
        stats["wrap"] += 1
    if ts.get("bold"):
        props["bold"] = True
    stats["label"] += 1
    return {"type": "Label", "props": props}

def _lookup_image_skin(n, nm0, w, h, t, ctx, stats, parent):
    skin, via = ctx.atlas.lookup(nm0)
    # 工程已有切图的乱名/中文名图层（rules/name_alias.json：图层名 + 尺寸都对上才认）
    if not skin:
        rule = alias_lookup(nm0, w, h)
        if rule:
            stem = os.path.splitext(os.path.basename(rule["skin"]))[0]
            cands = ctx.atlas.idx.get(stem) or []
            if rule["skin"] in cands or (not cands and os.path.exists(os.path.join(ctx.atlas.assets, rule["skin"]))):
                skin, via = rule["skin"], "alias"
            elif cands:
                skin, via = cands[0], "alias"
    hit, hit_rel, rej, bbfit = None, None, [], None
    cvfit = None
    if not skin and ctx.search is not None:
        hit = ctx.search.lookup(nm0, w, h, nm0.startswith(C.NAMING["button_prefix"]))
        rej = list(getattr(ctx.search, "last_rejected", None) or [])
        if hit:
            hit_rel = ctx.search.rel(hit)
            bbfit = ctx.search.bbox_fit(hit, w, h)
            cvfit = None if bbfit else ctx.search.canvas_fit(hit, w, h)
            if ctx.copy_found:
                rel = ctx.import_found(hit)
                if rel:
                    skin, via = rel, "search"
    if skin and not bbfit and via not in ("cover",):
        # 工程 atlas 里已有的切图（含上次 --copy-found 拷进来的）同样按透明留白内容区对齐
        bbfit = ctx.atlas.bbox_fit(skin, w, h)
    if skin and not bbfit and not cvfit and via not in ("cover",):
        # 已在 atlas 的整屏底图（上次 --copy-found 拷入的 .jpg，或工程原有）：同样按半幅美术认（jpg 无 alpha，bbox_fit 认不出）
        cvfit = canvas_half_fit(ctx.atlas.natural_size(skin), w, h)
    cov = None
    if not skin and ctx.cover_missing:
        cov = ctx.cover_crop(n, w, h)
        if cov:
            skin, via = cov[0], "cover"
    if not skin:
        item = {"name": nm0 or n.get("name"), "w": w, "h": h, "type": t}
        if n.get("pixel"):
            item["pixel"] = True
        if hit_rel:
            item["found"] = hit_rel
        if rej:
            item["rejected"] = rej[:3]
        item.update(_parent_info(parent))
        stats["skip"].append(item)
        return None
    if via in ("fuzzy", "exact-norm"):
        stats["fuzzy"].append("%s->%s" % (nm0, os.path.splitext(os.path.basename(skin))[0]))
    elif via == "alias":
        stats.setdefault("alias", []).append("%s->%s" % (nm0, skin))
    elif via == "search":
        stats["found"].append("%s->%s (来自 %s)" % (nm0, skin, hit_rel))
    elif via == "cover":
        item = {"name": nm0 or n.get("name"), "w": w, "h": h, "type": t, "covered": skin}
        if n.get("pixel"):
            item["pixel"] = True
        item.update(_parent_info(parent))
        stats.setdefault("covered", []).append(item)
        stats.setdefault("coverlog", []).append("%s: raw %sx%s@%s,%s -> %s（preview 裁切占位，图里已烤进文字/头像，不可直接上线）" % (
            nm0, w, h, n.get("x", 0), n.get("y", 0), skin))
    if cov:
        bx, by, bw_, bh_ = cov[1], cov[2], cov[3], cov[4]
    elif cvfit:
        # 整屏底图只有半幅美术（jpg 无 alpha，bbox_fit 认不出）：按原图自然尺寸顶对齐摆，不拉伸到整画布
        bx, by, bw_, bh_ = n.get("x", 0), n.get("y", 0), cvfit[0], cvfit[1]
        stats.setdefault("pxfit", []).append("%s: raw %sx%s@%s,%s -> 整屏底图取原图 %sx%s@%s,%s（半幅美术，顶对齐不拉伸）" % (
            nm0, w, h, n.get("x", 0), n.get("y", 0), bw_, bh_, bx, by))
    elif bbfit:
        # 整张素材四周透明留白、内容区才是设计稿节点：整张按自然尺寸摆，内容区左上对齐节点 (x, y)
        nat = ctx.atlas.natural_size(skin) or ctx.search.size(hit) or (w, h)
        bx, by, bw_, bh_ = n.get("x", 0) - bbfit[0], n.get("y", 0) - bbfit[1], nat[0], nat[1]
        stats.setdefault("pxfit", []).append("%s: raw %sx%s@%s,%s -> 整张素材 %sx%s@%s,%s（透明留白 bbox 内容区 %sx%s 对齐节点）" % (
            nm0, w, h, n.get("x", 0), n.get("y", 0), bw_, bh_, bx, by, bbfit[2], bbfit[3]))
    else:
        bx, by, bw_, bh_ = n.get("x", 0), n.get("y", 0), w, h
    return {"skin": skin, "via": via, "hit": hit, "hit_rel": hit_rel, "bbfit": bbfit, "cov": cov, "bx": bx, "by": by, "bw_": bw_, "bh_": bh_}

def _image_props(n, ox, oy, used, stats, ctx, nm0, skin, r):
    props = {"name": dedup(used, nm0 or "img"),
             "x": num(r["bx"] - ox), "y": num(r["by"] - oy),
             "width": num(r["bw_"]), "height": num(r["bh_"]), "skin": skin, "color": "#ffffff"}
    w, h = r["bw_"], r["bh_"]
    base = os.path.splitext(os.path.basename(skin))[0]
    if base in ctx.bg_rules:
        r = ctx.bg_rules[base]
        props.update({"x": r.get("x", props["x"]), "y": r["y"], "width": r["w"], "height": r["h"], "useSourceSize": True})
    elif ctx.use_grid:
        nat = ctx.atlas.natural_size(skin)
        ntol = C.GEOM["natural_size_tol"]
        if nat and (abs(nat[0] - w) > ntol or abs(nat[1] - h) > ntol) and w > 0 and h > 0:
            g = ctx.grid_db.get(base) or ctx.atlas.meta_grid(skin)   # 经验库优先，其次切图 .meta 自带的九宫格
            if g:
                props["sizeGrid"] = g
                stats["grid"] += 1
    stats["image"] += 1
    return (props, base, w, h)

def _button_state(n, ox, oy, props, base, skin, nat, w, h, stats, ctx):
    st = C.STYLES["button"]
    sn = 1
    selected = False
    whole = False
    if nat and h > 0 and w > 0:
        # 竖排多态整图（高 = 单态高 × 状态数）的两种设计稿导出形态：
        #   a) 整图高 ≈ 节点高 × N（节点只露出/贴齐切图本身）；
        #   b) 节点被整体等比缩放（如两态页签切图 120x204 在设计稿里缩到 104x87）：
        #      整图高 / 单态应有高 = nat_h × (节点宽/切图宽) / 节点高 —— 不能只比自然高/节点高。
        cands = [nat[1] / float(h)]
        if nat[0]:
            cands.append(nat[1] * float(w) / (nat[0] * float(h)))
        for ratio in cands:
            for s_num in st["state_nums"]:
                if abs(ratio - s_num) < st["state_ratio_tol"]:
                    sn = s_num
                    break
            if sn > 1:
                break
        # 竖排两态整图页签（如 120x204，上暗态/下亮态，文字烤在切图里）：官方 Button.stateNum=2
        # 按竖直等比切分，节点尺寸必须等于单态，否则引擎会把单态压扁。
        # 两种设计稿导出形态：
        #   a) 整张两层当一层导出（h≈整图高）：单态贴底（y += h - sh），可见下半亮态 → selected=true；
        #   b) 只露出局部高度（底边与亮态齐平）：同规范到单态高并底对齐，
        #      再用 preview 像素比判定当前态（暗态=未选，亮态=选中）。
        vertical_sheet = (nat[1] >= st["vertical_min_aspect"] * nat[0]
                          and w >= st["vertical_width_min_frac"] * nat[0]
                          and abs(w - nat[0]) <= st["vertical_width_tol"])
        sh = int(nat[1] // 2)
        whole_sheet = sn == 1 and vertical_sheet and abs(nat[1] - h) <= st["whole_height_tol"] and h >= st["vertical_min_aspect"] * nat[0]
        short_tab = sn == 2 and vertical_sheet and abs(h - sh) <= max(st["short_tab_tol_px"], sh * st["short_tab_tol_frac"])
        if whole_sheet or short_tab:
            nw = num(nat[0])
            props["x"] = num(n.get("x", 0) - ox + (w - nat[0]) / 2.0)
            props["y"] = num(n.get("y", 0) - oy + h - sh)   # 底边对齐，两页签顶边齐平
            props["width"] = nw
            props["height"] = num(sh)
            sn = 2
            if whole_sheet:
                selected = True
            whole = True
            stats.setdefault("tabs", []).append("%s -> %sx%s stateNum=2%s" % (
                base, nw, sh, " selected" if selected else ""))
    if sn >= 2 and not whole:
        selected = detect_button_selected(ctx, n, skin, nat, sn, n.get("width", 0), n.get("height", 0))
    if sn >= 2 and whole and props["height"] != n.get("height", 0):
        # short_tab：按规范后的单态尺寸与 preview 比态（原节点局部高度对应 state0/state1）
        selected = detect_button_selected(ctx, n, skin, nat, sn, n.get("width", 0), n.get("height", 0))
    return (sn, selected, whole)


def _button_label(n, ox, oy, props, used, ctx, sn, selected):
    st = C.STYLES["button"]
    label_from, label_mode, label_kids = None, None, None
    hit = find_button_label(ctx, n, n.get("width", 0), n.get("height", 0))
    if hit:
        tnode, txt, fsize, col = hit
        if sn >= 2:
            ctx.absorbed.add(id(tnode))
            label_from, label_mode = txt, "label"
            props["label"] = txt
            props["labelSize"] = fsize
            # 工程标准写法：未选色与选中色按设计稿当前显态分配；selected 时设计稿字色即 down(选中)色
            if selected:
                props["labelColors"] = "%s,%s,%s" % (st["label_color_up_unselected"], st["label_color_up_unselected"], col)
            else:
                props["labelColors"] = col + "," + col + "," + st["label_color_down_selected"]
        else:
            tcx = tnode.get("x", 0) + tnode.get("width", 0) / 2.0
            tcy = tnode.get("y", 0) + tnode.get("height", 0) / 2.0
            bcx = ox + props.get("x", 0) + (props.get("width", 0) or 0) / 2.0
            bcy = oy + props.get("y", 0) + (props.get("height", 0) or 0) / 2.0
            ctx.absorbed.add(id(tnode))
            label_from = txt
            ctol = st["label_center_tol"]
            if abs(tcx - bcx) <= ctol and abs(tcy - bcy) <= ctol:
                label_mode = "label"
                props["label"] = txt
                props["labelSize"] = fsize
                props["labelColors"] = col + "," + col + "," + col
            else:
                label_mode = "child"
                lb = C.STYLES["label"]
                label_kids = [{"type": "Label", "props": {
                    "name": dedup(used, st["child_label_name"]), "x": num(tcx - (ox + props.get("x", 0))),
                    "y": num(tcy - (oy + props.get("y", 0))),
                    "width": num(tnode.get("width", 0)), "height": num(tnode.get("height", 0)),
                    "anchorX": 0.5, "anchorY": 0.5, "text": txt, "fontSize": fsize,
                    "color": col, "fitContent": lb["fit_content"], "align": lb["align"], "valign": lb["valign"]}}]
    return (label_from, label_mode, label_kids)

def _button_decision(n, ox, oy, stats, ctx, props, base, sn, selected, whole, label_from, label_mode):
    # ---- 决策记录（给模型复核用）：脚本/态/选中态都是可被模型推翻的判断 ----
    rd_names = ctx.reddot_names or set()
    fac = (ctx.facts or {}).get("buttons", {}).get("reddot_skins", {}) if ctx.facts else {}
    dec = {"kind": "button", "node": props["name"], "skin": base, "stateNum": sn,
           "selected": bool(props.get("selected")), "wholeTab": bool(whole),
           "buttonTs": True, "reddot": base in rd_names, "label": label_from or ""}
    if whole and props["height"] != n.get("height", 0):
        dec["how"] = "竖排两态页签：按官方 stateNum=2 规范成单态尺寸 %sx%s 并底对齐（%s）" % (
            props["width"], props["height"], "下半亮态 selected" if selected else "上半暗态未选")
    elif whole:
        dec["how"] = "切图是竖排两态整图(高≈2×宽)，按官方 stateNum=2 取单态尺寸贴底并标 selected"
    elif selected:
        dec["how"] = "多态按钮：用 preview.png 裁剪区域与各 state 切图比像素，判定为选中态"
    elif sn >= 2:
        dec["how"] = "多态按钮：切图自然尺寸与节点尺寸的比例≈%d 个状态（竖排整图按状态切分、按节点尺寸缩放绘制），preview 比对为未选态" % sn
    else:
        dec["how"] = "按切图自然尺寸/节点尺寸比例推断 stateNum（单态）"
    if label_from and label_mode == "label":
        dec["how"] += "；吸收设计稿文本「%s」→ Button.label/labelColors" % label_from
    elif label_from and label_mode == "child":
        dec["how"] += "；吸收按钮上的设计稿文本「%s」→ Button 子 Label（文字不在按钮矩形正中/切图带透明留白，随按钮移动）" % label_from
    dec["note"] = ""
    if base in rd_names:
        dec["note"] = "红点：模型通过 --reddot 指定挂 Reddot.ts"
    elif fac.get(base):
        dec["note"] = "工程里同皮肤按钮有 Reddot.ts 先例 ×%d；本次未挂（要挂请加 --reddot %s）" % (fac.get(base), base)
    stats.setdefault("decisions", []).append(dec)


def _button_from_image(n, ox, oy, used, stats, ctx, props, skin, base, w, h):
    # btn_ 开头的切图按工程写法生成 Button；stateNum 由切图自然高/节点高推断（如多态按钮）
    nat = ctx.atlas.natural_size(skin)
    sn = 1
    sn, selected, whole = _button_state(n, ox, oy, props, base, skin, nat, w, h, stats, ctx)
    bt = C.STYLES["button"]
    props.update({"stateNum": sn, "label": "", "labelSize": bt["label_size_default"],
                  "labelColors": bt["label_colors_default"],
                  "labelAlign": "center", "labelVAlign": "middle"})
    if sn >= 2 and selected:
        props["selected"] = True
    label_from, label_mode, label_kids = _button_label(n, ox, oy, props, used, ctx, sn, selected)
    props["_comp"] = _button_comps(base, ctx)
    stats["button"] = stats.get("button", 0) + 1
    _button_decision(n, ox, oy, stats, ctx, props, base, sn, selected, whole, label_from, label_mode)
    btn_node = {"type": "Button", "props": props}
    if label_kids:
        btn_node["children"] = label_kids
    return btn_node


def _image_node(n, ox, oy, used, stats, ctx, parent, t):
    nm0 = clean_name(n.get("name", ""))
    w, h = num(n.get("width", 0)), num(n.get("height", 0))
    r = _lookup_image_skin(n, nm0, w, h, t, ctx, stats, parent)
    if r is None:
        return None
    props, base, w, h = _image_props(n, ox, oy, used, stats, ctx, nm0, r["skin"], r)
    bp = C.NAMING["button_prefix"]
    if base.startswith(bp) and w >= C.STYLES["button"]["min_w"] and h >= C.STYLES["button"]["min_h"]:
        return _button_from_image(n, ox, oy, used, stats, ctx, props, r["skin"], base, w, h)
    return {"type": "Image", "props": props}


def make_node(n, ox, oy, used, stats, ctx, parent=None):
    t = n.get("type")
    raw_nm = str(n.get("name") or "")
    # 纯色块图层（如 排行榜的「纯色：e1eef5」）：工程现有实现就是 Box bgColor，不是切图
    mcol = C.rx(C.CLASSIFY["patterns"]["solid"]).match(raw_nm.strip())
    if mcol and t in ("unknown", "shape", "image", "container"):
        return _solid_color_node(n, raw_nm, mcol, ox, oy, used, stats)
    if t == "text":
        return _text_node(n, ox, oy, used, stats)
    if t in ("unknown", "shape", "image"):
        return _image_node(n, ox, oy, used, stats, ctx, parent, t)
    if t == "container":
        b = extent(n)
        nm0 = clean_name(n.get("name", "")) or "box"
        bw, bh = num(b[2] - b[0]), num(b[3] - b[1])
        anc = list((parent or {}).get("anc") or []) + [[nm0, bw, bh]]
        kids = convert_children(n.get("children", []), b[0], b[1], stats, ctx, {"name": nm0, "w": bw, "h": bh, "anc": anc})
        if not kids:
            it = {"name": nm0, "type": "emptyContainer"}
            it.update(_parent_info(parent))
            stats["skip"].append(it)
            return None
        props = {"name": dedup(used, nm0),
                 "x": num(b[0] - ox), "y": num(b[1] - oy),
                 "width": bw, "height": bh}
        stats["box"] += 1
        return {"type": "Box", "props": props, "children": kids}
    it = {"name": "%s:%s" % (t, n.get("name")), "type": t or "?"}
    it.update(_parent_info(parent))
    stats["skip"].append(it)
    return None
