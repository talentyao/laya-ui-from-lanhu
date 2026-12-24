# -*- coding: utf-8 -*-
"""蓝湖设计稿地址 -> raw-tree.json / meta.json / preview.png

用法:
  python fetch_raw.py "<蓝湖设计稿URL>" --out <目录>
  python fetch_raw.py "<蓝湖项目URL>" --list            # 只列出项目里的设计稿（URL 没有 image_id/child 时自动进入）
  python fetch_raw.py "<URL>" --with-preview            # 同时下载整板预览图（默认下载，--no-preview 可关）

URL 参数: tid/team_id, pid/project_id, image_id/docId, child（detailDetach 链接里 child 才是当前设计稿）
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lanhu_api as LA
import ts_config as C


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out", default=None, help="输出目录（默认 ./<rules asset_rules.default_raw>）")
    ap.add_argument("--image-id", default=None, help="显式指定设计稿 id（覆盖 URL 里的）")
    ap.add_argument("--list", action="store_true", help="列出项目内所有设计稿")
    ap.add_argument("--keyword", default=None, help="配合 --list 过滤名称")
    ap.add_argument("--no-preview", action="store_true")
    args = ap.parse_args()

    p = LA.parse_lanhu_url(args.url)
    api = LA.Lanhu()

    if args.list:
        pname, designs = api.list_designs(p["team_id"], p["project_id"])
        kw = (args.keyword or "").lower()
        print("项目: %s  设计稿 %d 份" % (pname, len(designs)))
        for i, d in enumerate(designs):
            if kw and kw not in (d["name"] or "").lower():
                continue
            print("%3d  %-28s %4sx%-4s %s" % (i + 1, d["name"], d["width"], d["height"], d["id"]))
        return

    iid, src = LA.pick_image_id(p, args.image_id)
    if not iid:
        print("URL 里没有 image_id/child，列出项目设计稿供选择（把 --image-id 或 child 对应 id 传进来）:")
        pname, designs = api.list_designs(p["team_id"], p["project_id"])
        print("项目: %s  设计稿 %d 份" % (pname, len(designs)))
        for i, d in enumerate(designs):
            print("%3d  %-28s %4sx%-4s %s" % (i + 1, d["name"], d["width"], d["height"], d["id"]))
        sys.exit(2)

    out = os.path.abspath(args.out or C.ASSET_RULES["default_raw"])
    os.makedirs(out, exist_ok=True)
    t0 = time.time()
    res = api.get_design_json(p["team_id"], p["project_id"], iid)
    raw = LA.to_raw_design(res["sketch"])
    if not raw["artboards"]:
        print("!! 没识别到 %dx%d 画板（board=%s %sx%s，顶层可见层 %d 个）" % (
            int(C.CANVAS_W), int(C.CANVAS_H), raw["boardName"], raw["boardWidth"], raw["boardHeight"],
            len((res["sketch"].get("board") or {}).get("visible") or [])))
    name = raw["boardName"]
    try:
        _, designs = api.list_designs(p["team_id"], p["project_id"])
        hit = next((d for d in designs if d["id"] == iid), None)
        if hit:
            name = hit["name"]
    except Exception:
        pass

    pv_file = None
    if res["preview_url"] and not args.no_preview:
        try:
            pv_file = os.path.join(out, "preview.png")
            open(pv_file, "wb").write(api.download_image(res["preview_url"]))
        except Exception as e:
            pv_file = None
            print("预览图下载失败（不影响生成）:", str(e)[:120])

    arts = [dict(a, nodeCount=LA.count_nodes(raw["nodes"].get(a["name"], []))) for a in raw["artboards"]]
    meta = {"url": args.url, "team_id": p["team_id"], "project_id": p["project_id"], "image_id": iid,
            "image_id_source": src, "name": name, "boardName": raw["boardName"],
            "boardSize": "%sx%s" % (raw["boardWidth"], raw["boardHeight"]),
            "sliceScale": res["slice_scale"], "isFigma": res["is_figma"],
            "preview": os.path.basename(pv_file) if pv_file else None, "artboards": arts}
    json.dump(raw, open(os.path.join(out, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
    json.dump(meta, open(os.path.join(out, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    print("设计稿: %s  id=%s(%s)  整板 %s  画板 %d 个  %.1fs" % (name, iid, src, meta["boardSize"], len(arts), time.time() - t0))
    for i, a in enumerate(arts):
        print("  [%d] %-18s origin=(%s,%s) %sx%s 节点=%d" % (i + 1, a["name"], a["left"], a["top"], a["width"], a["height"], a["nodeCount"]))
    print("raw-tree:", os.path.join(out, "raw-tree.json"), " preview:", pv_file or "无")


if __name__ == "__main__":
    main()
