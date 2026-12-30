#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""模型复核工具：在 1:1 还原的 specs.json 上「从视觉上重新分组」（脚本只做确定的几何/树操作，分组判断由模型做）。

用法:
  python regroup.py outline --specs specs.json [--only 视图名] [--out outline.md]
      打印每屏的节点大纲（相对父坐标 + 绝对包围盒 + 类型 + 文本），给模型看「哪些东西视觉上在一起」
  python regroup.py apply --specs specs.json --plan plan.json [--out specs.json]
      plan.json: {"views":[{"file":"XxxView.lh","ops":[...]}]}
      op:
        {"op":"rename","target":"旧名","name":"新名","in":"父名"}        语义改名（ASCII 标识符；in 可选=只在该父节点子树里找）
        {"op":"group","name":"组名","members":["a","b",...]}             把同父的这几个兄弟收进一个新 Box（按原 z 序）
        {"op":"ungroup","target":"box名"}                                 拆掉这个 Box，孩子提级（叠加 box 的坐标）
        {"op":"to_list","name":"list名","members":["a","b",...]}          同规格、规则排列(横排/竖排/网格)的多个兄弟 → List
                                                                          （第 1 个当 itemRender 模板，挂 ItemListRenderHandler.ts）
      成员用当前节点名（同级唯一）；target/members 只在同一父下找。
"""
import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_config as C  # noqa: E402
from user_config import load as load_user_config  # noqa: E402

if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

# 规则统一来自 rules/scripts.json（不再在脚本里留副本）
ITEM_LIST_COMP = C.ITEM_LIST_COMP


def _project():
    return load_user_config().get("project") or ""


class PSizes:
    """prefab 实例没写 width/height 时，按 <project>/assets/<prefab_path> 根节点尺寸补。"""
    def __init__(self, project):
        self.project = project
        self.c = {}

    def wh(self, n):
        p = n.get("props") or {}
        w, h = p.get("width"), p.get("height")
        if (w is None or h is None) and n.get("type") == "Prefab" and n.get("prefab_path") and self.project:
            rel = n["prefab_path"]
            if rel not in self.c:
                try:
                    root = json.load(open(os.path.join(self.project, "assets", rel.replace("/", os.sep)), encoding="utf-8"))
                    self.c[rel] = (root.get("width", 0), root.get("height", 0))
                except Exception:
                    self.c[rel] = (0, 0)
            w = self.c[rel][0] if w is None else w
            h = self.c[rel][1] if h is None else h
        return float(w or 0), float(h or 0)


def rect(n, ps):
    p = n.get("props") or {}
    w, h = ps.wh(n)
    x, y = float(p.get("x", 0) or 0), float(p.get("y", 0) or 0)
    ax, ay = float(p.get("anchorX", 0) or 0), float(p.get("anchorY", 0) or 0)
    return [x - w * ax, y - h * ay, x - w * ax + w, y - h * ay + h]


def num(v):
    v = round(float(v), 4)
    return int(v) if v.is_integer() else v


def shift(n, dx, dy):
    m = dict(n)
    p = dict(n.get("props") or {})
    p["x"] = num(float(p.get("x", 0) or 0) - dx)
    p["y"] = num(float(p.get("y", 0) or 0) - dy)
    m["props"] = p
    return m


ASCII = C.rx(C.NAMING["patterns"]["ascii_ident"])


def outline_tree(n, ps, depth, ox, oy, lines, only_names=None):
    r = rect(n, ps)
    ax0, ay0 = ox + r[0], oy + r[1]
    p = n.get("props") or {}
    t = "Prefab" if n.get("type") == "Prefab" else n.get("type", "?")
    s = "%s%s %s  abs(%s,%s %sx%s)" % ("  " * depth, t, p.get("name"), num(ax0), num(ay0), num(r[2] - r[0]), num(r[3] - r[1]))
    if n.get("prefab_path"):
        s += "  <- %s" % n["prefab_path"]
    if p.get("text") is not None and p.get("text") != "":
        s += "  “%s”" % str(p["text"]).replace("\n", "\\n")[:24]
    if p.get("skin"):
        s += "  [%s]" % os.path.basename(str(p["skin"]))
    lines.append(s)
    for c in n.get("children") or []:
        outline_tree(c, ps, depth + 1, ax0, ay0, lines, only_names)


def find_parent(root, name, scope=None):
    """返回 (parent_children_list, index)；只在同一父的孩子里找。给了 scope（父节点名）则只在该子树里找。"""
    if scope:
        sn, _ = find_parent(root, scope)
        if sn is None:
            raise SystemExit("rename: 找不到 scope 节点 %s" % scope)
        root = sn[_]
    stack = [root]
    while stack:
        cur = stack.pop()
        ch = cur.get("children") or []
        for i, c in enumerate(ch):
            if (c.get("props") or {}).get("name") == name:
                return ch, i
        stack.extend(ch)
    return None, -1


def siblings_of(root, names):
    """几个名字必须是同一父下的孩子；返回 (children_list, [idx...])。"""
    for nm in names:
        ch, i = find_parent(root, nm)
        if ch is None:
            raise SystemExit("找不到节点: %s" % nm)
        if nm == names[0]:
            base, idxs = ch, [i]
        else:
            if ch is not base:
                raise SystemExit("成员不在同一父下: %s" % nm)
            idxs.append(i)
    return base, idxs


def apply_ops(tree, ops, ps, log):
    for op in ops:
        kind = op.get("op")
        if kind == "rename":
            ch, i = find_parent(tree, op["target"], op.get("in"))
            if ch is None:
                raise SystemExit("rename: 找不到 %s%s" % ((op.get("in") + "/") if op.get("in") else "", op["target"]))
            if not ASCII.match(op["name"] or ""):
                raise SystemExit("rename: 名字必须 ASCII 标识符: %s" % op["name"])
            ch[i]["props"]["name"] = op["name"]
            log.append("rename %s -> %s" % (op["target"], op["name"]))
        elif kind == "group":
            mem = op.get("members") or []
            if len(mem) < 2:
                raise SystemExit("group %s 至少 2 个成员" % op.get("name"))
            ch, idxs = siblings_of(tree, mem)
            idxs = sorted(idxs)
            rs = [rect(ch[k], ps) for k in idxs]
            gx = min(r[0] for r in rs)
            gy = min(r[1] for r in rs)
            gx2 = max(r[2] for r in rs)
            gy2 = max(r[3] for r in rs)
            kids = [shift(ch[k], gx, gy) for k in idxs]
            box = {"type": "Box", "props": {"name": op["name"], "x": num(gx), "y": num(gy),
                                            "width": num(gx2 - gx), "height": num(gy2 - gy)}, "children": kids}
            for k in reversed(idxs):
                ch.pop(k)
            ch.insert(idxs[0], box)
            log.append("group %s = %s (%sx%s @%s,%s)" % (op["name"], "+".join(mem), num(gx2 - gx), num(gy2 - gy), num(gx), num(gy)))
        elif kind == "ungroup":
            ch, i = find_parent(tree, op["target"])
            if ch is None:
                raise SystemExit("ungroup: 找不到 %s" % op["target"])
            box = ch[i]
            if box.get("type") != "Box" or not (box.get("children") or []):
                raise SystemExit("ungroup: %s 不是有孩子的 Box" % op["target"])
            bx, by = float(box["props"].get("x", 0)), float(box["props"].get("y", 0))
            kids = [shift(c, -bx, -by) for c in box["children"]]
            ch[i:i + 1] = kids
            log.append("ungroup %s -> %d 个孩子提级" % (op["target"], len(kids)))
        elif kind == "to_list":
            mem = op.get("members") or []
            if len(mem) < 2:
                raise SystemExit("to_list %s 至少 2 个成员" % op.get("name"))
            ch, idxs = siblings_of(tree, mem)
            rs = [rect(ch[k], ps) for k in idxs]
            ws = [r[2] - r[0] for r in rs]
            hs = [r[3] - r[1] for r in rs]
            rg = C.GEOM["regroup"]
            if max(ws) - min(ws) > rg["size_tol_px"] or max(hs) - min(hs) > rg["size_tol_px"]:
                raise SystemExit("to_list: 成员尺寸不一致，不能当一个 item 模板")
            q = rg["row_quantum"]
            order = sorted(idxs, key=lambda k: (round(rs[idxs.index(k)][1] / q), rs[idxs.index(k)][0]))
            rs = [rect(ch[k], ps) for k in order]
            w, h = ws[0], hs[0]
            # 分列/分行：按中心 y 聚类成行
            rows = []
            for r in rs:
                cy = (r[1] + r[3]) / 2.0
                if rows and abs(cy - rows[-1]["cy"]) <= h * rg["row_center_frac"]:
                    rows[-1]["r"].append(r)
                else:
                    rows.append({"cy": cy, "r": [r]})
            for row in rows:
                row["r"].sort(key=lambda r: r[0])
            nrows = len(rows)
            cols = max(len(row["r"]) for row in rows)
            if cols > 1 and nrows > 1:
                xs = [r[0] for r in rows[0]["r"]]
                ys = [row["r"][0][1] for row in rows]
                if any(len(row["r"]) != cols for row in rows):
                    raise SystemExit("to_list: 不是规则网格（每行列数不同）")
                sx = (xs[-1] - xs[0]) / (cols - 1) - w
                sy = (ys[-1] - ys[0]) / (nrows - 1) - h
                rx, ry = cols, nrows
                lw = xs[-1] - xs[0] + w
                lh = ys[-1] - ys[0] + h
            elif cols == 1:      # 单列
                ys = [row["r"][0][1] for row in rows]
                sy = (ys[-1] - ys[0]) / (nrows - 1) - h
                rx, ry, sx = 1, nrows, 0
                lw, lh = w, ys[-1] - ys[0] + h
            else:                # 单行
                xs = [r[0] for r in rows[0]["r"]]
                sx = (xs[-1] - xs[0]) / (cols - 1) - w
                rx, ry, sy = cols, 1, 0
                lw, lh = xs[-1] - xs[0] + w, h
            x0, y0 = rs[0][0], rs[0][1]
            tpl = shift(ch[order[0]], x0, y0)
            tpl["props"]["name"] = op.get("item_name") or C.NAMING["template_name"]
            lst = {"type": "List", "props": {"name": op["name"], "x": num(x0), "y": num(y0), "width": num(lw), "height": num(lh),
                                             "repeatX": rx, "repeatY": ry, "spaceX": num(sx), "spaceY": num(sy),
                                             "scrollType": 2, "_comp": ITEM_LIST_COMP}, "children": [tpl]}
            for k in sorted(order, reverse=True):
                ch.pop(k)
            ch.insert(min(order), lst)
            log.append("to_list %s r%dx%d %sx%s space(%s,%s)" % (op["name"], rx, ry, num(lw), num(lh), num(sx), num(sy)))
        else:
            raise SystemExit("未知 op: %s" % kind)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["outline", "apply"])
    ap.add_argument("--specs", required=True)
    ap.add_argument("--only", default=None, help="只看/只改文件名包含该关键字的视图")
    ap.add_argument("--out", default=None)
    ap.add_argument("--plan", default=None)
    ap.add_argument("--project", default=None)
    args = ap.parse_args()
    specs = json.load(open(args.specs, encoding="utf-8"))
    ps = PSizes(args.project or _project())
    if args.cmd == "outline":
        lines = []
        for u in specs:
            if args.only and args.only not in u["file"]:
                continue
            r = rect(u["tree"], ps)
            lines.append("## %s  (%s, %s)" % (u["file"], num(r[2]), num(r[3])))
            for c in u["tree"].get("children") or []:
                outline_tree(c, ps, 1, 0, 0, lines)
            lines.append("")
        txt = "\n".join(lines)
        if args.out:
            io.open(args.out, "w", encoding="utf-8").write(txt + "\n")
            print("outline:", args.out)
        else:
            print(txt)
        return
    plan = json.load(open(args.plan, encoding="utf-8"))
    views = plan.get("views", plan if isinstance(plan, list) else [plan])
    for v in views:
        u = next((x for x in specs if x["file"] == v["file"]), None)
        if u is None:
            raise SystemExit("plan 里的视图不在 specs: %s" % v["file"])
        log = []
        apply_ops(u["tree"], v.get("ops") or [], ps, log)
        print("[%s]" % v["file"])
        for s in log:
            print("  " + s)
    out = args.out or args.specs
    json.dump(specs, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    from dynamic_ui import write_report
    write_report(ps.project, specs, out)
    print("specs ->", out, " (接着重跑 build_lh.py + render_check.py 验证)")


if __name__ == "__main__":
    main()
