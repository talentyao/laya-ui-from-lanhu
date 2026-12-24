# -*- coding: utf-8 -*-
"""List 区域识别与行内变体合并（纯结构分析，不构造节点）。"""
import hashlib
import io
import json
import os
import re
import shutil
from collections import defaultdict

import ts_config as C
from ts_geom import (extent, _rarea, _rinter, _ibox, _isame_slot, _vkind, _vbase,
                     _compat)
from ts_names import clean_name, norm_base, num


def find_groups(nodes):
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children")]
    by = defaultdict(list)
    for c in conts:
        by[norm_base(c.get("name", ""))].append(c)
    groups = []
    lc = C.GEOM["lists"]
    for base, mem in by.items():
        if len(mem) < 2:
            continue
        cnts = sorted(len(m.get("children", [])) for m in mem)
        med = cnts[len(cnts) // 2]
        tol = max(lc["group_child_tol_px"], int(med * lc["group_child_tol_frac"]))
        if any(abs(len(m.get("children", [])) - med) > tol for m in mem):
            continue
        # 同组容器必须同尺寸（宽高各自在容差内）：同名归并会把「组 11」这种整块灰槽(233x103)和
        # 单个加成格「组 288」(104x107) 算成一组，不卡尺寸会生成错位的 gridList 并把灰槽吞掉
        ews = sorted(extent(m)[2] - extent(m)[0] for m in mem)
        ehs = sorted(extent(m)[3] - extent(m)[1] for m in mem)
        mw, mh = ews[len(ews) // 2], ehs[len(ehs) // 2]
        if any(abs((extent(m)[2] - extent(m)[0]) - mw) > max(lc["group_size_tol_px"], lc["group_size_tol_frac"] * mw) or
               abs((extent(m)[3] - extent(m)[1]) - mh) > max(lc["group_size_tol_px"], lc["group_size_tol_frac"] * mh) for m in mem):
            continue
        ms = sorted(mem, key=lambda n: (n.get("y", 0), n.get("x", 0)))
        rows = []
        for m in ms:
            cy = extent(m)[1]
            if rows and abs(cy - rows[-1]["y"]) <= lc["group_row_tol"]:
                rows[-1]["items"].append(m)
            else:
                rows.append({"y": cy, "items": [m]})
        for r in rows:
            r["items"].sort(key=lambda n: extent(n)[0])
        cols = max(len(r["items"]) for r in rows)
        if cols <= 1:
            minxs = [extent(r["items"][0])[0] for r in rows]
            if max(minxs) - min(minxs) > lc["group_col_align_tol"]:
                continue
            hs = [extent(r["items"][0])[3] - extent(r["items"][0])[1] for r in rows]
            if max(hs) - min(hs) > max(lc["group_height_tol_px"], lc["group_height_tol_frac"] * sorted(hs)[len(hs) // 2]):
                continue
            if len(rows) >= 2:
                ys = [extent(r["items"][0])[1] for r in rows]
                diffs = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
                if len(diffs) >= 2:
                    m = sum(diffs) / len(diffs)
                    if any(abs(d - m) > max(lc["group_pitch_tol_px"], m * lc["group_pitch_tol_frac"]) for d in diffs):
                        continue
        else:
            if len(set(len(r["items"]) for r in rows)) != 1:
                continue
            bad = False
            for r in rows:
                xs = [extent(m)[0] for m in r["items"]]
                if len(xs) >= 2:
                    diffs = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
                    avg = sum(diffs) / len(diffs)
                    if max(diffs) - min(diffs) > max(lc["group_pitch_tol_px"], avg * lc["group_pitch_tol_frac"]):
                        bad = True
                        break
            if bad:
                continue
        groups.append({"base": base, "rows": rows, "members": mem, "done": False})
    return groups


class Ctx:
    def __init__(self, atlas, grid_db, bg_rules, use_grid=True, project=None, search=None, copy_found=False, found_dir=None):
        self.atlas = atlas
        self.grid_db = grid_db
        self.bg_rules = bg_rules
        self.use_grid = use_grid
        self.project = project
        self.search = search
        self.copy_found = copy_found
        self.found_dir = found_dir or C.ASSET_RULES["default_found_dir"]
        self._pf_uuid = {}
        self._pf_def = {}
        self.preview_path = None
        self._preview = None
        self.facts = None          # project_facts.load()：工程真实用法统计（脚本/prefab/红点皮肤）
        self.reddot_names = set()  # 模型通过 --reddot 指定要挂 Reddot.ts 的按钮（层名或切图基名）
        self.siblings = []         # 当前兄弟 raw 节点（供 Button 吸收同区域的文本层）
        self.absorbed = set()      # 已被 Button 吸收的 raw 文本节点 id
        self.origin = (0, 0)       # 当前画板在拼接 preview.png 中的偏移 (left, top)
        self.board = (C.CANVAS_W, C.CANVAS_H)   # 当前画板尺寸（preview 裁切兜底时限制在画板矩形内）
        self.cover_missing = False # --cover-missing：缺失位图从 preview.png 裁出当视觉占位

    def preview(self):
        """设计稿整板预览图（用于判断双态按钮当前是选中/未选中态）。"""
        if self._preview is None:
            self._preview = False
            if self.preview_path:
                try:
                    from PIL import Image
                    self._preview = Image.open(self.preview_path).convert("RGB")
                except Exception:
                    self._preview = False
        return self._preview or None

    def prefab_uuid(self, rel):
        """工程 prefab（.lh）的 uuid，从 <assets>/<rel>.meta 读；不存在返回 None。"""
        if not rel or not self.project:
            return None
        if rel not in self._pf_uuid:
            p = os.path.join(self.project, "assets", rel.replace("/", os.sep) + ".meta")
            try:
                self._pf_uuid[rel] = json.load(open(p, encoding="utf-8")).get("uuid")
            except Exception:
                self._pf_uuid[rel] = None
        return self._pf_uuid[rel]

    def prefab_def(self, rel):
        """读工程 prefab(.lh)，返回 {root, nodes:[{id,name,type,...,x,y,w,h,cx,cy,text,label,skin}], by_name}；读不到返回 None。"""
        if rel in self._pf_def:
            return self._pf_def[rel]
        pd = None
        try:
            path = os.path.join(self.project, "assets", rel.replace("/", os.sep))
            with open(path, encoding="utf-8") as f:
                root = json.load(f)
            nodes, by_name = [], {}

            def walk(n, ox, oy, depth):
                if depth > C.GEOM["lists"]["prefab_max_depth"]:
                    return
                x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
                w, h = n.get("width", 0) or 0, n.get("height", 0) or 0
                ax, ay = n.get("anchorX", 0) or 0, n.get("anchorY", 0) or 0
                lx, ly = ox + x - w * ax, oy + y - h * ay
                it = {"id": n.get("_$id"), "name": n.get("name"), "type": n.get("_$type"),
                      "text": n.get("text"), "label": n.get("label"), "skin": n.get("skin"),
                      "x": lx, "y": ly, "w": w, "h": h, "cx": lx + w / 2.0, "cy": ly + h / 2.0,
                      "raw": n}
                nodes.append(it)
                if n.get("name") and n.get("name") not in by_name:
                    by_name[n.get("name")] = it
                for c in n.get("_$child") or []:
                    if c.get("_$override"):
                        continue
                    walk(c, lx, ly, depth + 1)

            for c in root.get("_$child") or []:
                walk(c, 0, 0, 0)
            pd = {"root": root, "nodes": nodes, "by_name": by_name}
        except Exception:
            pd = None
        self._pf_def[rel] = pd
        return pd

    def resolve_overrides(self, rel, raw_list):
        """把规则/自动填充里按子节点名写的 overrides 解析成 .lh 的 {"_$override": <id>, ...props} 列表。"""
        if not raw_list:
            return []
        pd = self.prefab_def(rel)
        if not pd:
            return []
        merged, order = {}, []
        for ov in raw_list:
            tgt = ov.get("target")
            node = pd["by_name"].get(tgt)
            if not node or not node.get("id"):
                continue
            oid = node["id"]
            if oid not in merged:
                merged[oid] = {"_$override": oid}
                order.append(oid)
            for k, v in ov.items():
                if k != "target":
                    merged[oid][k] = v
        return [merged[i] for i in order]

    def import_found(self, src):
        """把素材目录里找到的图拷到 <project>/assets/<found_dir>/，返回相对 assets 的 skin 路径。"""
        if not self.project:
            return None
        d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep))
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, os.path.basename(src))
        try:
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                shutil.copy2(src, dst)
        except Exception:
            return None
        return self.found_dir.rstrip("/") + "/" + os.path.basename(src)

    def clean_cover_dir(self):
        """不带 --cover-missing 重跑时，清掉上次 --cover-missing 留下的 preview 裁切占位图
        （assets/<found_dir>/_pv/_pv_*.png 及其 .meta），避免占位图残留进工程 atlas。返回删掉的 png 数。"""
        if not self.project:
            return 0
        pv_dir, pv_pre = C.ASSET_RULES["cover_pv_dir"], C.ASSET_RULES["cover_pv_prefix"]
        d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep), pv_dir)
        if not os.path.isdir(d):
            return 0
        n = 0
        try:
            names = os.listdir(d)
        except Exception:
            return 0
        for fn in names:
            if not fn.startswith(pv_pre):
                continue
            if fn.endswith(".png"):
                n += 1
            if fn.endswith((".png", ".png.meta")):
                try:
                    os.remove(os.path.join(d, fn))
                except Exception:
                    pass
        try:
            if not os.listdir(d):
                os.rmdir(d)
        except Exception:
            pass
        return n

    def cover_crop(self, n, w, h):
        """--cover-missing：缺失位图从整板 preview.png 裁出当占位图（存 assets/<found_dir>/_pv/）。
        只用于视觉对照/占位：裁出来的是设计稿最终画面，字/头像/按钮都已烤进图里，不可直接上线。
        按画板矩形裁剪（超出画板的部分不裁，避免裁到相邻画板）。
        返回 (相对 assets 的 skin, x, y, w, h) 或 None。"""
        if not (self.cover_missing and self.project):
            return None
        prev = self.preview()
        if prev is None:
            return None
        ox, oy = self.origin
        aw, ah = self.board
        x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(aw, x + w), min(ah, y + h)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return None
        px0, py0, px1, py1 = int(round(ox + x0)), int(round(oy + y0)), int(round(ox + x1)), int(round(oy + y1))
        if px1 > prev.width or py1 > prev.height or px0 < 0 or py0 < 0:
            return None
        im = prev.crop((px0, py0, px1, py1))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        data = buf.getvalue()
        tag = hashlib.md5(data).hexdigest()[:8]
        slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", str(n.get("name") or "")) or "layer"
        ar = C.ASSET_RULES
        fn = "%s%s_%dx%d_%s.png" % (ar["cover_pv_prefix"], slug[:C.GEOM["lists"]["pv_slug_max"]], im.width, im.height, tag)
        try:
            d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep), ar["cover_pv_dir"])
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, fn)
            if not os.path.exists(dst):
                with open(dst, "wb") as f:
                    f.write(data)
        except Exception:
            return None
        return self.found_dir.rstrip("/") + "/" + ar["cover_pv_dir"] + "/" + fn, x0, y0, im.width, im.height


def _parent_info(parent):
    if not parent:
        return {}
    d = {"parent": parent.get("name"), "parent_w": parent.get("w"), "parent_h": parent.get("h")}
    if parent.get("anc"):
        d["anc"] = parent["anc"]
    return d


def _main_image(n):
    """容器的「主图」：子层里宽度 ≥ 容器宽 90% 的图像层中面积最大的那张；返回 (规整基名, 宽) 或 None。"""
    ex = extent(n)
    cw = ex[2] - ex[0]
    best = None
    for c in n.get("children") or []:
        if c.get("type") not in ("unknown", "image"):
            continue
        ce = extent(c)
        w, h = ce[2] - ce[0], ce[3] - ce[1]
        if cw <= 0 or w < C.GEOM["lists"]["main_image_min_width_frac"] * cw:
            continue
        if best is None or w * h > best[0]:
            best = (w * h, norm_base(str(c.get("name") or "")), w)
    return (best[1], best[2]) if best else None


def find_vstack_groups(nodes, exclude_ids=None):
    """变高纵向 List：item 高度不必完全相同——判据按主人定的「item 主图是不是同一张 + 连续排布」：
    同宽、同左、上下不重叠、相邻间隔一致（0..24px）、主图（整宽底图）规整名相同的多个 container → 一个垂直 List。"""
    exclude_ids = exclude_ids or set()
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children") and id(n) not in exclude_ids]
    buckets = defaultdict(list)
    for n in conts:
        mi = _main_image(n)
        if not mi:
            continue
        ex = extent(n)
        w = ex[2] - ex[0]
        buckets[(mi[0], int(round(w)), int(round(ex[0])))].append(n)
    out = []
    for (mk, w, x), mem in buckets.items():
        if len(mem) < 2:
            continue
        lc = C.GEOM["lists"]
        mem.sort(key=lambda n: extent(n)[1])
        runs, cur, gaps = [], [mem[0]], []
        for n in mem[1:]:
            pb = extent(cur[-1])[3]
            y = extent(n)[1]
            gap = y - pb
            ok = lc["vstack_gap_min"] <= gap <= lc["vstack_gap_max"] and (not gaps or abs(gap - gaps[0]) <= lc["vstack_gap_tol"])
            if ok:
                gaps.append(gap)
                cur.append(n)
            else:
                runs.append(cur)
                cur, gaps = [n], []
        runs.append(cur)
        for run in runs:
            if len(run) >= 2:
                out.append({"members": run, "base": mk, "gap": gaps[0] if gaps else 0})
    return out


def merge_contained_stacks(nodes):
    """两组纵向等距叠套的 container（同一行：内层整个落在该行外层 bbox 里，行数相同、行距/间隔一致）
    → 合并为一行一个 container（raw 上层在前：内层 children 放前面 + 外层 children），外层原位置替换。
    典型：排行榜行 = 行底「组 253」+ 玩家信息「组 284」（View01）。"""
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children")]
    if len(conts) < 2:
        return nodes, set()
    buckets = defaultdict(list)
    for n in conts:
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if w <= 0 or h <= 0:
            continue
        buckets[(int(round(w)), int(round(h)), int(round(ex[0])))].append(n)
    stacks = []
    lc = C.GEOM["lists"]
    for k, mem in buckets.items():
        if len(mem) < 2:
            continue
        mem = sorted(mem, key=lambda n: extent(n)[1])
        ys = [extent(m)[1] for m in mem]
        pitch = ys[1] - ys[0]
        h = k[1]
        if pitch <= h - lc["stack_min_pitch_gap"] or pitch - h > max(lc["stack_max_gap_px"], lc["stack_max_gap_frac"] * h):
            continue
        if any(abs((ys[i + 1] - ys[i]) - pitch) > lc["stack_pitch_tol"] for i in range(len(ys) - 1)):
            continue
        stacks.append({"mem": mem, "gap": pitch - h, "pitch": pitch, "area": k[0] * k[1],
                       "ys": [e for e in ys]})
    if len(stacks) < 2:
        return nodes, set()
    merged_of = {}     # id(outer) -> merged node
    removed = set()    # id(inner)
    alive = list(stacks)
    changed = True
    while changed:
        changed = False
        alive = [st for st in alive if any(id(m) not in removed for m in st["mem"])]
        for i in range(len(alive)):
            for j in range(len(alive)):
                if i == j:
                    continue
                A, B = alive[i], alive[j]
                if A["area"] <= B["area"] or len(A["mem"]) != len(B["mem"]):
                    continue
                # 行高可不同（外层 116 / 内层 94），叠套判据看行距一致 + 每行内层落在该行外层里
                if abs(A.get("pitch", 0) - B.get("pitch", 0)) > lc["stack_pitch_match_tol"]:
                    continue
                if any(id(m) in removed for m in A["mem"]) or any(id(m) in removed for m in B["mem"]):
                    continue
                ok = True
                pad = lc["stack_contain_pad"]
                for a, b in zip(A["mem"], B["mem"]):
                    ea, eb = extent(a), extent(b)
                    if not (eb[0] >= ea[0] - pad and eb[1] >= ea[1] - pad and eb[2] <= ea[2] + pad and eb[3] <= ea[3] + pad):
                        ok = False
                        break
                    # 纵向叠套行（不是并排两格）：内层在外层的横向中部/内部且没盖满整行高也算，但必须纵向重叠大
                    if _rinter(ea, eb) < lc["stack_min_inter_frac"] * _rarea(eb):
                        ok = False
                        break
                if not ok:
                    continue
                for a, b in zip(A["mem"], B["mem"]):
                    mn = dict(a)
                    mn["_merge_key"] = id(a)
                    mn["children"] = list(b.get("children") or []) + list(a.get("children") or [])
                    merged_of[id(a)] = mn
                    removed.add(id(b))
                # A 变成新栈（merged nodes 替换）；B 已消耗
                A["mem"] = [merged_of.get(id(m), m) for m in A["mem"]]
                for m in A["mem"]:
                    pass
                changed = True
                break
            if changed:
                break
    if not merged_of:
        return nodes, set()
    out = []
    for n in nodes:
        if id(n) in removed:
            continue
        out.append(merged_of.get(id(n), n))
        # 被替换的栈成员 id 已失效：merged_of 以原 id 为键，需同 id 映射
    return out, removed


def absorb_inside_rows(nodes):
    """合并行（带 _merge_key 的 container）之外、整层落在某行 bbox 内的根层小层（名次徽章/数字/角标）
    → 吸进该行 children 最前（raw 上层在前），成为 item 的一部分（运行时按该行数据换图/文字）。"""
    rows = [n for n in nodes if n.get("_merge_key") is not None and n.get("type") == "container"]
    if not rows:
        return nodes, set()
    removed = set()
    lc = C.GEOM["lists"]
    pad = lc["rows_inside_pad"]
    max_area = lc["rows_inside_max_area_frac"] * C.CANVAS_W * C.CANVAS_H
    for n in nodes:
        if n.get("_merge_key") is not None or n.get("type") == "container":
            continue
        en = extent(n)
        if en[2] - en[0] <= 0 or en[3] - en[1] <= 0 or (en[2] - en[0]) * (en[3] - en[1]) > max_area:
            continue                                     # 整屏底图/大浮层不吸
        for r in rows:
            er = extent(r)
            if en[0] >= er[0] - pad and en[1] >= er[1] - pad and en[2] <= er[2] + pad and en[3] <= er[3] + pad:
                r["children"] = [n] + list(r.get("children") or [])
                r.setdefault("_absorbed", []).append(str(n.get("name")))   # 记账：行内动态层（模板只留首行那份，其余行是同槽位变体）
                removed.add(id(n))
                break
    if not removed:
        return nodes, set()
    return [n for n in nodes if id(n) not in removed], removed


def find_flat_rows(nodes, exclude_ids=None):
    """识别「平铺散层」构成的等距列表：设计稿常把每行压成一张 550x153 位图（组 1 拷贝 9~12），
    而按钮/次数/价格等是同层散落的小图层，没有包在每行 container 里。find_groups 只认 container，
    这里按「同基名 + 同尺寸 + 同 x + 等距 y」找行锚点，再把每行覆盖范围内的散层收进该行。
    伴生层必须整个落在行带内（不能把整屏背景/弹窗底图这些中心恰好靠近行中心的大图层吞进来）。
    同几行既被行背景容器、又被行内容容器命中时只保留覆盖更全的那组（面积大的 = 带底框的那组）。"""
    exclude_ids = exclude_ids or set()
    lc = C.GEOM["lists"]
    cands = [n for n in nodes if n.get("type") in ("unknown", "image", "container")
             and (n.get("width") or 0) >= lc["flat_min_w"] and (n.get("height") or 0) >= lc["flat_min_h"] and id(n) not in exclude_ids]
    by = defaultdict(list)
    for n in cands:
        by[(norm_base(n.get("name", "")), num(n.get("width", 0)), num(n.get("height", 0)))].append(n)
    cand_out = []
    for (base, w, h), mem in by.items():
        if len(mem) < 3:
            continue
        ms = sorted(mem, key=lambda n: (n.get("y", 0), n.get("x", 0)))
        xs = [extent(n)[0] for n in ms]
        ys = [extent(n)[1] for n in ms]
        if max(xs) - min(xs) > lc["flat_col_align_tol"]:
            continue
        diffs = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
        pitch = sum(diffs) / len(diffs)
        if pitch <= h + lc["flat_min_gap"] or any(abs(d - pitch) > max(lc["flat_pitch_tol_px"], pitch * lc["flat_pitch_tol_frac"]) for d in diffs):
            continue
        x0, y0 = xs[0], ys[0]
        mid = {id(m) for m in ms}
        companions = [[] for _ in ms]
        xpad, ypad = lc["flat_comp_xpad"], lc["flat_comp_ypad"]
        for n in nodes:
            if id(n) in mid or id(n) in exclude_ids:
                continue
            ex = extent(n)
            # 整层必须落在某一行带内（左右 ±xpad、上下 ±ypad），大底盘/整屏图不会被误收
            if ex[2] < x0 - xpad or ex[0] > x0 + w + xpad:
                continue
            i = min(range(len(ms)), key=lambda z: abs((ex[1] + ex[3]) / 2.0 - (ys[z] + h / 2.0)))
            if ys[i] - ypad <= ex[1] and ex[3] <= ys[i] + h + ypad:
                companions[i].append(n)
        members = list(ms) + [n for cs in companions for n in cs]
        cand_out.append({"base": base, "rows": ms, "template": ms[0],
                         "template_companions": companions[0], "members": members,
                         "w": w, "h": h, "pitch": pitch, "done": False})
    # 去重：面积大的组优先（带底框的整行），它的成员集合已覆盖的面积小的那组丢弃
    cand_out.sort(key=lambda g: -(g["w"] * g["h"]))
    out, taken = [], set()
    for g in cand_out:
        if any(id(r) in taken for r in g["rows"]):
            continue
        out.append(g)
        for m in g["members"]:
            taken.add(id(m))
    return out


def merge_row_variants(tpl_children, other_items, tb, stats, list_label):
    """List 区域设计稿各 item 画得不一样——不是多个 item，而是同一 item 的**各种状态**（名次徽章 1/2/3 与名次数字 4/5、
    领取按钮与未达成/已完成状态章…），只为告诉开发「这个 item 会有这些状态」。做单个 item 模板时要**合并各 item 的特性**（v1.6.11）：
      - 模板先按首项建；其它 item 中首项没有的独有状态元素（同槽位不同元素：徽章图 vs 名次数字、按钮 vs 状态章）
        → 按相对位置并进模板（运行时按数据切显隐）；
      - 同槽位同类的变体（不同皮肤：img_phb_mq01→02/03、img_ggzj_wdd→ywch；不同文本：4→5、同字号同色）
        不重复加节点，记进 decisions（代表节点 + 变体清单，运行时换 skin/text）；
      - 设计稿的调色/调整层（色相/饱和度、曲线…）不是状态元素，忽略。
    返回 (extra_children, notes)：extra 已换算成模板坐标系（并入 tpl_children 一起 convert_children）。"""
    tpl_children = list(tpl_children or [])
    tx0, ty0 = tb[0], tb[1]
    entries = []                     # 模板侧槽位表
    for c in tpl_children:
        b = _ibox(c)
        entries.append({"node": c, "kind": _vkind(c), "key": _vbase(c.get("name")) if _vkind(c) != "text" else "",
                        "rel": (b[0] - tx0, b[1] - ty0, b[2] - tx0, b[3] - ty0), "variants": []})
    effect_re = C.rx(C.NAMING["effect_re"], re.I)
    extras, rows_n = [], 0
    for it in other_items:
        if not isinstance(it, dict) or it.get("type") != "container":
            continue
        rows_n += 1
        ob = extent(it)
        dx, dy = ob[0] - tx0, ob[1] - ty0
        todo = []
        for c in it.get("children") or []:
            if not isinstance(c, dict) or effect_re.search(str(c.get("name") or "")):
                continue
            cb = _ibox(c)
            if cb[2] <= cb[0] or cb[3] <= cb[1]:
                continue
            c2 = dict(c)
            c2["_rel"] = (cb[0] - ob[0], cb[1] - ob[1], cb[2] - ob[0], cb[3] - ob[1])
            todo.append(c2)
        # 第一轮：同名/同族（_vbase）同槽位 → 变体
        rest = []
        for c in todo:
            ck = _vkind(c)
            hit = None
            if ck != "text":
                kb = _vbase(c.get("name"))
                if kb:
                    for e in entries:
                        if e["kind"] == ck and e.get("key") == kb and _isame_slot(e["rel"], c["_rel"]):
                            hit = e
                            break
            if hit is None and ck == "text":
                for e in entries:
                    if e["kind"] == "text" and _isame_slot(e["rel"], c["_rel"]) and \
                            ((e["node"].get("textStyle") or {}).get("text") or "").strip() == (c.get("textStyle") or {}).get("text", "").strip():
                        hit = e
                        break
            if hit is not None:
                _rec_variant(hit, c)
            else:
                rest.append(c)
        # 第二轮：同槽位同类兼容 → 变体；否则作为「独有状态元素」并进模板
        for c in rest:
            ck = _vkind(c)
            hit = None
            for e in entries:
                if e["kind"] == ck and _isame_slot(e["rel"], c["_rel"]) and _compat(e, c):
                    hit = e
                    break
            if hit is not None:
                _rec_variant(hit, c)
                continue
            # 变高 item（v1.6.17）：只是行高不同把同样的元素挪了位置（同基名 / 同文案 / 同容器），
            # 不是新状态 —— 记成变体，不要把同一个元素重复并进模板（否则 item 里出现 _2/_3 重复组）
            dup = None
            if ck == "text":
                t2 = ((c.get("textStyle") or {}).get("text") or "").strip()
                s2 = c.get("textStyle") or {}
                for e in entries:
                    if e["kind"] != "text":
                        continue
                    t1 = ((e["node"].get("textStyle") or {}).get("text") or "").strip()
                    if t2 and t1 == t2:
                        dup = e
                        break
                    # 同字号同对齐的文本：同槽位（或变高行里上下挪了位置、只是左对齐相同）就是同一槽位
                    # 文案的数据变体（运行时填；颜色可不同，如 5星/6星 行首行高亮色 vs 后续行灰色），
                    # 不并进模板
                    s1 = e["node"].get("textStyle") or {}
                    al = str(s1.get("align") or "")
                    if abs((s1.get("size") or 0) - (s2.get("size") or 0)) <= C.GEOM["compat"]["text_size_tol"] and \
                            al == str(s2.get("align") or ""):
                        if al == "left":
                            ax1, ax2 = e["rel"][0], c["_rel"][0]          # 左对齐：看左边缘
                        elif al in ("right",):
                            ax1, ax2 = e["rel"][2], c["_rel"][2]          # 右对齐：看右边缘
                        else:
                            ax1 = (e["rel"][0] + e["rel"][2]) / 2.0        # 居中/默认：看中心
                            ax2 = (c["_rel"][0] + c["_rel"][2]) / 2.0
                        if _isame_slot(e["rel"], c["_rel"]) or abs(ax1 - ax2) <= C.GEOM["lists"]["row_variant_align_tol"]:
                            dup = e
                            break
            else:
                kb = _vbase(c.get("name"))
                if kb:
                    for e in entries:
                        if e["kind"] == ck and e.get("key") == kb:
                            dup = e
                            break
            if dup is not None:
                _rec_variant(dup, c)
                continue
            nc = {k: v for k, v in c.items() if k != "_rel"}
            nc["x"], nc["y"] = c.get("x", 0) - dx, c.get("y", 0) - dy
            extras.append(nc)
            nb = _ibox(nc)
            entries.append({"node": c, "kind": ck, "added": True,
                            "rel": (c["_rel"][0], c["_rel"][1], c["_rel"][2], c["_rel"][3]),
                            "key": _vbase(c.get("name")) if ck != "text" else "", "variants": []})
    notes = []
    for e in entries:
        if e.get("variants"):
            nm = clean_name(e["node"].get("name", "")) or e["node"].get("type")
            notes.append("%s 变体[%s]" % (nm, "；".join(dict.fromkeys(e["variants"]))[:70]))
    if extras or notes:
        if stats is not None:
            stats.setdefault("list_notes", []).append(
                "%s item 合并 %d 个 item 的状态特性：并入 %d 个独有状态元素%s%s" % (
                    list_label, rows_n + 1, len(extras),
                    ("（" + "、".join(clean_name(x.get("name", "")) or str(x.get("type")) for x in extras) + "）") if extras else "",
                    ("；同槽位变体 " + "，".join(notes)) if notes else ""))
    return extras, notes


def _rec_variant(e, c):
    ck = e["kind"]
    rep = e["node"]
    if ck == "text":
        t1 = ((rep.get("textStyle") or {}).get("text") or "").strip()
        t2 = ((c.get("textStyle") or {}).get("text") or "").strip()
        if t2 and t2 != t1:
            e["variants"].append("文本 %r→%r" % (t1, t2))
    elif ck == "image":
        n1, n2 = clean_name(rep.get("name", "")), clean_name(c.get("name", ""))
        if n2 and n2 != n1:
            e["variants"].append("%s→%s" % (n1, n2))
