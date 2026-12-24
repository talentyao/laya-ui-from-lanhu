# -*- coding: utf-8 -*-
"""自动分组与网格提升（List 候选的结构整理）。"""
import copy
from collections import defaultdict

import ts_config as C
from ts_geom import (_degenerate, extent, _off_canvas, _node_wh, _rect, _rarea, _rinter,
                     _runion, _shift_node, _group_stem, CANVAS_W, CANVAS_H,
                     _srect, _shift_spec, _spec_kind, _spec_des, _isame_slot, _vbase)
from ts_names import clean_name, dedup, norm_base, num

AREA = CANVAS_W * CANVAS_H


def _canvas_area():
    return C.CANVAS_W * C.CANVAS_H

def _ag_make_group(members, nm, kind, used):
        r = _runion([e["r"] for e in members])
        gx, gy = r[0], r[1]
        children = [_shift_node(e["n"], gx, gy) for e in members]
        node = {"type": "Box", "props": {"name": nm, "x": num(gx), "y": num(gy),
                                          "width": num(r[2] - gx), "height": num(r[3] - gy)}, "children": children}
        C.AUTO_NODE_IDS.add(id(node))
        return {"n": node, "r": r, "kind": kind}

def _ag_inset(ents_list, idxs, g):
        """删除 idxs（升序）对应项，在最小下标处插入 g。"""
        lead = idxs[0]
        keep = [e for k, e in enumerate(ents_list) if k not in set(idxs)]
        return keep[:lead] + [g] + keep[lead:]

def _ag_surface_absorb(ents, used, log):
    # ---- A 底板吸收（从小到大处理底板，角标/小底板先成组再被更大的底板吸收）----
    lg = C.GEOM["layout"]
    area = _canvas_area()
    max_a = area * C.SURFACE_MAX_FRAC
    cover = lg["surface_absorb_cover"]
    while True:
        cand = sorted((_rarea(ents[i]["r"]), i) for i, e in enumerate(ents)
                      if e["kind"] is None and e["n"].get("type") == "Image" and 0 < _rarea(ents[i]["r"]) <= max_a)
        done = False
        surfs = [(i, _rarea(e["r"]), e["r"]) for i, e in enumerate(ents)
                 if e["kind"] is None and e["n"].get("type") == "Image" and 0 < _rarea(e["r"]) <= max_a]
        for sa, i in cand:
            s = ents[i]
            sr = s["r"]
            mem = []
            for j, e in enumerate(ents):
                if j == i:
                    continue
                if e["n"].get("type") in ("Prefab", "List"):
                    continue
                ea = _rarea(e["r"])
                if ea <= 0 or ea >= sa:
                    continue
                if _rinter(e["r"], sr) / ea < cover:
                    continue
                # 只归「最上层盖住它的那块底板」：提示气泡的气泡底画在加成格之上，压住格子的那行字属于气泡，
                # 不能被格子底图吸走（否则气泡只剩半截）
                top = max((si for si, ar, rr in surfs if ar > ea and _rinter(e["r"], rr) / ea >= cover), default=i)
                if top != i:
                    continue
                mem.append(j)
            if not mem:
                continue
            # 只认「底板在成员下面」（draw 序在前）或成员完全被包住；底板若在上层盖住内容（如高亮框）也允许：框是底板之一
            idxs = sorted([i] + mem)
            mem_ents = [ents[k] for k in idxs]
            sname = (s["n"].get("props") or {}).get("name") or "img"
            nm = dedup(used, "grp_" + _group_stem(sname))
            g = _ag_make_group(mem_ents, nm, "surface", used)
            log("%s %sx%s ← 底板 %s + %d 层" % (nm, num(g["r"][2] - g["r"][0]), num(g["r"][3] - g["r"][1]), sname, len(mem)))
            ents = _ag_inset(ents, idxs, g)
            done = True
            break
        if not done:
            break
    return ents

def _ag_collapse(ents, ctx, used):
    # ---- B1 单孩子 Box 壳（孩子和盒子一样大且贴 0,0）→ 用孩子替换 ----
    ct = C.GEOM["layout"]["collapse_tol"]
    def collapse(ents):
        out = []
        for e in ents:
            n, r = e["n"], e["r"]
            ch = n.get("children") or []
            if n.get("type") == "Box" and len(ch) == 1:
                c = ch[0]
                cr = _rect(c, ctx)
                if abs(cr[0]) <= ct and abs(cr[1]) <= ct and abs(cr[2] - (r[2] - r[0])) <= ct and abs(cr[3] - (r[3] - r[1])) <= ct:
                    c2 = _shift_node(c, -r[0], -r[1])
                    c2["props"]["name"] = dedup(used, (c2.get("props") or {}).get("name") or "box")
                    out.append({"n": c2, "r": r, "kind": e["kind"] or ("surface" if id(c) in C.AUTO_NODE_IDS else None)})
                    continue
            out.append(e)
        return out
    return collapse(ents)

def _ag_dissolve(ents, ctx, used, log):
    # ---- B2 散装托盘：Box 的孩子全是同规格、互不相交的底板小组（组 11 = 并排两格）→ 提级为独立小组 ----
    lg = C.GEOM["layout"]
    def dissolve(ents):
        out = []
        for e in ents:
            n, r = e["n"], e["r"]
            ch = n.get("children") or []
            if n.get("type") == "Box" and len(ch) >= 2 and all(c.get("type") == "Box" and (c.get("children") or []) and id(c) in C.AUTO_NODE_IDS for c in ch):
                crs = [_rect(c, ctx) for c in ch]
                disj = all(_rinter(crs[a], crs[b]) <= lg["dissolve_inter_frac"] * max(1.0, min(_rarea(crs[a]), _rarea(crs[b])))
                           for a in range(len(ch)) for b in range(a + 1, len(ch)))
                areas = [_rarea(x) for x in crs]
                if disj and areas and max(areas) <= min(areas) * lg["dissolve_area_ratio"]:
                    log("%s(托盘) 拆成 %d 个独立小组" % ((n.get("props") or {}).get("name"), len(ch)))
                    for c, cr in zip(ch, crs):
                        c2 = _shift_node(c, -r[0], -r[1])
                        c2["props"]["name"] = dedup(used, (c2.get("props") or {}).get("name") or "box")
                        out.append({"n": c2, "r": [cr[0] + r[0], cr[1] + r[1], cr[2] + r[0], cr[3] + r[1]], "kind": "surface"})
                    continue
            out.append(e)
        return out
    return dissolve(ents)

def _ag_merge_overlap(ents, used, log):
    # ---- C1 相交 Box 合并 ----
    lg = C.GEOM["layout"]
    def merge_overlap(ents):
        while True:
            hit = None
            boxes = [i for i, e in enumerate(ents) if e["n"].get("type") == "Box" and (e["n"].get("children") or [])]
            for a in range(len(boxes)):
                for b in range(a + 1, len(boxes)):
                    i, j = boxes[a], boxes[b]
                    ra, rb = _rarea(ents[i]["r"]), _rarea(ents[j]["r"])
                    if min(ra, rb) <= 0:
                        continue
                    inter = _rinter(ents[i]["r"], ents[j]["r"])
                    # 两块大小相当（min/max ≥ 0.5）且相交 ≥ 较小者 60% 才算同一块（标题+分割线 与 格子区）；
                    # 小卡片整个落在大容器里(面积差几个量级)不算——那是从属关系，不能并进外层
                    if inter >= lg["merge_overlap_frac"] * min(ra, rb) and min(ra, rb) >= lg["merge_area_ratio"] * max(ra, rb):
                        hit = (i, j, inter / min(ra, rb))
                        break
                if hit:
                    break
            if not hit:
                return ents
            i, j = hit[0], hit[1]
            mem = [ents[k] for k in sorted((i, j))]
            na = (mem[0]["n"].get("props") or {}).get("name") or "box"
            nb = (mem[1]["n"].get("props") or {}).get("name") or "box"
            nm = dedup(used, "grp_" + _group_stem(na))
            g = _ag_make_group(mem, nm, "merged", used)
            log("%s = %s + %s（相交 %d%%）" % (nm, na, nb, int(100 * hit[2])))
            ents = _ag_inset(ents, sorted((i, j)), g)
    return merge_overlap(ents)

def _ag_band_leaves(ents, used, log):
    # ---- C2 行带：散层（文字/小图/小 prefab/Button）上下间隙 ≤band_gap 且左右间隙 ≤band_gap 的连通块 → 一行 Box ----
    lg = C.GEOM["layout"]
    area = _canvas_area()
    def band_leaves(ents):
        def ok(e):
            t = e["n"].get("type")
            a = _rarea(e["r"])
            if a <= 0 or a > area * C.SURFACE_MAX_FRAC or e["kind"] is not None or t in ("Box", "List"):
                return False
            return t in lg["band_types"] and (t != "Prefab" or a <= area * lg["band_prefab_area_frac"])
        idx = [i for i, e in enumerate(ents) if ok(e)]
        par = {i: i for i in idx}
        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        gap = lg["band_gap"]
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                i, j = idx[a], idx[b]
                ri, rj = ents[i]["r"], ents[j]["r"]
                if max(ri[1], rj[1]) - min(ri[3], rj[3]) <= gap and max(ri[0], rj[0]) - min(ri[2], rj[2]) <= gap:
                    par[find(i)] = find(j)
        comp = defaultdict(list)
        for i in idx:
            comp[find(i)].append(i)
        kill, repl = set(), {}
        for _, ms in comp.items():
            if len(ms) < 2:
                continue
            ms.sort()
            mem = [ents[k] for k in ms]
            if not any(m["n"].get("type") in ("Button", "Prefab") for m in mem):
                continue   # 只收「操作行」（带按钮/预制体，如底栏 文字+取消/确认）；标题+分割线之类不收
            nm = dedup(used, "grp_" + _group_stem((mem[0]["n"].get("props") or {}).get("name") or "row"))
            g = _ag_make_group(mem, nm, "band", used)
            log("%s 行带 = %s" % (nm, " + ".join(((m["n"].get("props") or {}).get("name") or "?") for m in mem)))
            kill.update(ms)
            repl[ms[0]] = g
        if not kill:
            return ents
        out = []
        for k, e in enumerate(ents):
            if k in kill:
                if k in repl:
                    out.append(repl[k])
                continue
            out.append(e)
        return out
    return band_leaves(ents)

def _ag_merge_grid_lists(ents, stats, log):
    # ---- D 单行 List 合成网格：同一父容器里「同规格的单行 List」上下等距排列 → 一个网格 List ----
    # 设计稿常把每行单独编组（组 11217）或一行散一层，逐层识别会拆成 listAward / listAward_2；
    # 合成后 repeatX=列数、repeatY=行数、spaceY=行距-格高（工程人类版一个奖励面板就是一个 4×2 的 List）。
    def tmpl_sig(n):
        ch = n.get("children") or []
        if not ch:
            return None
        c = ch[0]
        cp = c.get("props") or {}
        if c.get("type") == "Prefab":
            return ("Prefab", c.get("prefab_path") or c.get("prefab"), cp.get("width"), cp.get("height"))
        return ("Box", cp.get("width"), cp.get("height"),
                tuple((k.get("type"), (k.get("props") or {}).get("skin"), (k.get("props") or {}).get("name"))
                      for k in (c.get("children") or [])[:8]))

    def blocks(rk, ra, rb):
        """两行之间夹了别的兄弟（标题/按钮等）就不合并；包含整体区域的底框不算夹东西。"""
        uni = [ra[0], ra[1], ra[2], rb[3]]
        if _rinter(rk, uni) <= 0:
            return False
        contains = rk[0] <= ra[0] + 2 and rk[1] <= ra[1] + 2 and rk[2] >= ra[2] - 2 and rk[3] >= rb[3] - 2
        return not contains

    def merge_grid_lists(ents):
        lg = C.GEOM["layout"]
        buckets = defaultdict(list)
        for i, e in enumerate(ents):
            n = e["n"]
            if n.get("type") != "List" or e["kind"] is not None:
                continue
            p = n.get("props") or {}
            if (p.get("repeatY") or 1) != 1 or (p.get("repeatX") or 1) < 2:
                continue
            sg = tmpl_sig(n)
            if sg is None:
                continue
            key = (sg, num(p.get("width")), num(p.get("repeatX")), num(p.get("spaceX")), num(p.get("x")))
            buckets[key].append(i)
        kill = set()
        for _, idxs in buckets.items():
            if len(idxs) < 2:
                continue
            idxs.sort(key=lambda i: (ents[i]["r"][1], ents[i]["r"][0]))
            runs, cur = [], [idxs[0]]
            for i in idxs[1:]:
                a, b = ents[cur[-1]], ents[i]
                pitch = b["r"][1] - a["r"][1]
                if len(cur) == 1:
                    ok = pitch >= (a["r"][3] - a["r"][1]) * lg["gridlist_min_pitch_frac"]
                else:
                    p0 = ents[cur[1]]["r"][1] - ents[cur[0]]["r"][1]
                    ok = abs(pitch - p0) <= max(lg["gridlist_pitch_tol_px"], p0 * lg["gridlist_pitch_tol_frac"])
                if ok and not any(k not in cur and k != i and blocks(ents[k]["r"], ents[cur[0]]["r"], b["r"])
                                  for k in range(len(ents))):
                    cur.append(i)
                else:
                    runs.append(cur)
                    cur = [i]
            runs.append(cur)
            for run in runs:
                if len(run) < 2 or any(i in kill for i in run):
                    continue
                p = ents[run[0]]["n"]["props"]
                itemH = num(p.get("height"))
                ys = [ents[i]["r"][1] for i in run]
                pitch = (ys[-1] - ys[0]) / float(len(run) - 1)
                names = [ents[i]["n"]["props"].get("name") for i in run]
                p["repeatY"] = len(run)
                p["spaceY"] = num(pitch - itemH)
                p["height"] = num(itemH + pitch * (len(run) - 1))
                log("%s 单行 List 合成网格：%s → repeatX=%s repeatY=%d spaceY=%s" % (
                    p.get("name"), " + ".join(str(x) for x in names), p.get("repeatX"), len(run), num(pitch - itemH)))
                if stats is not None:
                    stats["_merged"] = stats.get("_merged", 0) + len(run) - 1   # make_list 已按单行各记 1 条，合并后扣掉
                kill.update(run[1:])
        if not kill:
            return ents
        return [e for k, e in enumerate(ents) if k not in kill]
    return merge_grid_lists(ents)


def auto_group(kids, ctx=None, stats=None):
    """视觉上在一起的兄弟层自动收进 Box 组（输出仍是同层兄弟，只多一层 Box；层级语义留给模型复核改名）：
      A 底板吸收：小底板（Image，面积 ≤ 画布 15%）把压在它上面的零散层（文字/角标/图标/内层容器，向内 ≥70%）收成一组。
        加成格 = 槽底图 + 图标字 + 角标（角标底板先吸它的 "3"，再一起被槽底图吸收）；卡片 = 卡底图 + 内容；气泡 = 气泡底 + 两行字。
      B 整并：只有一个孩子且尺寸贴合的 Box 壳 → 用孩子替换；全是同规格底板小组的「散装托盘」Box（组 11 = 两格并排）拆开、孩子提级。
      C 合并：同层两 Box 相交 ≥ 较小者 60% → 并成一个 Box（标题+分割线与格子区本就是一块）；
        剩余散层按「行带相邻」（上下间隙 ≤12 且左右间隙 ≤12）聚成一行 Box（底栏文字+取消/确认）。
    """
    if not C.AUTO_GROUP or len(kids) < 2:
        return kids
    ents = [{"n": k, "r": _rect(k, ctx), "kind": None} for k in kids]
    used = set((k.get("props") or {}).get("name") for k in kids)
    glog = stats.setdefault("groups", []) if stats is not None else None
    def log(s):
        if glog is not None:
            glog.append(s)

    ents = _ag_surface_absorb(ents, used, log)
    ents = _ag_collapse(ents, ctx, used)
    ents = _ag_dissolve(ents, ctx, used, log)
    ents = _ag_collapse(ents, ctx, used)
    ents = _ag_merge_grid_lists(ents, stats, log)
    ents = _ag_merge_overlap(ents, used, log)
    ents = _ag_band_leaves(ents, used, log)
    ents = _ag_collapse(ents, ctx, used)
    return [e["n"] for e in tidy(ents)]




def tidy(ents):
    """同层自动小组按阅读顺序（先行后列）排一下，.lh 的 children 顺序更像人写的。
    与别的兄弟有交叠的小组（悬浮气泡盖住格子）算 overlay：不参与排序、保持原有相对顺序垫到最后（仍在最上层）。
    互不相交的小组调换顺序不影响渲染。"""
    n = len(ents)
    auto = [i for i, e in enumerate(ents) if id(e["n"]) in C.AUTO_NODE_IDS]
    # overlay = 压在别的兄弟之上的自动小组（如提示气泡盖住格子）：保持相对顺序垫到最后；被盖的格子照常参与排序
    overlay = [i for i in auto if any(j < i and _rinter(ents[i]["r"], ents[j]["r"]) > 0.5 for j in range(n))]
    mov = [i for i in auto if i not in overlay]
    if len(mov) + len(overlay) < 2:
        return ents
    slots = sorted(mov + overlay)
    q = C.GEOM["layout"]["tidy_row_quantum"]
    new = sorted((ents[i] for i in mov), key=lambda e: (round(e["r"][1] / q), e["r"][0])) + [ents[i] for i in sorted(overlay)]
    out = list(ents)
    for pos, e in zip(slots, new):
        out[pos] = e
    return out


def _merge_spec_variants(tpl_children, other_cells, stats=None, label=""):
    """网格单元格状态合并（v1.7.0）：单个格子模板要合并设计稿多个格子的状态特性——
    同槽位同类的变体（不同皮肤/不同文本）不重复加节点、记进 decisions；没有同槽位的独有元素（如已镶嵌格的角标/图标组合）
    并进模板 children 末尾（绘制在上层）。返回 (extra_children, notes)。"""
    entries = [{"node": c, "kind": _spec_kind(c), "rect": _srect(c)} for c in tpl_children]
    extras, notes, seen_extra = [], [], set()

    def same_dup(c):
        k, r = _spec_kind(c), _srect(c)
        key = (k, _spec_des(c), round(r[0]), round(r[1]), round(r[2] - r[0]), round(r[3] - r[1]))
        if key in seen_extra:
            return True
        for e in entries:
            if e["kind"] != k or not _isame_slot(e["rect"], r):
                continue
            if _spec_des(e["node"]) == _spec_des(c):
                return True
        return False

    for kids in other_cells:
        for c in kids or []:
            k, r = _spec_kind(c), _srect(c)
            hit = None
            if k == "text":
                for e in entries:
                    if e["kind"] == "text" and _isame_slot(e["rect"], r) and \
                            (e["node"].get("props") or {}).get("text", "") == (c.get("props") or {}).get("text", ""):
                        hit = e
                        break
            if hit is not None:
                continue                       # 同槽位同文本：数据变体，忽略
            if k == "text":
                p1, p2 = entries, c.get("props") or {}
                cm = C.GEOM["compat"]
                for e in entries:
                    q = e["node"].get("props") or {}
                    if e["kind"] == "text" and _isame_slot(e["rect"], r) and \
                            abs(num(q.get("fontSize", 0) or 0) - num(p2.get("fontSize", 0) or 0)) <= cm["text_size_tol"] and \
                            str(q.get("color") or "").lower() == str(p2.get("color") or "").lower():
                        hit = e
                        break
            elif k == "image":
                for e in entries:
                    if e["kind"] != "image" or not _isame_slot(e["rect"], r):
                        continue
                    er = e["rect"]
                    w1, h1, w2, h2 = er[2] - er[0], er[3] - er[1], r[2] - r[0], r[3] - r[1]
                    if str((e["node"].get("props") or {}).get("skin") or "") == str((c.get("props") or {}).get("skin") or ""):
                        hit = e
                        break
                    cm = C.GEOM["compat"]
                    if abs(w1 - w2) <= max(cm["image_min_tol"], cm["image_frac"] * max(w1, w2)) and \
                            abs(h1 - h2) <= max(cm["image_min_tol"], cm["image_frac"] * max(h1, h2)):
                        hit = e
                        break
            elif k == "container":
                for e in entries:
                    if e["kind"] == "container" and _isame_slot(e["rect"], r) and \
                            _vbase((e["node"].get("props") or {}).get("name", "")) == _vbase((c.get("props") or {}).get("name", "")):
                        hit = e
                        break
            if hit is not None:
                d1, d2 = _spec_des(hit["node"]), _spec_des(c)
                if d2 and d2 != d1:
                    notes.append("%s 变体[%s→%s]" % (_vbase((hit["node"].get("props") or {}).get("name", "")) or hit["kind"], d1, d2))
                continue
            if same_dup(c):
                continue
            nc = copy.deepcopy(c)
            extras.append(nc)
            entries.append({"node": nc, "kind": k, "rect": r})
            er = _srect(nc)
            seen_extra.add((k, _spec_des(nc), round(er[0]), round(er[1]), round(er[2] - er[0]), round(er[3] - er[1])))
    return extras, notes


def _pg_cxy(r):
    return ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)

def _pg_collect(children):
    gr = C.GEOM["grid"]
    used = set((c.get("props") or {}).get("name") for c in children if isinstance(c, dict))
    box_bases = set(norm_base(((c.get("props") or {}).get("name")) or "") for c in children
                    if isinstance(c, dict) and c.get("type") == "Box" and (c.get("children") or []))
    cells, wrappers = [], set()
    for n in children:
        if not isinstance(n, dict) or n.get("type") != "Box" or not (n.get("children") or []):
            continue
        r = _srect(n)
        w, h = r[2] - r[0], r[3] - r[1]
        if w < gr["min_cell"] or h < gr["min_cell"]:
            continue
        ch = n.get("children") or []
        inner = None
        if gr["wrap_children_min"] <= len(ch) <= gr["wrap_children_max"]:
            for c in ch:
                if not isinstance(c, dict) or c.get("type") != "Box" or not (c.get("children") or []):
                    continue
                cr = _srect(c)
                cw, chh = cr[2] - cr[0], cr[3] - cr[1]
                # 只拆「高亮框/光效外壳包着另一张同名族卡片」：内层 Box 的归一名必须也是同层某个 Box 的名字族
                # （否则卡片自身「底图 + 内容 Box」也会被误拆成内容 Box）
                if norm_base(((c.get("props") or {}).get("name")) or "") not in box_bases:
                    continue
                et = gr["wrap_edge_tol"]
                if cw * chh >= gr["wrap_inner_area_frac"] * w * h and cr[0] >= -et and cr[1] >= -et and cr[2] <= w + et and cr[3] <= h + et:
                    inner = (c, (r[0] + cr[0], r[1] + cr[1], r[0] + cr[2], r[1] + cr[3]))
                    break
        if inner is not None:
            cells.append({"n": inner[0], "r": inner[1], "wrap": n})
            wrappers.add(id(n))
        else:
            cells.append({"n": n, "r": r, "wrap": None})
    if len(cells) < gr["min_cells"]:
        return None
    return (cells, wrappers, used)

def _pg_fam(cells):
    gr = C.GEOM["grid"]
    wmed = sorted(c["r"][2] - c["r"][0] for c in cells)[len(cells) // 2]
    hmed = sorted(c["r"][3] - c["r"][1] for c in cells)[len(cells) // 2]
    fam = [c for c in cells
           if abs((c["r"][2] - c["r"][0]) - wmed) <= max(gr["family_tol_px"], gr["family_tol_frac"] * wmed)
           and abs((c["r"][3] - c["r"][1]) - hmed) <= max(gr["family_tol_px"], gr["family_tol_frac"] * hmed)]
    if len(fam) < gr["min_cells"]:
        return None
    mw = sorted(c["r"][2] - c["r"][0] for c in fam)[len(fam) // 2]
    mh = sorted(c["r"][3] - c["r"][1] for c in fam)[len(fam) // 2]
    return (fam, mw, mh)

def _pg_rows_runs(fam, mh):
    gr = C.GEOM["grid"]
    tol_y = max(gr["row_tol_px"], gr["row_tol_frac"] * mh)
    rows = []
    for c in sorted(fam, key=lambda c: _pg_cxy(c["r"])[1]):
        cy = _pg_cxy(c["r"])[1]
        if rows and abs(cy - rows[-1]["cy"]) <= tol_y:
            rows[-1]["cells"].append(c)
        else:
            rows.append({"cy": cy, "cells": [c]})
    runs = []
    for ri, row in enumerate(rows):
        cs = sorted(row["cells"], key=lambda c: _pg_cxy(c["r"])[0])
        if len(cs) < 2:
            continue
        seg = [cs[0], cs[1]]
        for c in cs[2:]:
            p0 = _pg_cxy(seg[-1]["r"])[0] - _pg_cxy(seg[-2]["r"])[0]
            p1 = _pg_cxy(c["r"])[0] - _pg_cxy(seg[-1]["r"])[0]
            if abs(p1 - p0) <= max(gr["pitch_tol_px"], gr["pitch_tol_frac"] * max(p0, p1)):
                seg.append(c)
            else:
                runs.append((ri, seg))
                seg = [seg[-1], c]
        runs.append((ri, seg))
    return (rows, runs)

def _pg_cands(rows, runs, children, wrappers, mh):
    gr = C.GEOM["grid"]
    cands = []
    for ri, seg in runs:
        k = len(seg)
        xs = [_pg_cxy(c["r"])[0] for c in seg]
        pitchX = (xs[-1] - xs[0]) / float(k - 1)
        tol_x = max(gr["col_tol_px"], gr["col_tol_frac"] * pitchX)

        def compat(rj):
            ocs = sorted(rows[rj]["cells"], key=lambda c: _pg_cxy(c["r"])[0])
            if len(ocs) != k:
                return None
            ox = [_pg_cxy(c["r"])[0] for c in ocs]
            if any(abs(ox[i] - xs[i]) > tol_x for i in range(k)):
                return None
            return ocs

        above, last_cy, gap0 = [], rows[ri]["cy"], None
        for rj in range(ri - 1, -1, -1):
            ocs = compat(rj)
            if ocs is None:
                break
            gap = last_cy - rows[rj]["cy"]
            if gap < mh * gr["row_gap_min_frac"] or (gap0 is not None and abs(gap - gap0) > max(gr["row_gap_tol_px"], gr["row_gap_tol_frac"] * gap0)):
                break
            above.append((rj, ocs))
            last_cy, gap0 = rows[rj]["cy"], gap
        below, last_cy, gap0 = [], rows[ri]["cy"], None
        for rj in range(ri + 1, len(rows)):
            ocs = compat(rj)
            if ocs is None:
                break
            gap = rows[rj]["cy"] - last_cy
            if gap < mh * gr["row_gap_min_frac"] or (gap0 is not None and abs(gap - gap0) > max(gr["row_gap_tol_px"], gr["row_gap_tol_frac"] * gap0)):
                break
            below.append((rj, ocs))
            last_cy, gap0 = rows[rj]["cy"], gap
        grid = list(reversed(above)) + [(ri, seg)] + below
        if len(grid) == 1 and k < gr["min_cells"]:
            continue
        cys = [rows[rj]["cy"] for rj, _ in grid]
        if len(cys) >= 3:
            ds = [cys[i + 1] - cys[i] for i in range(len(cys) - 1)]
            if max(ds) - min(ds) > max(gr["row_pitch_tol_px"], gr["row_pitch_tol_frac"] * max(ds)):
                continue
        cells_g = [c for _, sg in grid for c in sg]
        grect = (min(c["r"][0] for c in cells_g), min(c["r"][1] for c in cells_g),
                 max(c["r"][2] for c in cells_g), max(c["r"][3] for c in cells_g))
        ga = max(1.0, _rarea(grect))
        mids = set(id(c["n"]) for c in cells_g)
        # 高亮框/光效外壳（wrap）不是叠加层：它是 item 的「选中」状态特性，之后并进 item 模板（v1.6.12）
        overlays, bad = [], False
        for n in children:
            if id(n) in mids or id(n) in wrappers:
                continue
            inter = _rinter(grect, _srect(n))
            if inter <= gr["overlay_skip_px"]:
                continue
            if inter > gr["overlay_max_frac"] * ga:
                bad = True
                break
            overlays.append(n)
        if bad:
            continue
        cands.append({"grid": grid, "cells": cells_g, "grect": grect, "overlays": overlays,
                      "pitchX": pitchX, "k": k})
    return cands

def _pg_halo(cells_g):
    # v1.6.12：选中态高亮框/光效外壳（wrap）→ 并进 item 模板（相对格子左上平移，叠在内容之上；运行时按选中态显隐）
    halo, seen_halo = [], set()
    for cc in cells_g:
        wr = cc["wrap"]
        if wr is None:
            continue
        wl = _srect(wr)
        dxh, dyh = wl[0] - cc["r"][0], wl[1] - cc["r"][1]
        for hc in wr.get("children") or []:
            if hc is cc["n"]:
                continue
            nh = _shift_spec(hc, dxh, dyh)
            hr = _srect(nh)
            hk = (str((nh.get("props") or {}).get("skin") or (nh.get("props") or {}).get("name")),
                  round(hr[0]), round(hr[1]))
            if hk in seen_halo:
                continue
            seen_halo.add(hk)
            halo.append(nh)
    return halo

def _pg_emit(cd, cur, used, used_ids, mw, mh, stats):
    grid, cells_g, k = cd["grid"], cd["cells"], cd["k"]
    if any(id(c["n"]) in used_ids for c in cells_g):
        return cur
    used_ids.update(id(c["n"]) for c in cells_g)
    grect = cd["grect"]
    ox, oy = grect[0], grect[1]
    ttol = C.GEOM["grid"]["template_size_tol"]
    tps = [c for c in cells_g if abs((c["r"][2] - c["r"][0]) - mw) <= ttol and abs((c["r"][3] - c["r"][1]) - mh) <= ttol]
    tp = (tps or cells_g)[0]
    tpl_children = [copy.deepcopy(c) for c in tp["n"].get("children") or []]
    others = [[copy.deepcopy(c) for c in (cc["n"].get("children") or [])] for cc in cells_g if cc is not tp]
    nrows = len(grid)
    label = "r%dx%d" % (k, nrows)
    extras, notes = _merge_spec_variants(tpl_children, others, stats, label)
    halo = _pg_halo(cells_g)
    tpl_children = tpl_children + extras + halo
    _gnames = stats.setdefault("_grid_names", set()) if stats is not None else set()
    nm = dedup(used | _gnames, "gridList")
    used.add(nm)
    _gnames.add(nm)
    cys2 = []
    for rj, sg in grid:
        cs = sorted(_pg_cxy(c["r"])[1] for c in sg)
        cys2.append(cs[len(cs) // 2])
    pitchY = (cys2[-1] - cys2[0]) / float(nrows - 1) if nrows > 1 else float(mh)
    pitchX = cd["pitchX"]
    sx, sy = pitchX - mw, pitchY - mh
    W, totalH = pitchX * (k - 1) + mw, pitchY * (nrows - 1) + mh
    item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                     "width": num(mw), "height": num(mh)}, "children": tpl_children}
    lst = {"type": "List", "props": {"name": nm, "x": num(ox), "y": num(oy),
                                     "width": num(W), "height": num(totalH),
                                     "repeatX": k, "repeatY": nrows, "spaceX": num(sx), "spaceY": num(sy),
                                     "scrollType": 2, "_comp": C.ITEM_LIST_COMP}, "children": [item]}
    # 成员格 + 其外层高亮框包装整块删掉（内容都已进 item 模板）；其余浮动叠加层（提示气泡等）挪到 List 之后
    mem_ids = set(id(c["n"]) for c in cells_g) | set(id(c["wrap"]) for c in cells_g if c["wrap"] is not None)
    ov_ids = set(id(o) for o in cd["overlays"])
    ov_nodes = [ch for ch in cur if id(ch) in ov_ids]
    out, placed = [], False
    for ch in cur:
        if id(ch) in mem_ids:
            if not placed:
                out.append(lst)
                out.extend(ov_nodes)
                placed = True
            continue
        if id(ch) in ov_ids:
            continue
        out.append(ch)
    if not placed:
        out.extend([lst] + ov_nodes)
    cur = out
    if stats is not None:
        stats["lists"].append("%s %s r%dx%d %dx%d%s%s" % (
            nm, "tile", k, nrows, num(W), num(totalH),
            ("（叠加层保留: " + "、".join(str((o.get("props") or {}).get("name")) for o in cd["overlays"]) + "）")
            if cd["overlays"] else "",
            ("（选中态高亮框并入 item: " + "、".join(str((x.get("props") or {}).get("name")) for x in halo) + "）")
            if halo else ""))
        stats.setdefault("list_notes", []).append("%s %s 网格合并 %d 个格子的状态特性：并入 %d 个独有元素（%s）%s%s" % (
            nm, label, len(cells_g), len(extras) + len(halo),
            "、".join(str((x.get("props") or {}).get("name")) for x in (extras + halo)),
            "；选中态高亮框并进模板（随 item 状态显隐，不压在 List 上）" if halo else "",
            ("；同槽位变体 " + "，".join(dict.fromkeys(notes))[:160]) if notes else ""))
    return cur


def promote_grids(children, stats=None):
    """规格层网格 → gridList（v1.7.0）：同层 ≥3 个「尺寸相近的 Box 格子/卡片」排成规则网格
    （行内等距、列对齐、行距一致；单行 ≥3 列，多行每行等列）→ 提升为一个 gridList（repeatX=列数 repeatY=行数），
    模板取中位尺寸里最靠左上的一格，并合并其余格子的状态特性（_merge_spec_variants）。
    高亮框/光效包壳（v1.6.12）：Box（2~3 孩子、含 1 个 ≥50% 面积的同族子 Box）→ 子 Box 当格子，
    外壳整块移除，边框/光效子节点平移并进模板最上层（item 选中态特性，不作 List 叠加层）；
    压在网格上的浮动提示（气泡等，与网格区交集 ≤30%）保留为上层兄弟并记 decisions，>30% 压住就不算网格。"""
    if not children or len(children) < C.GEOM["grid"]["min_cells"]:
        return children
    cxy = _pg_cxy
    got = _pg_collect(children)
    if got is None:
        return children
    cells, wrappers, used = got
    got = _pg_fam(cells)
    if got is None:
        return children
    fam, mw, mh = got
    rows, runs = _pg_rows_runs(fam, mh)
    cands = _pg_cands(rows, runs, children, wrappers, mh)
    if not cands:
        return children
    cands.sort(key=lambda c: -_rarea(c["grect"]) * len(c["cells"]))
    cur, used_ids = list(children), set()
    for cd in cands:
        cur = _pg_emit(cd, cur, used, used_ids, mw, mh, stats)
    return cur



