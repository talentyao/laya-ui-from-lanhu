# -*- coding: utf-8 -*-
"""List 区域校验（静态模拟 1 个 / N 个 item + 非联动叠加层扫描）——脚本只出事实，判定交模型/人。

为什么这么做：运行时 List 只会画自己的 item（滚动/换数据都在 List 内部联动）。如果设计稿把
「行内动态内容」（如名次徽章 1/2/3、名次数字 4/5）留在 List 外面的根层，静态还原图看不出问题；
一旦只放 1 个 item（或换数据滚动）就露馅：那些层留在原地，不跟着 List 走。
所以这里每个 List 离线渲染三张并排图（设计稿区域 | 只放 1 个 item | 按设计稿数量静态铺开）：
  - 看「1 个 item」那张，List 矩形内剩余的设计稿内容就是没被 item 收进去的内容（运行时不会出现/不联动）；
  - 同时几何扫描 specs 树里「画在 List 之上（z 更高）且压在 List 矩形里、又不属于该 List」的图层。

输出：<work>/list_<NN>_<listName>.png 与 <work>/list_check.md（逐 List 一行，附嫌疑层清单）。
退出码：0 正常；5 有嫌疑项（--strict 时仅作提示，pipeline 不因此中断，交模型复核）。
"""
import argparse
import copy
import json
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
import render_check as RC  # noqa: E402
import ts_config as C  # noqa: E402

PAINT = tuple(C.RENDER["paint_types"])

# prefab 的 uuid -> 路径 索引在一次进程内共享（AssetIndex 默认每次渲染都重建全会话扫描）
_SHARED = {}
_OrigIndex = RC.AssetIndex


class _CachedIndex(_OrigIndex):
    def __init__(self, assets):
        super().__init__(assets)
        if assets in _SHARED:
            self.by_uuid = _SHARED[assets]

    def lookup(self, uuid):
        r = super().lookup(uuid)
        if self.by_uuid is not None and self.assets not in _SHARED:
            _SHARED[self.assets] = self.by_uuid
        return r


RC.AssetIndex = _CachedIndex


# ------------------------------------------------------------------ 结构
def collect_lists(lh):
    """返回 .lh 里所有 List 节点（含绝对坐标矩形）。prefab 实例不展开（item 模板里的 List 不在本层看）。"""
    out = []

    def walk(n, ox, oy, path):
        if not isinstance(n, dict):
            return
        if n.get("_$prefab"):
            return
        x = ox + (n.get("x") or 0)
        y = oy + (n.get("y") or 0)
        nm = n.get("name") or "?"
        if n.get("_$type") == "List":
            tmpl = (n.get("_$child") or [{}])[0] or {}
            out.append({"name": nm, "path": path + "/" + nm, "x": x, "y": y,
                        "w": n.get("width") or 0, "h": n.get("height") or 0,
                        "iw": tmpl.get("width") or 0, "ih": tmpl.get("height") or 0,
                        "rx": n.get("repeatX") or 1, "ry": n.get("repeatY") or 1,
                        "sx": n.get("spaceX") or 0, "sy": n.get("spaceY") or 0})
        for c in n.get("_$child") or []:
            walk(c, x, y, path + "/" + nm)

    for c in lh.get("_$child") or []:
        walk(c, 0, 0, "")
    return out


def _find_list_node(lh, name):
    """按名字找到 .lh 里的 List 节点（返回节点引用，供改 repeat 做单 item 模拟）。"""
    stack = list(lh.get("_$child") or [])
    while stack:
        n = stack.pop()
        if not isinstance(n, dict) or n.get("_$prefab"):
            continue
        if n.get("_$type") == "List" and n.get("name") == name:
            return n
        stack.extend(n.get("_$child") or [])
    return None


def _list_rect_spec(tree, name):
    """在 specs 树里找同名 List，返回 (rect, path)。"""
    hit = []

    def walk(n, ox, oy, path):
        if not isinstance(n, dict):
            return
        pr = n.get("props") or {}
        nm = pr.get("name") or "?"
        x = ox + (pr.get("x") or 0)
        y = oy + (pr.get("y") or 0)
        p = path + "/" + nm
        if n.get("type") == "List" and nm == name:
            hit.append(((x, y, x + (pr.get("width") or 0), y + (pr.get("height") or 0)), p))
        for c in n.get("children") or []:
            walk(c, x, y, p)

    for c in tree.get("children") or []:
        walk(c, 0, 0, "")
    return hit[0] if hit else (None, None)


def scan_unlinked(tree, list_name):
    """扫描 specs 树：画在 List 之上（z 更高）且与 List 矩形相交、又不属于该 List 的绘制节点。
    返回 (above, below_cnt)：above = [{name, type, rect, inter}]（嫌疑层），below_cnt = 被 List 盖住的下层绘制节点数（背景，不算嫌疑）。"""
    lr, lpath = _list_rect_spec(tree, list_name)
    if lr is None:
        return [], 0
    # 按 DFS 顺序（=绘制顺序：children 靠后画在上层）记每个节点的矩形、层级与是否属于某个 List
    nodes = []

    def walk2(n, ox, oy, path, list_idx_holder, desc):
        pr = n.get("props") or {}
        nm = str(pr.get("name") or "")
        x = ox + (pr.get("x") or 0)
        y = oy + (pr.get("y") or 0)
        w = pr.get("width") or 0
        h = pr.get("height") or 0
        p = path + "/" + nm
        idx = len(nodes)
        is_list = n.get("type") == "List" and p == lpath
        if is_list:
            list_idx_holder.append(idx)
        nodes.append({"idx": idx, "type": n.get("type"), "name": nm, "path": p,
                      "rect": (x, y, x + w, y + h), "desc": desc or is_list, "is_list": is_list})
        for c in n.get("children") or []:
            walk2(c, x, y, p, list_idx_holder, desc or is_list)

    holder = []
    for c in tree.get("children") or []:
        walk2(c, 0, 0, "", holder, False)
    if not holder:
        return [], 0
    lidx = holder[0]
    lx0, ly0, lx1, ly1 = lr
    above, below_cnt = [], 0
    for nd in nodes:
        if nd["desc"] or nd["is_list"]:
            continue
        if nd["type"] not in PAINT:
            continue
        x0, y0, x1, y1 = nd["rect"]
        iw = min(x1, lx1) - max(x0, lx0)
        ih = min(y1, ly1) - max(y0, ly0)
        if iw <= 0 or ih <= 0:
            continue
        inter = iw * ih
        if inter < C.RENDER["list_min_inter"]:
            continue
        if nd["idx"] > lidx:
            # 叠在 List 之上：若它自身是被别的上层容器包着的整块浮层，也照实列出让模型判断
            above.append({"name": nd["name"], "type": nd["type"], "rect": nd["rect"], "inter": inter,
                          "cover": round(inter / max(1.0, (lx1 - lx0) * (ly1 - ly0)) * 100.0, 1)})
        else:
            below_cnt += 1
    return above, below_cnt


# ------------------------------------------------------------------ 渲染
def _crop_region(img, r):
    W, H = img.size
    x0, y0, x1, y1 = [int(round(v)) for v in r]
    x0, y0 = max(0, x0), max(0, y0)
    x1, y1 = min(W, x1), min(H, y1)
    if x1 <= x0 or y1 <= y0:
        return Image.new("RGB", (1, 1), (40, 40, 40))
    return img.crop((x0, y0, x1, y1))


def _frame(d_lh, assets, list_name, single):
    """渲染一帧：single=True 时把该 List 的 repeat 改成 1x1（只放 1 个 item，裁剪框不变）。"""
    d = d_lh
    if single:
        d = copy.deepcopy(d_lh)
        node = _find_list_node(d, list_name)
        if node is not None:
            node["repeatX"], node["repeatY"] = 1, 1
    img, _stat, _missing = RC.render_lh(d, assets)
    return img


def _label_bar(width, text, height=None):
    height = height or C.RENDER["list_check_label_height"]
    bar = Image.new("RGB", (max(1, width), height), (18, 18, 18))
    ImageDraw.Draw(bar).text((4, 3), text, font=RC._truetype(RC.FONT, 13), fill=(255, 255, 255))
    return bar


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--specs", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--project", default=RC.DEFAULT_PROJECT)
    ap.add_argument("--only", nargs="*", type=int, default=None)
    ap.add_argument("--strict", action="store_true", help="有嫌疑项时 exit 5（默认仅报告，exit 0）")
    args = ap.parse_args()
    assets = os.path.join(args.project, "assets")
    lh_dir = os.path.join(assets, args.out_dir.replace("/", os.sep))
    specs_dir = os.path.dirname(os.path.abspath(args.specs))
    specs = json.load(open(args.specs, encoding="utf-8"))
    pv_path = os.path.join(specs_dir, "preview.png")
    shot = Image.open(pv_path).convert("RGB") if os.path.exists(pv_path) else None

    rows, md, suspects = [], [], 0
    for u in specs:
        if args.only and u["index"] not in args.only:
            continue
        lh_path = os.path.join(lh_dir, u["file"])
        if not os.path.exists(lh_path):
            continue
        lh = json.load(open(lh_path, encoding="utf-8"))
        lists = collect_lists(lh)
        if not lists:
            continue
        multi_cache = None
        ref_frame = None
        if shot is not None:
            ox, oy = int(round(u["origin"][0])), int(round(u["origin"][1]))
            ref_frame = Image.new("RGB", (RC.W, RC.H), (30, 30, 30))
            sx0, sy0 = max(0, ox), max(0, oy)
            sx1, sy1 = min(shot.width, ox + RC.W), min(shot.height, oy + RC.H)
            if sx1 > sx0 and sy1 > sy0:
                ref_frame.paste(shot.crop((sx0, sy0, sx1, sy1)), (sx0 - ox, sy0 - oy))
        for li in lists:
            r = (li["x"], li["y"], li["x"] + li["w"], li["y"] + li["h"])
            if multi_cache is None:
                multi_cache = _frame(lh, assets, li["name"], False)
            one = _frame(lh, assets, li["name"], True)
            ref = _crop_region(ref_frame, r) if ref_frame is not None else Image.new("RGB", _crop_region(multi_cache, r).size, (30, 30, 30))
            c_multi = _crop_region(multi_cache, r)
            c_one = _crop_region(one, r)
            above, below_cnt = scan_unlinked(u["tree"], li["name"])
            # 并排图：设计稿 | 只放1个item | 按repeat静态铺开
            gap = 6
            bar_h = C.RENDER["list_check_label_height"]
            w, h = ref.size
            strip = Image.new("RGB", (w * 3 + gap * 2, h + bar_h), (12, 12, 12))
            strip.paste(_label_bar(w, "设计稿(同区域)"), (0, 0))
            strip.paste(_label_bar(w, "模拟: 只放 1 个 item"), (w + gap, 0))
            strip.paste(_label_bar(w, "模拟: %dx%d 项静态" % (li["rx"], li["ry"])), (2 * (w + gap), 0))
            strip.paste(ref, (0, bar_h))
            strip.paste(c_one, (w + gap, bar_h))
            strip.paste(c_multi, (2 * (w + gap), bar_h))
            fn = "list_%02d_%s.png" % (u["index"], li["name"])
            strip.save(os.path.join(specs_dir, fn))
            oriented = "纵向 x%d" % li["ry"] if li["ry"] >= li["rx"] else "横向 x%d" % li["rx"]
            if above:
                suspects += 1
                verdict = "REVIEW: 疑似不联动 %d 层（%s）" % (len(above), "、".join(a["name"] for a in above[:4]))
            else:
                verdict = "OK: List 区域只有自身 item（下层背景 %d 层）" % below_cnt
            rows.append((u["file"], li["name"], "(%d,%d,%d,%d)" % (li["x"], li["y"], li["w"], li["h"]),
                         oriented, verdict, fn))
            md.append("### %s / %s\n\n- 区域 `%s`  %dx%d @(%d,%d)  %s  item=%dx%d  space=%s,%s" % (
                u["file"], li["name"], "(%d,%d,%d,%d)" % (li["x"], li["y"], li["w"], li["h"]), li["w"], li["h"],
                li["x"], li["y"], oriented, li["iw"], li["ih"], li["sx"], li["sy"]))
            md.append("- 模拟图: `%s`（左=设计稿区域  中=只放 1 个 item  右=%dx%d 静态铺开）" % (fn, li["rx"], li["ry"]))
            if above:
                md.append("- **嫌疑层（画在 List 之上、压在区域里、不属于 List）**:")
                for a in above:
                    md.append("  - `%s` [%s] rect=%s 覆盖区域 %.1f%%" % (a["name"], a["type"], a["rect"], a["cover"]))
            else:
                md.append("- 叠加嫌疑层: 无（下层背景 %d 层，被 item 盖住/在背后，不随 List 动是正常的）" % below_cnt)
            md.append("")
            print("[%d] %-16s %-10s %-30s %s  -> %s" % (u["index"], li["name"], "x%d y%d" % (li["rx"], li["ry"]),
                                                          "item=%dx%d 区域=%dx%d" % (li["iw"], li["ih"], li["w"], li["h"]), verdict, fn))
    if not rows:
        print("list_check: 没有 List 节点（或有 List 的 .lh 还没构建）")
    outp = os.path.join(specs_dir, "list_check.md")
    with open(outp, "w", encoding="utf-8") as f:
        f.write("# List 区域校验（静态模拟 1 个 / N 个 item；脚本出事实，模型/人判定）\n\n")
        f.write("> 用法：打开每张 `list_NN_<name>.png` 看三栏——「只放 1 个 item」那栏里 List 矩形内若还残留设计稿内容"
                "（名次徽章/数字/角标等根层小层），说明它们没被收进 item，运行时不会随 List 联动；"
                "「设计稿」与「N 项静态」对照可看 item 模板是否覆盖整行。\n> 嫌疑层只是几何扫描候选（如固定在滚动区上的底栏会被列出），是否真的不联动由模型判。\n\n")
        f.write("| 屏 | List | 区域 | 排布 | 结论 | 模拟图 |\n|---|---|---|---|---|---|\n")
        for row in rows:
            f.write("| %s | %s | %s | %s | %s | `%s` |\n" % row)
        f.write("\n")
        for m in md:
            f.write(m + "\n")
    print("list_check.md: %s  (List 区域 %d 个，嫌疑 %d 个)" % (outp, len(rows), suspects))
    if args.strict and suspects:
        sys.exit(5)


if __name__ == "__main__":
    main()
