# -*- coding: utf-8 -*-
"""一条命令跑完整条流水线：蓝湖 URL -> raw -> specs -> .lh（快出，默认到 .lh 就收工）。

用法:
  python pipeline.py "<蓝湖设计稿URL>" --name XxxView [--out-dir 目录名]
  python pipeline.py "<URL>" --names "画板A=XxxView,画板B=YyyView"

目录约定（启用时在 user_config 里配置一次，之后可省略参数）:
  --project  LayaAir 工程根目录（默认取配置 project，其次 $LAYA_PROJECT，其次从当前目录向上找含 assets/atlas 的工程根）
  --out-dir  UI 导出目录名（默认取配置 out_dir）；.lh 统一落在 <project>/assets/pages/<out-dir>；
             从素材目录补进来的图片落在 <project>/assets/atlas/<同名目录>（out-dir 最后一段）
  --asset-search  缺失图片搜索路径（默认取配置 asset_search，可多次或分号分隔）
  --copy-found / --no-copy-found  素材目录命中的图是否拷入工程 atlas 同名目录（默认取配置，默认开）
选项:
  --work      中间产物目录（默认 ./lanhu_out/<导出目录名>）
  --bg-color  根节点底色（设计稿背景切图缺失/留白时用，如 #f7ffff）
  --stop-after fetch|specs   只跑到某一步（先看画板清单/缺图清单再决定命名时用）
  --cover-missing  缺图兜底：atlas/素材目录都没有的位图从整板 preview 裁出当占位图（只作视觉对照，不可上线）
  --fit            精修：pixel:true/宽高比不符的图层用 preview 像素实测改摆法（默认关，慢一点；小偏差交给开发者目测调）
  --check          出完 .lh 后再跑 render_check（离线渲染 + 并排对比图 + MAE，默认关）
  （默认「快出」：fetch -> to_specs -> build_lh（落盘校正 + IDE VALID 校验）就结束，不做像素级校验/对比，接受少量瑕疵交给人调）
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import user_config as UC  # noqa: E402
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


def run(script, args, allow_codes=(0,)):
    cmd = [sys.executable, "-u", os.path.join(HERE, script)] + args
    print("\n>>> %s %s" % (script, " ".join(a if " " not in a else '"%s"' % a for a in args)), flush=True)
    r = subprocess.run(cmd)
    if r.returncode not in allow_codes:
        print("!! %s 失败 (exit=%d)" % (script, r.returncode))
        sys.exit(r.returncode)


def _split_dirs(vals):
    out = []
    for v in (vals or []):
        out += [x.strip().strip('"') for x in str(v).split(";") if x.strip()]
    return out


def main():
    cfg = UC.load()
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("--out-dir", default=None, help="UI 导出目录名（相对 assets/pages），默认取配置 out_dir")
    ap.add_argument("--name", default=None)
    ap.add_argument("--names", default=None)
    ap.add_argument("--prefix", default=None)
    ap.add_argument("--project", default=None, help="LayaAir 工程根目录（默认取配置 project）")
    ap.add_argument("--work", default=None)
    ap.add_argument("--bg-color", default=None)
    ap.add_argument("--stop-after", choices=["fetch", "specs"], default=None)
    ap.add_argument("--no-grid", action="store_true")
    ap.add_argument("--suffix", default="")
    ap.add_argument("--asset-search", action="append", default=None, help="缺失图片搜索路径（可多次/分号分隔）")
    ap.add_argument("--copy-found", dest="copy_found", action="store_true", default=None)
    ap.add_argument("--no-copy-found", dest="copy_found", action="store_false")
    ap.add_argument("--cover-missing", action="store_true", help="缺图兜底：缺失位图从 preview.png 裁出当视觉占位（只作对照，不可上线）")
    ap.add_argument("--fit", action="store_true", help="精修：preview 像素实测摆法拟合（默认关）")
    ap.add_argument("--check", action="store_true", help="出完 .lh 后再跑 render_check 渲染对比（默认关，快出）")
    args = ap.parse_args()

    project = os.path.abspath(args.project or cfg.get("project") or _default_project()).replace("\\", "/")
    if not os.path.isdir(os.path.join(project, "assets", "atlas")):
        print("!! 项目路径不对（没有 assets/atlas）: %s" % project)
        print("   请先提供项目路径与 UI 导出目录名：python user_config.py set --project <项目> --out-dir <目录名> --asset-search <素材目录>")
        sys.exit(2)
    out_dir = args.out_dir or cfg.get("out_dir")
    if not out_dir:
        print("!! 还缺 UI 导出目录名：请在启用时让用户提供，并执行 python user_config.py set --project \"%s\" --out-dir <目录名>" % project)
        sys.exit(2)
    try:
        rel = UC.norm_out_dir(project, out_dir)
    except ValueError as e:
        print("!! %s" % e)
        sys.exit(2)
    P = UC.paths(project, rel, cfg.get("atlas_dir") or "")
    name = rel.split("/")[-1]

    sdirs = _split_dirs(args.asset_search) if args.asset_search else list(cfg.get("asset_search") or [])
    copy_found = cfg.get("copy_found", True) if args.copy_found is None else args.copy_found
    if not sdirs:
        print("! 未配置缺失图片搜索路径（asset_search），本次只查工程 atlas；找不到的图片会在缺图清单里提醒")

    work = os.path.abspath(args.work or os.path.join("lanhu_out", name))
    os.makedirs(work, exist_ok=True)
    raw_args = [args.url, "--out", work]
    run("fetch_raw.py", raw_args, allow_codes=(0, 2))
    with open(os.path.join(work, "meta.json"), encoding="utf-8") as f:
        meta = json.load(f)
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

    spec_args = ["--raw", work, "--project", project]
    for k in ("name", "names", "prefix"):
        if getattr(args, k):
            spec_args += ["--" + k, getattr(args, k)]
    if args.bg_color:
        spec_args += ["--bg-color", args.bg_color]
    if args.no_grid:
        spec_args.append("--no-grid")
    if args.suffix:
        spec_args += ["--suffix", args.suffix]
    if sdirs:
        spec_args += ["--asset-search", ";".join(sdirs), "--found-dir", P["atlas_rel"]]
        if copy_found:
            spec_args.append("--copy-found")
    elif args.cover_missing:
        spec_args += ["--found-dir", P["atlas_rel"]]
    if args.cover_missing:
        spec_args.append("--cover-missing")
    if args.fit:
        spec_args.append("--fit")
    run("to_specs.py", spec_args)
    if args.stop_after == "specs":
        return

    specs = os.path.join(work, "specs.json")
    run("build_lh.py", ["--specs", specs, "--out-dir", P["assets_rel"], "--project", project])
    if args.check:
        run("render_check.py", ["--specs", specs, "--out-dir", P["assets_rel"], "--project", project])
    else:
        print("\n（快出模式：已跳过 render_check 渲染对比；要并排图/MAE 加 --check，或事后单独跑 render_check.py）")
    print("\n=== 产物 ===")
    print("lh 目录  : %s" % P["lh_dir"])
    if sdirs:
        print("补图目录 : %s%s" % (P["atlas_dir"], "" if copy_found else "  (未开启 --copy-found，只定位不拷贝)"))
    print("specs    : %s" % specs)
    print("缺图清单 : %s" % (os.path.splitext(specs)[0] + ".missing.md"))
    if args.check:
        print("渲染对比 : %s" % os.path.join(work, "check_sheet.png"))


if __name__ == "__main__":
    main()
