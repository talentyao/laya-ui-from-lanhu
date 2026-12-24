# -*- coding: utf-8 -*-
"""从工程现有 .lh 里自动提取「项目通用做法」——只出事实与样例，不做判断。

产出（--out 目录下）：
  project_facts.json   机器可读：脚本组件、红点皮肤、各公共 prefab 的 uuid/结构/使用次数/真实实例 overrides 样例
  project_facts.md     给模型看的摘要：工程里在用什么 prefab、怎么摆、覆盖了哪些子节点、脚本挂在哪

用法:
  python project_facts.py --project <工程根> [--out <工作目录>] [--refresh]

to_specs.py 也会调用 load(project) 取其中的事实（如「哪些按钮皮肤在工程里挂了 Reddot.ts」）。
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
import ts_config as C  # noqa: E402

CACHE_DIR = os.path.expanduser(C.ASSET_RULES["facts_cache_dir"])
REDDOT_PATH_RE = C.rx(C.SCRIPT_RULES["scan_patterns"]["reddot"], re.I)
BUTTON_PATH_RE = C.rx(C.SCRIPT_RULES["scan_patterns"]["button"], re.I)
SKIP_DIRS = set(C.ASSET_RULES["facts_skip_dirs"])  # 本技能自测输出目录不计入统计


def _all_lh(assets):
    for root, dirs, files in os.walk(os.path.join(assets, "pages")):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(".lh"):
                yield os.path.join(root, f)


def _uuid_index(assets):
    """uuid -> 资产相对路径（读 .meta，含 atlas 贴图，用于解析 res:// 皮肤）。"""
    idx = {}
    for root, dirs, files in os.walk(assets):
        dirs[:] = [d for d in dirs if d not in C.ASSET_RULES["meta_scan_skip_dirs"]]
        for f in files:
            if not f.endswith(".meta"):
                continue
            p = os.path.join(root, f)
            try:
                d = json.load(open(p, encoding="utf-8"))
            except Exception:
                continue
            u = d.get("uuid") or ""
            if u:
                idx[u] = os.path.relpath(p[:-5], assets).replace("\\", "/")
    return idx


def _skin_base(n, uidx):
    sk = str(n.get("skin") or "")
    if sk.startswith("res://"):
        sk = uidx.get(sk[6:], "")
    return os.path.splitext(os.path.basename(sk))[0]


def _walk(nodes, fn, parent=None):
    for n in nodes or []:
        fn(n, parent)
        _walk(n.get("_$child"), fn, n)


def _snippet(n, keep_child=False):
    keys = ("_$type", "_$id", "name", "x", "y", "width", "height", "skin", "stateNum", "selected",
            "text", "fontSize", "color", "visible", "scaleX", "scaleY", "_$comp")
    d = {k: n[k] for k in keys if k in n}
    if n.get("_$prefab"):
        d["_$prefab"] = n["_$prefab"]
        d["_$child(overrides)"] = [c for c in (n.get("_$child") or []) if c.get("_$override")] or None
    elif keep_child and n.get("_$child"):
        d["children"] = [_snippet(c) for c in n["_$child"]]
    return d


def scan(project):
    assets = os.path.join(project, "assets")
    if not os.path.isdir(assets):
        raise SystemExit("找不到 assets: %s" % assets)
    scripts = defaultdict(lambda: {"count": 0, "on": Counter(), "names": Counter()})
    prefabs = defaultdict(lambda: {"count": 0, "names": Counter(), "list_item": 0, "samples": [], "comp": Counter()})
    buttons = {"total": 0, "with_comp": 0, "skins": Counter(), "reddot_skins": Counter(), "state2": Counter(),
               "label_colors": Counter(), "by_state_selected": Counter()}
    plain_reddot = Counter()
    n_views = 0
    uidx = _uuid_index(assets)
    for p in _all_lh(assets):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        n_views += 1
        rel = os.path.relpath(p, assets).replace("\\", "/")
        tmpl_ids = set()

        def visit(n, parent):
            comp = n.get("_$comp") or []
            for c in comp:
                u = c.get("_$type") or ""
                sp = c.get("scriptPath") or u
                s = scripts[u or sp]
                s["scriptPath"] = sp
                s["count"] += 1
                s["on"][n.get("_$type") or "?"] += 1
                s["names"][n.get("name") or "?"] += 1
                if REDDOT_PATH_RE.search(sp):
                    if n.get("_$type") == "Button":
                        sk = _skin_base(n, uidx)
                        if sk:
                            buttons["reddot_skins"][sk] += 1
                    else:
                        plain_reddot[(n.get("_$type") or "?") + ":" + (n.get("name") or "?")] += 1
            if n.get("_$type") == "Button":
                buttons["total"] += 1
                if comp:
                    buttons["with_comp"] += 1
                sk = _skin_base(n, uidx)
                buttons["skins"][sk or "?"] += 1
                sn = int(n.get("stateNum") or 1)
                if sn >= 2:
                    buttons["state2"][sn] += 1
                    if n.get("selected"):
                        buttons["by_state_selected"][sk or "?"] += 1
                lc = n.get("labelColors")
                if lc:
                    buttons["label_colors"][str(lc)] += 1
            if n.get("_$prefab"):
                u = n["_$prefab"]
                pf = prefabs[u]
                pf["count"] += 1
                pf["names"][n.get("name") or "?"] += 1
                if parent is not None and parent.get("_$type") == "List":
                    pf["list_item"] += 1
                ovs = [c for c in (n.get("_$child") or []) if c.get("_$override")]
                if ovs and len(pf["samples"]) < 4:
                    pf["samples"].append({"where": rel, "name": n.get("name"), "x": n.get("x"), "y": n.get("y"),
                                          "width": n.get("width"), "height": n.get("height"),
                                          "scaleX": n.get("scaleX"), "overrides": ovs})

        _walk(d.get("_$child"), visit)
    out_pf = {}
    for u, v in prefabs.items():
        path = uidx.get(u, "")
        # 同一个 prefab 也可能从未被实例化（如只在运行时挂）；跳过未知 uuid
        if not path:
            continue
        entry = {"uuid": u, "path": path, "instances": v["count"], "names": v["names"].most_common(6),
                 "list_item": v["list_item"], "samples": v["samples"]}
        # prefab 自身结构：子节点 id/name/type/尺寸/坐标（模型写 overrides 时要用 id）
        fp = os.path.join(assets, path.replace("/", os.sep))
        if os.path.exists(fp):
            try:
                pd = json.load(open(fp, encoding="utf-8"))
            except Exception:
                pd = {}
            slots = []
            for c in pd.get("_$child") or []:
                slots.append(_snippet(c, keep_child=True))
            entry.update({"root": {k: pd.get(k) for k in ("_$type", "width", "height", "name") if pd.get(k) is not None},
                          "slots": slots})
            if pd.get("_$comp"):
                entry["prefab_comp"] = pd["_$comp"]
        out_pf[u] = entry
    scr = {}
    for u, v in scripts.items():
        scr[u] = {"scriptPath": v.get("scriptPath"), "count": v["count"], "on": dict(v["on"]), "names": v["names"].most_common(8)}
    return {
        "project": project.replace("\\", "/"),
        "scanned_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "views": n_views,
        "scripts": scr,
        "buttons": {
            "total": buttons["total"], "with_comp": buttons["with_comp"],
            "reddot_skins": dict(buttons["reddot_skins"]),
            "state2_by_num": {str(k): v for k, v in buttons["state2"].items()},
            "selected_skins": dict(buttons["by_state_selected"]),
            "label_colors": buttons["label_colors"].most_common(6),
        },
        "reddot_on_plain_nodes": dict(plain_reddot),
        "prefabs": out_pf,
    }


def _load_cache(project):
    key = re.sub(r"[^A-Za-z0-9]+", "_", os.path.abspath(project))[-int(C.ASSET_RULES["facts_cache_key_len"]):] + ".json"
    return os.path.join(CACHE_DIR, key)


def load(project, refresh=False):
    """给 to_specs 用：读缓存或现扫。"""
    cp = _load_cache(project)
    if not refresh and os.path.exists(cp):
        try:
            d = json.load(open(cp, encoding="utf-8"))
            if d.get("project") == project.replace("\\", "/"):
                return d
        except Exception:
            pass
    d = scan(project)
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        json.dump(d, open(cp, "w", encoding="utf-8"), ensure_ascii=False)
    except Exception:
        pass
    return d


def to_md(d, detail=14):
    L = []
    A = L.append
    A("# 项目事实摘要（自动扫描工程 .lh 得到，非手写规则）")
    A("")
    A("- 工程：`%s`；扫描 `assets/pages/**/*.lh` 共 %d 份（不含 skilltest）；生成时间 %s" % (d["project"], d["views"], d["scanned_at"]))
    A("")
    A("## 1. 脚本组件（`_$comp`）—— 按脚本看谁在挂")
    A("")
    A("| 脚本 scriptPath | 组件 uuid (`_$type`) | 出现次数 | 挂在哪些节点类型 | 典型节点名 |")
    A("|---|---|---|---|---|")
    for u, s in sorted(d["scripts"].items(), key=lambda kv: -kv[1]["count"]):
        A("| `%s` | `%s` | %d | %s | %s |" % (s["scriptPath"], u, s["count"],
          ", ".join("%s×%d" % (k, v) for k, v in sorted(s["on"].items(), key=lambda kv: -kv[1])),
          ", ".join("%s×%d" % (k, v) for k, v in s["names"][:5])))
    A("")
    B = d["buttons"]
    A("### Button 惯例")
    A("")
    A("- 工程里 Button 共 %d 个，其中 %d 个挂 `Button.ts`（点击缩放）；**挂红点的按钮皮肤**（工程真实统计，共 %d 种）：%s" % (
        B["total"], B["with_comp"], len(B["reddot_skins"]),
        ", ".join("`%s`×%d" % (k, v) for k, v in sorted(B["reddot_skins"].items(), key=lambda kv: -kv[1])[:40])))
    A("- 多态按钮 `stateNum` 分布：%s；其中**设计期就选中**（`selected:true`）的皮肤：%s" % (
        B["state2_by_num"], ", ".join("`%s`" % k for k in list(B["selected_skins"])[:20]) or "无"))
    A("- `labelColors` 常见取值：%s" % ("；".join("`%s`×%d" % (k, v) for k, v in B["label_colors"][:4])))
    if d.get("reddot_on_plain_nodes"):
        A("- 红点也挂在非 Button 节点上（Box/Image 做红点底）：%s" % ", ".join(
            "`%s`×%s" % (k, v) for k, v in sorted(d["reddot_on_plain_nodes"].items(), key=lambda kv: -kv[1])[:12]))
    A("")
    A("## 2. 公共 prefab（被实例化次数 · 工程真实用法与 overrides 样例）")
    A("")
    A("| prefab | uuid | 实例数 | 常用节点名 | 作为列表项 | 根类型/尺寸 |")
    A("|---|---|---|---|---|---|")
    pfs = sorted(d["prefabs"].items(), key=lambda kv: -kv[1]["instances"])
    for u, p in pfs[:40]:
        if p["instances"] < 2 and not p["list_item"]:
            continue
        root = p.get("root") or {}
        A("| `%s` | `%s` | %d | %s | %d | %s %s×%s |" % (p["path"], u[:8], p["instances"],
          ", ".join("%s" % k for k, _ in p["names"][:3]), p["list_item"], root.get("_$type", "?"), root.get("width", "?"), root.get("height", "?")))
    A("")
    A("> 其余 %d 个低频 prefab 见 `project_facts.json` 的 `prefabs`（按需用 `--detail N` 或 `--only 关键字` 展开）。" % max(0, len(pfs) - detail))
    A("")
    A("### 展开：模型写 overrides 需要知道 prefab 内部子节点 id")
    for u, p in pfs[:detail]:
        if not p.get("slots"):
            continue
        A("")
        A("#### `%s`（uuid `%s`，实例 %d 次）" % (p["path"], u, p["instances"]))
        A("")
        def fmt(n, ind=0):
            t = n.get("_$type", "?")
            ext = []
            for k in ("x", "y", "width", "height"):
                if k in n:
                    ext.append("%s=%s" % (k, n[k]))
            if n.get("skin"):
                ext.append("skin=`%s`" % n["skin"])
            if n.get("text") is not None and t in ("Label", "Button"):
                ext.append("text=%r" % n.get("text"))
            if n.get("stateNum"):
                ext.append("stateNum=%s" % n["stateNum"])
            if n.get("_$comp"):
                ext.append("comp=%s" % ",".join(os.path.basename(str(c.get("scriptPath") or c.get("_$type"))) for c in n["_$comp"]))
            A("%s- `%s` %s `%s` %s %s" % ("  " * ind, n.get("_$id", "-"), t, n.get("name", "?"), " ".join(ext),
                                          ("── 子节点：\n" + "" if n.get("children") else "")))
            for c in n.get("children") or []:
                fmt(c, ind + 1)
        for s in p["slots"]:
            fmt(s)
        if p.get("samples"):
            A("")
            A("真实实例 overrides（照此填写即可，`_$override` 是子节点 id）：")
            A("")
            A("```json")
            for s in p["samples"][:3]:
                A("// %s  name=%s x=%s y=%s %s" % (s["where"], s.get("name"), s.get("x"), s.get("y"),
                  ("w=%s h=%s" % (s.get("width"), s.get("height"))) if s.get("width") is not None else ""))
                A(json.dumps(s["overrides"], ensure_ascii=False))
            A("```")
    A("")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--out", default=None, help="输出目录（写 project_facts.json / project_facts.md）")
    ap.add_argument("--refresh", action="store_true", help="忽略缓存重新扫描")
    ap.add_argument("--detail", type=int, default=14, help="md 里展开细节的 prefab 个数（按实例数排序），默认 14")
    ap.add_argument("--only", default=None, help="只输出名字/路径含该关键字的 prefab 细节（忽略 --detail）")
    args = ap.parse_args()
    d = load(args.project, refresh=args.refresh)
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        json.dump(d, open(os.path.join(args.out, "project_facts.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        if args.only:
            dd = dict(d)
            k = args.only.lower()
            dd["prefabs"] = {u: p for u, p in d["prefabs"].items() if k in p["path"].lower() or any(k in (nm or "").lower() for nm, _ in p["names"])}
            md = to_md(dd, detail=999)
        else:
            md = to_md(d, detail=args.detail)
        open(os.path.join(args.out, "project_facts.md"), "w", encoding="utf-8").write(md)
        print("facts:", os.path.join(args.out, "project_facts.md"), "(%d 份视图, %d 个 prefab, %d 个脚本)" % (
            d["views"], len(d["prefabs"]), len(d["scripts"])))
    else:
        print(to_md(d))


if __name__ == "__main__":
    main()
