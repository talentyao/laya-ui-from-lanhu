# -*- coding: utf-8 -*-
"""用户级配置：项目路径 / UI 导出目录名 / 缺失图片搜索路径。

约定（可在启用技能时一次性提供，之后复用）:
  project        LayaAir 工程根目录（含 assets/atlas）
  out_dir        UI 导出目录名：.lh 统一放 <project>/assets/pages/<out_dir>；
                 从素材目录补进来的图片统一放 <project>/assets/atlas/<同名目录>（即 out_dir 最后一段）
  asset_search   缺失图片搜索路径（美术资源导出目录，如 .../ui_export），可多个
  copy_found     素材目录里命中的图片是否自动拷到 assets/atlas/<同名目录> 并生成 Image（默认 True）
  atlas_dir      可选：覆盖补图目录名（默认 = out_dir 最后一段）

配置文件: ~/.laya-ui-from-lanhu/config.json（可用 $LAYA_UI_CONFIG 覆盖）

用法:
  python user_config.py show
  python user_config.py set --project "E:/proj" --out-dir "act_demo_ui" --asset-search "E:/art/UI"
  python user_config.py set --no-copy-found
  python user_config.py check            # 退出码 0 就绪 / 4 有缺项
"""
import argparse
import json
import os
import sys

HOME = os.path.expanduser("~")
CONFIG_PATH = os.environ.get("LAYA_UI_CONFIG") or os.path.join(HOME, ".laya-ui-from-lanhu", "config.json")
DEFAULTS = {"project": "", "out_dir": "", "asset_search": [], "copy_found": True, "atlas_dir": ""}


def load():
    d = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                d.update({k: v for k, v in raw.items() if k in DEFAULTS})
        except Exception:
            pass
    if isinstance(d.get("asset_search"), str):
        d["asset_search"] = [d["asset_search"]] if d["asset_search"].strip() else []
    d["asset_search"] = [str(x).strip().strip('"').replace("\\", "/") for x in (d.get("asset_search") or []) if str(x).strip()]
    for k in ("project", "out_dir", "atlas_dir"):
        if isinstance(d.get(k), str):
            d[k] = d[k].strip().strip('"').replace("\\", "/")
    return d


def save(patch):
    d = load()
    for k, v in patch.items():
        if v is None:
            continue
        if k == "asset_search":
            if isinstance(v, str):
                v = [x.strip() for x in v.split(";") if x.strip()]
            d[k] = [str(x).strip().strip('"').replace("\\", "/") for x in v if str(x).strip()]
        elif k == "project":
            d[k] = str(v).strip().strip('"').replace("\\", "/")
        else:
            d[k] = v
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    return d


def norm_out_dir(project, out_dir):
    """把用户给的目录名规范成 assets/pages 下的相对路径（posix 分隔）；非法则抛 ValueError。

    接受: "skilltest" / "pages/skilltest" / "activity/package/xxx/ui" / <project>/assets/pages/xxx
    """
    proj = os.path.abspath(project)
    pages = os.path.join(proj, "assets", "pages")
    s = str(out_dir or "").strip().strip('"').replace("\\", "/")
    if not s:
        raise ValueError("UI 导出目录名为空")
    if os.path.isabs(s) or (len(s) > 1 and s[1] == ":"):
        ap = os.path.abspath(s)
        try:
            if os.path.commonpath([ap, pages]) != pages or ap == pages:
                raise ValueError("导出目录必须在 %s 下: %s" % (pages, out_dir))
        except ValueError as e:
            if "导出目录必须" in str(e):
                raise
            raise ValueError("导出目录必须在 %s 下: %s" % (pages, out_dir))
        rel = os.path.relpath(ap, pages).replace("\\", "/")
    else:
        rel = s.strip("/")
        if rel in ("pages", "assets/pages"):
            raise ValueError("请给出 assets/pages 下的目录名")
        for pre in ("assets/pages/", "pages/"):
            if rel.startswith(pre):
                rel = rel[len(pre):]
                break
        if not rel or ".." in rel.split("/"):
            raise ValueError("导出目录名非法: %s" % out_dir)
    return rel


def paths(project, out_dir, atlas_dir=""):
    """返回解析后的各路径（不检查存在性）。out_dir 为规范化的 pages 下相对路径。"""
    proj = os.path.abspath(project).replace("\\", "/")
    rel = out_dir.replace("\\", "/").strip("/")
    name = atlas_dir.strip().strip("/") or rel.split("/")[-1]
    return {"rel": rel, "assets_rel": "pages/" + rel,
            "lh_dir": os.path.join(proj, "assets", "pages", rel.replace("/", os.sep)).replace("\\", "/"),
            "atlas_rel": "atlas/" + name,
            "atlas_dir": os.path.join(proj, "assets", "atlas", name.replace("/", os.sep)).replace("\\", "/")}


def problems(cfg=None):
    """返回 [(字段, 说明)]：缺什么/哪里不对。"""
    c = cfg or load()
    out = []
    proj = c.get("project") or ""
    if not proj:
        out.append(("project", "未提供项目路径"))
    elif not os.path.isdir(proj):
        out.append(("project", "项目路径不存在: %s" % proj))
    elif not os.path.isdir(os.path.join(proj, "assets", "atlas")):
        out.append(("project", "项目里没有 assets/atlas，不像是 LayaAir 工程: %s" % proj))
    if not c.get("out_dir"):
        out.append(("out_dir", "未提供 UI 导出目录名（将放在 assets/pages/<目录名>）"))
    if proj and os.path.isdir(proj) and c.get("out_dir"):
        try:
            norm_out_dir(proj, c["out_dir"])
        except ValueError as e:
            out.append(("out_dir", str(e)))
    if not c.get("asset_search"):
        out.append(("asset_search", "未提供缺失图片搜索路径（美术资源导出目录，如 D:\\art\\ui_export）"))
    else:
        for d in c["asset_search"]:
            if not os.path.isdir(d):
                out.append(("asset_search", "搜索路径不存在: %s" % d))
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["show", "set", "check"])
    ap.add_argument("--project", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--asset-search", action="append", default=None, help="可多次或分号分隔")
    ap.add_argument("--atlas-dir", default=None)
    ap.add_argument("--copy-found", dest="copy_found", action="store_true", default=None)
    ap.add_argument("--no-copy-found", dest="copy_found", action="store_false")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    if a.cmd == "set":
        patch = {"project": a.project, "out_dir": a.out_dir, "asset_search": a.asset_search,
                 "atlas_dir": a.atlas_dir, "copy_found": a.copy_found}
        save({k: v for k, v in patch.items() if v is not None})
        print("已保存配置:", CONFIG_PATH)
    cfg = load()
    pr = problems(cfg)
    info = dict(cfg)
    if cfg.get("project") and cfg.get("out_dir"):
        try:
            info.update(paths(cfg["project"], norm_out_dir(cfg["project"], cfg["out_dir"]), cfg.get("atlas_dir") or ""))
        except ValueError as e:
            info["error"] = str(e)
    info["problems"] = [m for _, m in pr]
    if a.json:
        print(json.dumps(info, ensure_ascii=False, indent=1))
    else:
        print("配置文件   :", CONFIG_PATH)
        print("项目路径   :", cfg["project"] or "(未设置)")
        print("导出目录名 :", cfg["out_dir"] or "(未设置)")
        if info.get("lh_dir"):
            print("  .lh 输出 :", info["lh_dir"])
            print("  补图目录 :", info["atlas_dir"], "(素材目录命中的图拷到这里)")
        print("图片搜索   :", "; ".join(cfg["asset_search"]) or "(未设置)")
        print("自动补图   :", "开" if cfg.get("copy_found") else "关（只定位不拷贝）")
        if pr:
            print("\n待补全:")
            for f, m in pr:
                print("  - [%s] %s" % (f, m))
        else:
            print("\n配置就绪 ✔")
    sys.exit(0 if not pr else 4)


if __name__ == "__main__":
    main()
