# -*- coding: utf-8 -*-
"""一条命令跑完整条流水线：蓝湖 URL -> raw -> specs -> .lh -> 校验 -> 渲染对比。

用法:
  python pipeline.py "<蓝湖设计稿URL>" --out-dir pages/<模块>/<目录> --name XxxView [--work <工作目录>]
  python pipeline.py "<URL>" --out-dir ... --names "画板A=XxxView,画板B=YyyView"
选项:
  --project   LayaAir 工程根目录（默认 $LAYA_PROJECT，或从当前目录向上找含 assets/atlas 的工程根）
  --work      中间产物目录（默认 ./lanhu_out/<out-dir 最后一段>）
  --bg-color  根节点底色（设计稿背景切图缺失/留白时用，如 #f7ffff）
  --stop-after fetch|specs   只跑到某一步（先看画板清单/缺图清单再决定命名时用）
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.stdout.reconfigure(encoding="utf-8")
def _default_project():
    """LayaAir 工程根目录：优先 $LAYA_PROJECT，其次从当前目录向上找含 assets/atlas 的目录。"""
    p = os.environ.get("LAYA_PROJECT")
    if p:
        return p
    cur = os.getcwd()
    while True:
        if os.path.isdir(os.path.join(cur, "assets", "atlas")):
            return cur
        nxt = os.path.dirname(cur)
        if nxt == cur:
            return os.getcwd()
        cur = nxt


DEFAULT_PROJECT = _default_project()


def run(script, args, allow_codes=(0,)):
    cmd = [sys.executable, "-u", os.path.join(HERE, script)] + args
    print("\n>>> %s %s" % (script, " ".join(a if " " not in a else '"%s"' % a for a in args)), flush=True)
    r = subprocess.run(cmd)
    if r.returncode not in allow_codes:
        print("!! %s 失败 (exit=%d)" % (script, r.returncode))
        sys.exit(r.returncode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out-dir", required=True, help="相对 assets 的输出目录，如 pages/<模块>/<目录>/xxx")
    ap.add_argument("--name", default=None)
    ap.add_argument("--names", default=None)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--work", default=None)
    ap.add_argument("--bg-color", default=None)
    ap.add_argument("--stop-after", choices=["fetch", "specs"], default=None)
    ap.add_argument("--no-grid", action="store_true")
    ap.add_argument("--suffix", default="")
    args = ap.parse_args()

    work = os.path.abspath(args.work or os.path.join("lanhu_out", args.out_dir.strip("/").replace("/", "_")))
    os.makedirs(work, exist_ok=True)
    raw_args = [args.url, "--out", work]
    run("fetch_raw.py", raw_args, allow_codes=(0, 2))
    meta = json.load(open(os.path.join(work, "meta.json"), encoding="utf-8"))
    if len(meta["artboards"]) > 1 and args.name and not args.names:
        print("!! 该设计稿有 %d 个画板，--name 只适用于单画板；请改用 --names \"画板名=ViewName,...\"：" % len(meta["artboards"]))
        for i, a in enumerate(meta["artboards"], 1):
            print("  %d. %r  (%sx%s, %d 节点)" % (i, a["name"], a["width"], a["height"], a["nodeCount"]))
        sys.exit(2)
    if args.stop_after == "fetch":
        print("\n画板清单（供命名）:")
        for i, a in enumerate(meta["artboards"], 1):
            print("  %d. %s  (%sx%s, %d 节点)" % (i, a["name"], a["width"], a["height"], a["nodeCount"]))
        return

    spec_args = ["--raw", work, "--project", args.project]
    for k in ("name", "names", "prefix"):
        if getattr(args, k):
            spec_args += ["--" + k, getattr(args, k)]
    if args.bg_color:
        spec_args += ["--bg-color", args.bg_color]
    if args.no_grid:
        spec_args.append("--no-grid")
    if args.suffix:
        spec_args += ["--suffix", args.suffix]
    run("to_specs.py", spec_args)
    if args.stop_after == "specs":
        return

    specs = os.path.join(work, "specs.json")
    run("build_lh.py", ["--specs", specs, "--out-dir", args.out_dir, "--project", args.project])
    run("render_check.py", ["--specs", specs, "--out-dir", args.out_dir, "--project", args.project])
    print("\n=== 产物 ===")
    print("lh 目录 : %s" % os.path.join(args.project, "assets", args.out_dir.replace("/", os.sep)))
    print("specs   : %s" % specs)
    print("缺图清单: %s" % os.path.splitext(specs)[0] + ".missing.md")
    print("渲染对比: %s" % os.path.join(work, "check_sheet.png"))


if __name__ == "__main__":
    main()
