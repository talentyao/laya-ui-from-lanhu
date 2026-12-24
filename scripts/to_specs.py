# -*- coding: utf-8 -*-
"""raw-tree.json -> 流水线内部 specs 格式（Image/Label/Box/List 节点树 + 坐标 + 尺寸 + skin 路径）。

实现按职责拆到 ts_config / ts_names / ts_assets / ts_geom / ts_layout / ts_lists / ts_build；
本文件是对外入口与兼容 re-export，main 负责确定性编排 + decisions.md 记账。
（语义命名由模型写 regroup_plan.json，脚本只登记「待语义命名」占位清单，不猜语义名。）
"""
import argparse
import io
import json
import os
import re
import sys
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

from common import default_project as _default_project

import ts_config as C
from ts_config import (HERE, SKILL_DIR, DEFAULT_PROJECT, ITEM_LIST_COMP, BUTTON_SCRIPT,
                       REDDOT_SCRIPT, load_asset_rules, load_alias, load_prefab_rules,
                       load_rules, _name_eq, alias_lookup, classify_missing, norm_display_name,
                       ASSET_RULES, ATLAS_ORDER, SURFACE_MAX_FRAC, BG_RULES, MISSING_PREFIX,
                       CJK_RE, DEFAULT_NAME_RE, SOLID_RE, ACTIONABLE, CONFIRM_ONLY, MISSING_ORDER,
                       ALIAS_CFG, PREFAB_CFG, AUTO_GROUP, AUTO_NODE_IDS)
from ts_names import (num, clean_name, norm_base, dedup, ascii_ident, sanitize_names,
                      _junk_name, _tidy_kids, _junk_notes, polish_tree,
                      parse_names, resolve_view_names, ascii_ok_name)
from ts_assets import _norm_cands, Atlas, _alpha_bbox, _bbox_fit, SearchIndex
from ts_geom import (_degenerate, extent, _off_canvas, CANVAS_W, CANVAS_H,
                     _node_wh, _rect, _rarea, _rinter, _runion, _shift_node, _group_stem,
                     _srect, _shift_spec, _spec_kind, _spec_des, _ibox, _isame_slot, _vkind,
                     _EFFECT_RE, _vbase, _compat, _prefab_name, _text_center, _det_hit,
                     _fact_script, _button_comps, detect_button_selected, find_button_label,
                     _is_multistate, _size_mismatch, count_nodes, walk_names)
from ts_layout import auto_group, tidy, _merge_spec_variants, promote_grids
from ts_lists import (find_groups, Ctx, _parent_info, _main_image, find_vstack_groups,
                      merge_contained_stacks, absorb_inside_rows, find_flat_rows,
                      merge_row_variants, _rec_variant)
from ts_build import (make_vlist, make_flat_list, fill_text_overrides, find_progress_binds,
                      find_head_binds, find_star_rows, find_button_binds, find_cost_binds,
                      find_prefab_binds, make_prefab_node, list_item_rule,
                      convert_children, make_list, make_node, icon_itemize, plan_item_reuse)

def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="lanhu_raw", help="raw-tree.json 或其所在目录")
    ap.add_argument("--out", default=None, help="specs.json 输出路径（默认与 raw-tree 同目录）")
    ap.add_argument("--name", default=None, help="单画板时的 View 名（不含 .lh），如 MailDetailView")
    ap.add_argument("--names", default=None, help='多画板映射: "画板名=ViewName,画板2=Name2"')
    ap.add_argument("--prefix", default=None, help="多画板未命中映射时的统一前缀，如 Mail -> Mail_1..N")
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--rules", default=os.path.join(SKILL_DIR, "rules"))
    ap.add_argument("--no-grid", action="store_true")
    ap.add_argument("--bg-color", default=None, help="根节点底色，如 #f7ffff")
    ap.add_argument("--suffix", default="", help="追加到文件名的后缀，如 _ai")
    ap.add_argument("--asset-search", action="append", default=None,
                    help="缺失图片搜索目录（美术资源导出目录，可多次或分号分隔），如 D:/art/ui_export")
    ap.add_argument("--copy-found", action="store_true",
                    help="把素材目录里命中的图片拷到工程 assets/<found-dir> 并直接生成 Image")
    ap.add_argument("--found-dir", default=None,
                    help="导入目录（相对 assets），如 atlas/<UI导出目录名>；默认 atlas/_found")
    ap.add_argument("--reddot", default=None,
                    help="模型决定：要挂 Reddot.ts 的按钮，逗号分隔的层名或切图基名，如 btn_djxp,btn_com_mzmy（不给则不挂；工程先例只作提示）")
    ap.add_argument("--refresh-facts", action="store_true", help="重新扫描工程 .lh 更新项目事实缓存")
    ap.add_argument("--no-group", action="store_true", help="不做自动分组（默认把视觉上在一起的兄弟层自动收进 Box 组；模型可用 regroup.py 再分组）")
    ap.add_argument("--no-tidy", action="store_true", help="不做层级整理（不删空 Box / 不塌缩单孩子纯 Box 组 / 不拆 Root 外壳）")
    ap.add_argument("--cover-missing", action="store_true",
                    help="缺图兜底：atlas 和素材目录都没有的位图（整屏拼合图/PSD 像素层）从整板 preview.png 裁出当占位图，存 assets/<found-dir>/_pv/；仅供视觉对照，含已烤进的字/头像，不可直接上线")
    args = ap.parse_args()
    return args


def setup_config(args):
    """把 --rules 里的确定性参数写回唯一配置源 ts_config。"""
    C.AUTO_GROUP = not args.no_group
    C.ALIAS_CFG = load_alias(args.rules)
    C.PREFAB_CFG = load_prefab_rules(args.rules)
    C.ASSET_RULES = load_asset_rules(args.rules)   # --rules 覆盖全部确定性参数（目录顺序/前缀/阈值）
    C.ATLAS_ORDER = C.ASSET_RULES["atlas_order"]
    C.MISSING_PREFIX = re.compile(C.ASSET_RULES["missing_prefix"])
    C.SURFACE_MAX_FRAC = float(C.ASSET_RULES["surface_max_frac"])
    SearchIndex.PREF = tuple(C.ASSET_RULES["asset_search_pref"])


def build_context(args):
    """加载 raw-tree / atlas / 规则 / 素材搜索索引，组装 Ctx。"""
    raw_path = os.path.join(args.raw, "raw-tree.json") if os.path.isdir(args.raw) else args.raw
    raw_dir = os.path.dirname(os.path.abspath(raw_path))
    out_path = args.out or os.path.join(raw_dir, "specs.json")
    raw = json.load(open(raw_path, encoding="utf-8"))
    assets = os.path.join(args.project, "assets")
    if not os.path.isdir(assets):
        raise SystemExit("找不到项目 assets 目录: %s（检查 --project）" % assets)
    grid_db, bgr = load_rules(args.rules)
    sdirs = []
    for s in (args.asset_search or []):
        sdirs += [x.strip().strip('"') for x in str(s).split(";") if x.strip()]
    search = SearchIndex(sdirs) if sdirs else None
    if search is not None and not search.idx:
        print("!! --asset-search 目录里没找到图片: %s" % sdirs)
        search = None
    ctx = Ctx(Atlas(assets), grid_db, bgr, use_grid=not args.no_grid, project=args.project,
              search=search, copy_found=bool(args.copy_found), found_dir=args.found_dir)
    # 项目事实（工程现有 .lh 的真实做法：脚本组件、红点皮肤、prefab 用法）；扫一次后缓存
    try:
        import project_facts
        ctx.facts = project_facts.load(args.project, refresh=bool(args.refresh_facts))
    except Exception as e:
        print("  ! 读取项目事实失败（红点/脚本组件退回内置定义）: %s" % str(e)[:80])
    ctx.reddot_names = {x.strip() for x in (args.reddot or "").split(",") if x.strip()}
    ctx.cover_missing = bool(args.cover_missing)
    if not ctx.cover_missing:
        # 占位图只是 --cover-missing 那一次的对照产物：正式重跑（不带开关）时自动清掉，不留垃圾在工程 atlas 里
        n_pv = ctx.clean_cover_dir()
        if n_pv:
            print("清理上次 --cover-missing 留下的 preview 占位图: %d 张（assets/%s/_pv）" % (n_pv, ctx.found_dir))
    pv = os.path.join(raw_dir, "preview.png")
    if os.path.exists(pv):
        ctx.preview_path = pv
    if search is not None:
        print("素材搜索: %s -> %d 张图%s" % ("; ".join(search.dirs), len(search.idx),
              ("；命中导入 -> assets/%s" % ctx.found_dir) if ctx.copy_found else "；只定位不导入"))

    return raw, out_path, raw_dir, ctx, search


def check_view_names(arts, args):
    """解析 --name / --names / --prefix，校验画板名。"""
    names_map = parse_names(args.names)
    if args.name and not names_map and len(arts) > 1:
        print("!! 该设计稿有 %d 个画板，--name 只适用于单画板。请改用 --names \"画板名=ViewName,...\"：" % len(arts))
        for a in arts:
            print("   画板 %r (%sx%s)" % (a["name"], a["width"], a["height"]))
        sys.exit(2)
    vnames = resolve_view_names(arts, args.name, names_map, args.prefix)
    for a, v in zip(arts, vnames):
        if a["name"] not in names_map and not ascii_ok_name(v):
            print("  ! 画板 %r -> 文件名 %r 非纯英文，建议用 --names 指定" % (a["name"], v))

    return vnames


def build_unit(a, vn, i, node_list, args, ctx):
    """把一个画板的 raw 节点树转成 specs 单元 + 记账。"""
    nodes = node_list
    C.AUTO_NODE_IDS.clear()   # 每个画板独立：避免上个画板已释放节点的 id() 被复用造成误判
    stats = {"image": 0, "label": 0, "box": 0, "list": 0, "button": 0, "skip": [], "lists": [], "fuzzy": [], "found": [], "alias": [], "colors": [], "prefab": [], "decisions": [], "grid": 0, "wrap": 0, "groups": []}
    ctx.origin = (a.get("left", 0), a.get("top", 0))
    ctx.board = (a.get("width") or 720, a.get("height") or 1280)
    # 画板外残留：设计稿里常有其它屏/弹窗的编组被塞进本画板的图层树（raw 坐标落在画板矩形之外，渲染不到），
    # 丢弃它们（整组 bbox 与画板 [0,0,w,h] 无交集）；若多数节点都在画板外则判定坐标方言不同、不做过滤。
    aw0, ah0 = a.get("width") or 720, a.get("height") or 1280
    off = []
    for n in nodes:
        ex = extent(n)
        if ex[2] <= 0 or ex[0] >= aw0 or ex[3] <= 0 or ex[1] >= ah0:
            off.append(n)
    if off and len(off) <= len(nodes) // 2:
        off_ids = {id(n) for n in off}
        nodes = [n for n in nodes if id(n) not in off_ids]
        stats["outside"] = [str(n.get("name")) for n in off]
    kids = convert_children(nodes, 0, 0, stats, ctx)
    kids = icon_itemize(kids, stats, ctx)      # v1.6.19：img_mp_huang 底框 + 右下角纯数量文本 的 102×102 格 → IconItem 实例
    # 同屏/跨屏 item 模板共用（v1.6.21 plan_item_reuse）要等全部画板建完统一登记，在 main() 里做
    renames = []
    sanitize_names(kids, renames)
    if not args.no_tidy:
        kids = polish_tree(kids, stats)
    stats["list"] = len(stats["lists"]) - stats.get("_merged", 0)
    aw, ah = a.get("width") or 720, a.get("height") or 1280
    rw = 720 if 700 <= aw <= 770 else num(aw)
    rh = 1280 if 1240 <= ah <= 1320 else num(ah)
    root_props = {"name": "Root", "x": 0, "y": 0, "width": rw, "height": rh, "mouseThrough": True}
    if rw != 720:
        print("  ! 画板尺寸 %sx%s 非标准 720x1280，根节点按画板实际尺寸建（%sx%s）" % (aw, ah, rw, rh))
    if args.bg_color:
        root_props["bgColor"] = args.bg_color
    unit = {"index": i + 1, "group": a["name"], "cn": a["name"], "file": vn + args.suffix + ".lh",
            "origin": [a["left"], a["top"]], "tree": {"type": "Box", "props": root_props, "children": kids}}

    return unit, stats, renames


def write_decisions(out_path, decs, ren_all):
    """输出 specs.decisions.md：确定性决策 + 待语义命名清单（交模型）。"""
    # ---- 决策记录：脚本自动做了什么、依据是什么、哪些留给模型确认 ----
    dec_path = os.path.splitext(out_path)[0] + ".decisions.md"
    dl = ["# 自动装配决策记录（供模型复核，可推翻）", "",
          "> 脚本只负责按项目事实/几何特征给出**默认装配**并如实记账；判断类的东西（红点、选中态、整图页签、占位文本）都在下表里列明依据。",
          "> 复核方式：看 `check_sheet.png` / `check_1..N_side.png`；要改就直接改 `specs.json`（它就是 build_lh 的输入）后重跑 `build_lh.py` + `render_check.py`。", ""]
    for fn, ds, gs, pxs, cvs, lsts, lnotes, tidys, junks in decs:
        dl += ["## %s" % fn, ""]
        pf = [d for d in ds if d["kind"] == "prefab"]
        bt = [d for d in ds if d["kind"] == "button"]
        if pf:
            dl += ["**prefab 实例（%d）**" % len(pf), "", "| 节点 | prefab | 触发 | 吸收的层 | overrides |", "|---|---|---|---|---|"]
            for d in pf:
                dl.append("| %s | `%s` | %s | %s | %s |" % (d["node"], d["prefab"].split("/")[-1], d["rule"],
                                                         "、".join(str(x) for x in d["absorbed"])[:40], "；".join(d["overrides"])[:80]))
            dl.append("")
        if bt:
            dl += ["**Button（%d）**" % len(bt), "", "| 节点 | 皮肤 | stateNum | selected | label | Button.ts | Reddot.ts | 依据 / 备注 |", "|---|---|---|---|---|---|---|---|"]
            for d in bt:
                dl.append("| %s | %s | %s | %s | %s | %s | %s | %s |" % (d["node"], d["skin"], d["stateNum"], "是" if d["selected"] else "",
                                                                   d.get("label") or "", "是" if d["buttonTs"] else "", "是" if d["reddot"] else "",
                                                                   (d.get("how", "") + ("　**" + d["note"] + "**" if d.get("note") else ""))))
            dl.append("")
        if not pf and not bt:
            dl += ["（无自动装配决策）", ""]
        if lsts:
            dl += ["**List 区域（%d）**（`list_check.py` 会逐 List 做「只放 1 个 item / N 项静态铺开」模拟图：`list_NN_<name>.png` + `list_check.md`，由模型复核区域是否该成 List、item 是否收全）" % len(lsts), ""]
            dl += ["- %s" % x for x in lsts]
            dl += ["- %s" % x for x in lnotes]
            dl += [""]
        if gs:
            dl += ["**自动分组（%d）**（视觉上在一起的兄弟层收进 Box；可改 `specs.json` 或 `regroup.py` 重分组）" % len(gs), ""]
            dl += ["- %s" % g for g in gs]
            dl += [""]
        if pxs:
            dl += ["**像素层摆法校正（%d）**（`pixel:true` 层的 raw bbox 与设计稿预览不符：按切图自然尺寸贴靠后与 preview 像素比对明显更像，已改）" % len(pxs), ""]
            dl += ["- %s" % x for x in pxs]
            dl += [""]
        if cvs:
            dl += ["**preview 裁切占位（%d）**（`--cover-missing` 兜底：这些位图工程 atlas 和素材目录都没有，从整板 preview 裁出**只为视觉对照**；图里烤进了文字/头像/按钮，不可直接上线，需美术补切图后重跑替换）" % len(cvs), ""]
            dl += ["- %s" % x for x in cvs]
            dl += [""]
    tidys_any = any(d[7] for d in decs)
    if tidys_any:
        dl += ["## 层级整理（脚本自动，v1.6.13；只动结构、不改名）", "",
               "> 单孩子纯 Box 组不单独成组（孩子提级、坐标已加组偏移）；空 Box 删除；Root 唯一纯 Box 外壳拆掉。", ""]
        for fn3, ds3, gs3, pxs3, cvs3, lsts3, lnotes3, tidyl, _jk in decs:
            if tidyl:
                dl.append("- `%s`: %s" % (fn3, "；".join(tidyl)[:1600]))
        dl.append("")
    junk_any = any(j for *_, j in decs)
    if junk_any:
        dl += ["## 待语义命名（脚本不猜名字；交模型）", "",
               "> 下列节点名仍是占位名（类型兜底 `txt`/`btn`、数字后缀 `txt_3`/`txt_898985`、原始层号 `box_284`/`grp_273`、哈希、动态 id `i215`）。",
               "> 做法：`python scripts/regroup.py outline --specs specs.json --out outline.md` 看结构 → 写 `regroup_plan.json`（`rename{target,name,in}` 等）→ `python scripts/regroup.py apply --specs specs.json --plan regroup_plan.json` → 重跑 `build_lh.py`。",
               "> `itemRender` 是模板保留名，不要改。", ""]
        for fn4, ds4, gs4, pxs4, cvs4, lsts4, lnotes4, tidyl, junks in decs:
            if junks:
                dl.append("- `%s`（%d 个）: %s%s" % (fn4, len(junks), "；".join(junks[:90]), " …" if len(junks) > 90 else ""))
        dl.append("")
    if ren_all:
        dl += ["## 节点名 ASCII 化（脚本自动，占位名，建议模型改成贴切的英文语义名后重跑 build）", "",
               "> 规则：组件名只保留 `[A-Za-z0-9_]`，中文/全角符号去掉后若为空或以数字开头，用类型兜底前缀（txt/box/img/btn/list/node）；同级重名加 `_2`。`text` 属性仍是设计稿原文，只是 `name` 不动中文。", ""]
        for fn2, rs in ren_all:
            dl.append("- `%s`: %s" % (fn2, "、".join("`%s`→`%s`" % (a, b) for a, b in rs)[:900]))
        dl.append("")
    open(dec_path, "w", encoding="utf-8").write("\n".join(dl) + "\n")
    print("decisions:", dec_path)


def write_missing_md(out_path, mdp, missing, search, ctx):
    """输出 specs.missing.md，返回 (both_missing, agg)。"""
    # 缺失清单可读版
    from collections import Counter
    agg, ex = Counter(), {}
    for s in missing:
        k = (s["name"], s.get("w", 0), s.get("h", 0), s.get("type", ""), bool(s.get("pixel")))
        agg[k] += 1
        ex.setdefault(k, s)
    src_note = ("素材搜索目录 `%s`" % "`、`".join(search.dirs)) if search is not None else "未提供素材搜索目录（--asset-search）"

    def key_of(s):
        return (s["name"], s.get("w", 0), s.get("h", 0), s.get("type", ""), bool(s.get("pixel")))

    lines = ["# atlas 里找不到的图层", "",
             "- **缺素材/位图**: 设计稿里整张的位图（PS 位图层 `pixel:true`，或 >=100x100 的中文/默认名大图），需要美术出图或从设计稿切片",
             "- **疑似漏切图**: 名字符合工程规范前缀（img_/btn_/bg_/...）但 atlas 没有，优先找现有相近切图或补切",
             "- **整屏拼合位图 / 拼合截图位图**: 设计稿把整屏（720x1280）或整块界面直接导出成一张位图，文字/头像等运行时内容都烤进图里，不是能复用的切图；实现应按组件拼装，但新版底图/资源有没有单独切出需向美术确认",
             "- **预制体占位**: 位于工程公共预制体内（如 `顶部` = `pages/home/HomeHeadResourceView.lh`）或是预制体截图占位（如 `组 29` = `pages/common/IconItem.lh`），现有实现用预制体生成，不算缺切图",
             "- **动态/预制体**: 道具/头像 id（`i340051`、`head_i1000_1`）等运行时取图，或动态内容，不生成",
             "- **动态/非规范 / 空图层 / 空容器**: 矢量形状、0x0 空层、空容器等，忽略",
             "- **素材库**列: ✅ = 已从%s 找到（`--copy-found` 时已自动拷入工程 `assets/%s` 并生成 Image）；❌ = 工程 atlas 和素材目录都没有" % (src_note, ctx.found_dir),
             "- 缺图清单只提醒上面 **缺素材/位图**、**疑似漏切图** 与 **整屏/拼合截图位图**（且两边都没有的）；其余占位/动态层列在下方「不算缺图」里备查", ""]
    # 两边都找不到 & 属于需处理类别的：给用户醒目提醒
    both_missing = [s for s in missing if not s.get("found") and not s.get("covered") and classify_missing(s) in ACTIONABLE]
    ph_item = [s for s in missing if classify_missing(s) not in ACTIONABLE]
    if both_missing:
        cut_names = sorted({norm_display_name(s["name"]) for s in both_missing if classify_missing(s) not in CONFIRM_ONLY})
        cmb = [s for s in both_missing if classify_missing(s) in CONFIRM_ONLY]
        cmb_names = sorted({norm_display_name(s["name"]) for s in cmb})
        lines += ["## ⚠️ 工程 atlas 和素材搜索目录都没有：需向美术要图/确认（%d 层 / %d 个名字）" % (len(both_missing), len(set(cut_names) | set(cmb_names))), ""]
        if search is None:
            lines += ["> 本次未提供素材搜索路径，只检查了工程 atlas；配好 `asset_search` 后重跑可确认美术资源里是否已有。", ""]
        if cut_names:
            lines += ["**① 缺图，要美术补切图**（%d 个）:" % len(cut_names), ""]
            lines += ["- `%s`" % n for n in cut_names] + [""]
        if cmb_names:
            lines += ["**② 设计稿给的是整屏/拼合截图位图，不是切图，需向美术确认底图**（%d 层 / %d 个名字）:" % (len(cmb), len(cmb_names)), ""]
            lines += ["- `%s`" % n for n in cmb_names] + ["", "> 这些位图里已烤进文字/头像/按钮，代码不能直接用；生成时已跳过，界面由组件/预制体拼装。若新版整屏底图美术有单独切图，请补到 atlas 或素材目录后重跑。", ""]
    rej_all = [s for s in missing if s.get("rejected")]
    if rej_all:
        agg_rej, seen_r = [], set()
        for s in rej_all:
            k = (norm_display_name(s["name"]), s.get("w", 0), s.get("h", 0), tuple(s["rejected"]))
            if k not in seen_r:
                seen_r.add(k)
                agg_rej.append(k)
        lines += ["## ℹ️ 素材目录有同名图但尺寸/比例对不上，已拒绝（疑似误配，%d 层 / %d 种）" % (len(rej_all), len(agg_rej)), "",
                  "> 素材搜索按图层名找图，同名但尺寸差太多的（如 720×1279 背景层配到 4568×2591 的拼图）视为误配，不导入、不生成 Image；清单里仍按缺图算。", ""]
        for nm, w_, h_, rj in agg_rej[:20]:
            lines += ["- `%s` (%sx%s)：%s" % (nm, w_, h_, "；".join(rj))]
        lines += [""]
    covered_all = [s for s in missing if s.get("covered")]
    if covered_all:
        cov_names = sorted({norm_display_name(s["name"]) for s in covered_all})
        lines += ["## ⚠️ 已用 preview 裁切兜底（%d 层 / %d 个名字）：占位图，不是切图" % (len(covered_all), len(cov_names)), "",
                  "> `--cover-missing` 把下列缺失位图从设计稿整板预览图里裁出来存到 `assets/%s/_pv/` 并生成 Image，**只为视觉对照/占位**：裁出来的是设计稿最终画面（文字/头像/按钮都烤进图里），不能直接上线，仍需美术补切图后重跑替换。" % ctx.found_dir, ""]
        lines += ["- `%s` (%sx%s) -> `%s`" % (norm_display_name(s["name"]), s.get("w", 0), s.get("h", 0), s["covered"]) for s in covered_all] + [""]
    if search is not None and any(s.get("found") for s in missing):
        lines += ["## ℹ️ 素材目录里有、但没有导入工程（%d 层）" % sum(1 for s in missing if s.get("found")), ""]
        lines += ["- `%s` -> `%s`" % (s["name"], s["found"]) for s in missing if s.get("found")][:60] + [""]
    if ph_item:
        c2 = Counter(classify_missing(s) for s in ph_item)
        lines += ["## 不算缺图：预制体占位 / 动态数据 / 形状占位（%d 层，已排除在提醒外）" % len(ph_item), ""]
        for k in sorted(c2, key=lambda z: MISSING_ORDER.get(z, 9)):
            exs = []
            for s in ph_item:
                if classify_missing(s) == k and norm_display_name(s["name"]) not in exs:
                    exs.append(norm_display_name(s["name"]))
            lines += ["- **%s**（%d 层）: %s" % (k, c2[k], "、".join("`%s`" % e for e in exs[:12]) + (" …" if len(exs) > 12 else ""))]
        lines += [""]
    lines += ["## 明细", "", "| 图层名 | 尺寸 | 类型 | 次数 | 画板 | 父级 | 判定 | 素材库 |", "|---|---|---|---|---|---|---|---|"]
    for key in sorted(agg, key=lambda x: (MISSING_ORDER.get(classify_missing(ex[x]), 9), -agg[x], str(x[0]))):
        nm, w, h, t, px = key
        it = ex[key]
        kind = classify_missing(it)
        lines.append("| %s | %sx%s | %s%s | %d | %s | %s | %s | %s |" % (
            norm_display_name(nm), w, h, t, "·位图" if px else "", agg[key], it.get("artboard", ""), it.get("parent") or "-",
            kind + ("（已 preview 兜底）" if it.get("covered") else ""),
            ("✅ " + it["found"]) if it.get("found") else "❌ 无"))
    with open(mdp, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    return both_missing, agg


def print_missing_report(both_missing, missing, search, ctx, agg, out_path, mp, total, out):
    """控制台提醒与统计汇总。"""
    # 控制台提醒：两边都找不到 & 需处理的图片名（去重）
    if both_missing:
        names = []
        for s in both_missing:
            n = norm_display_name(s["name"])
            if n not in names:
                names.append(n)
        print("\n!! 提醒：以下 %d 个图层名在工程 atlas%s 都找不到，需要向美术补图/确认：" % (
            len(names), " 和素材目录 %s" % os.path.basename(search.dirs[0]) if search is not None else ""))
        for i in range(0, len(names), 6):
            print("   " + "  ".join(names[i:i + 6]))
        conf = [n for n in names if any(n == norm_display_name(s["name"]) and classify_missing(s) in CONFIRM_ONLY for s in both_missing)]
        if conf:
            print("   （其中 %d 个是设计稿导出的整屏/拼合截图位图，不是切图，向美术确认底图即可：%s）" % (len(conf), "、".join(conf)))

    print("\nTOTAL artboards=%d img=%d label=%d(折行%d) box=%d list=%d button=%d prefab=%d grid=%d group=%d pxfit=%d cover=%d fuzzy=%d found=%d alias=%d color=%d skip=%d" % (
        len(out), total["image"], total["label"], total["wrap"], total["box"], total["list"], total["button"], total["prefab"], total["grid"], total["groups"], total["pxfit"], total["cover"], total["fuzzy"],
        total["found"], total["alias"], total["colors"], total["skip"]))
    rej_all2 = [s for s in missing if s.get("rejected")]
    if rej_all2:
        print("!! 素材目录有 %d 层同名图尺寸/比例对不上已拒绝（疑似误配，未导入）：%s" % (
            len(rej_all2), "、".join("%s(%sx%s)" % (norm_display_name(s["name"]), s.get("w", 0), s.get("h", 0)) for s in rej_all2[:6])))
    cats = Counter(classify_missing(s) for s in missing)
    print("specs:", out_path)
    extra = "  " + " ".join("%s=%d" % (k, cats[k]) for k in sorted(cats, key=lambda z: (MISSING_ORDER.get(z, 9), -cats[z]))) if missing else ""
    print("missing:", mp, "(%d 层 / %d 种)%s" % (len(missing), len(agg), extra))


def main():
    args = parse_args()
    setup_config(args)
    raw, out_path, raw_dir, ctx, search = build_context(args)
    arts = raw["artboards"]
    vnames = check_view_names(arts, args)

    out, missing, decs, ren_all = [], [], [], []
    stats_all = []
    total = {"image": 0, "label": 0, "box": 0, "list": 0, "button": 0, "prefab": 0, "skip": 0, "fuzzy": 0, "grid": 0, "wrap": 0, "found": 0, "alias": 0, "colors": 0, "groups": 0, "pxfit": 0, "cover": 0}
    for i, (a, vn) in enumerate(zip(arts, vnames)):
        node_list = raw["nodes"].get(a["name"])
        if node_list is None:
            print("!! no nodes for artboard %r" % a["name"])
            continue
        unit, stats, renames = build_unit(a, vn, i, node_list, args, ctx)
        out.append(unit)
        stats_all.append(stats)
        if renames:
            stats["renames"] = renames
            ren_all.append((vn + args.suffix + ".lh", renames))
        decs.append((unit["file"], stats.get("decisions") or [], stats.get("groups") or [], stats.get("pxfit") or [], stats.get("coverlog") or [],
                     stats.get("lists") or [], stats.get("list_notes") or [], stats.get("tidy") or [], stats.get("junk") or []))
        for k in ("image", "label", "box", "list", "button", "prefab", "grid", "fuzzy", "wrap", "found", "alias", "colors"):
            total[k] += len(stats[k]) if k in ("fuzzy", "found", "alias", "colors", "prefab") else stats[k]
        total["skip"] += len(stats["skip"])
        total["groups"] += len(stats.get("groups") or [])
        total["pxfit"] += len(stats.get("pxfit") or [])
        total["cover"] += len(stats.get("covered") or [])
        for s in stats["skip"] + list(stats.get("covered") or []):
            s2 = dict(s)
            s2.update({"artboard": a["name"], "file": unit["file"]})
            missing.append(s2)
        if stats.get("outside"):
            print("    (丢弃画板外残留编组 %d 个: %s)" % (len(stats["outside"]), "、".join(stats["outside"])[:60]))
        for ln in (stats.get("list_notes") or []):
            print("    List 记账: %s" % ln)
        print("[%d] %-16s -> %-24s img=%2d lbl=%2d(折行%d) box=%2d list=%d grid=%d fuzzy=%d found=%d alias=%d color=%d skip=%2d  %s" % (
            i + 1, a["name"], unit["file"], stats["image"], stats["label"], stats["wrap"], stats["box"], stats["list"],
            stats["grid"], len(stats["fuzzy"]), len(stats["found"]), len(stats["alias"]), len(stats["colors"]),
            len(stats["skip"]), ("grp=%d  " % len(stats.get("groups") or []) if stats.get("groups") else "") + ("pxfit=%d  " % len(stats.get("pxfit") or []) if stats.get("pxfit") else "") + ("cover=%d  " % len(stats.get("coverlog") or []) if stats.get("coverlog") else "") + ("待命名%d  " % len(stats.get("junk") or []) if stats.get("junk") else "") + "; ".join(stats["lists"])[:60]))

    # v1.6.21：同屏 + 跨屏 item 模板共用（全部画板建完再统一登记：先登记者为准，后来者 _alias 引用）
    if out and not getattr(args, "no_item_reuse", False):
        plan_item_reuse(out, stats_all)
        for unit, st in zip(out, stats_all):
            for d in st.get("decisions") or []:
                if d.get("rule", "").startswith("item_alias"):
                    print("  [reuse] %s  %s -> %s（itemRender 结构一致，共用模板）" % (unit["file"], d["node"], d["prefab"]))
        total["prefab"] = sum(len(st.get("prefab") or []) for st in stats_all)

    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    write_decisions(out_path, decs, ren_all)
    mp = os.path.splitext(out_path)[0] + ".missing.json"
    json.dump(missing, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    mdp = os.path.splitext(out_path)[0] + ".missing.md"
    both_missing, agg = write_missing_md(out_path, mdp, missing, search, ctx)
    print_missing_report(both_missing, missing, search, ctx, agg, out_path, mp, total, out)


if __name__ == "__main__":
    main()
