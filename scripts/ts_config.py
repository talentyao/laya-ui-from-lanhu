# -*- coding: utf-8 -*-
"""规则加载与全局配置状态（唯一可变配置源）。

确定性/项目规则全部在 <skill>/rules/*.json，按 --rules <dir> 目录整体可覆盖（同名文件浅合并覆盖内置规则）；
脚本只保留算法与通用兜底，不再写死项目 UUID / 脚本路径 / 正则 / 阈值 / 文案类别。
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
DEFAULT_RULES_DIR = os.path.join(SKILL_DIR, "rules")
from common import default_project as _default_project

DEFAULT_PROJECT = _default_project()

_RX = {}


def rx(pattern, flags=0):
    """按 pattern+flags 缓存编译正则（规则热替换后 pattern 变了会重新编译）。"""
    key = (pattern, flags)
    if key not in _RX:
        _RX[key] = re.compile(pattern, flags)
    return _RX[key]


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _merged(rules_dir, name):
    """内置 <skill>/rules/<name> 打底，再用 rules_dir/<name> 顶层键覆盖（部分覆盖也能用）。"""
    base = _read_json(os.path.join(DEFAULT_RULES_DIR, name)) or {}
    if rules_dir and os.path.abspath(rules_dir) != os.path.abspath(DEFAULT_RULES_DIR):
        over = _read_json(os.path.join(rules_dir, name))
        if over:
            base = dict(base)
            base.update(over)
    return base


def load_asset_rules(rules_dir):
    """确定性素材参数（rules/asset_rules.json）：目录顺序/前缀/阈值/默认目录。"""
    d = _merged(rules_dir, "asset_rules.json")
    d.setdefault("atlas_order", [])
    d.setdefault("missing_prefix", "^$")
    d.setdefault("asset_search_pref", [])
    d.setdefault("icon_exclude_prefix", [])
    d.setdefault("surface_max_frac", 0.15)
    d.setdefault("atlas_rank_fallback", 99)
    d.setdefault("search_rank_fallback", 99)
    d.setdefault("search_exts", [".png", ".jpg", ".jpeg", ".webp"])
    d.setdefault("default_raw", "lanhu_raw")
    d.setdefault("default_found_dir", "atlas/_found")
    d.setdefault("cover_pv_dir", "_pv")
    d.setdefault("cover_pv_prefix", "_pv_")
    d.setdefault("facts_skip_dirs", [])
    d.setdefault("meta_scan_skip_dirs", [])
    return d


def load_alias(rules_dir):
    """乱名/占位层 -> 工程已有切图/预制体/动态资源的对应表（rules/name_alias.json）。"""
    d = _merged(rules_dir, "name_alias.json")
    for k in ("by_name_size", "prefab_containers", "dynamic", "composite_bitmaps", "prefab_parts"):
        d.setdefault(k, [])
    return d


def load_prefab_rules(rules_dir):
    """公共 prefab 装配规则（rules/prefab_rules.json）。"""
    d = _merged(rules_dir, "prefab_rules.json")
    for k, v in (("bind", []), ("list_items", []), ("scripts", {}), ("progress", {}),
                 ("buttons", []), ("star_row", {}), ("cost", {}), ("icon_item", {})):
        d.setdefault(k, v)
    return d


def load_script_rules(rules_dir):
    """工程脚本组件定义（rules/scripts.json）：List.itemTemplate 脚本 / Button.ts / Reddot.ts。"""
    d = _merged(rules_dir, "scripts.json")
    d.setdefault("item_list_comp", [])
    d.setdefault("button_script", {})
    d.setdefault("reddot_script", {})
    d.setdefault("fact_script_patterns", {})
    d.setdefault("scan_patterns", {})
    return d


def load_classify_rules(rules_dir):
    """缺失图层分类规则（rules/classify.json）：类别文案/顺序/阈值/名字正则。"""
    d = _merged(rules_dir, "classify.json")
    d.setdefault("patterns", {})
    d.setdefault("categories", {})
    d.setdefault("thresholds", {})
    return d


def load_naming_rules(rules_dir):
    """命名规则（rules/naming.json）：切图名清理/ASCII 化/占位名/保留名/格式。"""
    return _merged(rules_dir, "naming.json")


def load_geometry_rules(rules_dir):
    """几何阈值（rules/geometry.json）。"""
    return _merged(rules_dir, "geometry.json")


def load_styles_rules(rules_dir):
    """默认控件样式（rules/styles.json）。"""
    return _merged(rules_dir, "styles.json")


def load_render_rules(rules_dir):
    """离线渲染参数（rules/render.json）。"""
    return _merged(rules_dir, "render.json")


def load_lanhu_rules(rules_dir):
    """蓝湖取数参数（rules/lanhu.json）：平台地址/登录态/画板组识别阈值/命名格式。"""
    d = _merged(rules_dir, "lanhu.json")
    d.setdefault("detect", {})
    d.setdefault("naming", {})
    return d


def load_rules(rules_dir):
    g = {}
    p = os.path.join(rules_dir, "grid_db.json")
    if os.path.exists(p):
        g = json.load(open(p, encoding="utf-8"))
    bg = {}
    p = os.path.join(rules_dir, "bg_rules.json")
    if os.path.exists(p):
        bg = json.load(open(p, encoding="utf-8"))
    return g, bg


# ---- 全局只读规则状态：apply_rules() 统一赋值（初始用内置 rules/；to_specs --rules 重载） ----
ASSET_RULES, ATLAS_ORDER, SURFACE_MAX_FRAC, MISSING_PREFIX, ALIAS_CFG, PREFAB_CFG = {}, [], 0.15, None, {}, {}
SCRIPT_RULES, ITEM_LIST_COMP, BUTTON_SCRIPT, REDDOT_SCRIPT = {}, [], {}, {}
CLASSIFY, MISS_CAT, ACTIONABLE, CONFIRM_ONLY, MISSING_ORDER = {}, {}, (), (), {}
CJK_RE = DEFAULT_NAME_RE = SOLID_RE = DISPLAY_NAME_RE = None
NAMING, GEOM, STYLES, RENDER, LANHU = {}, {}, {}, {}, {}
CANVAS_W, CANVAS_H = 0.0, 0.0
BG_RULES = {}          # 由项目 rules/bg_rules.json 提供（可选）
AUTO_GROUP = True      # main 里 --no-group 可关
AUTO_NODE_IDS = set()  # auto_group 造出来的 Box 组（按 id 记）：跨层级识别「散装托盘」用


def apply_rules(rules_dir):
    """从 rules_dir 重新加载全部规则到全局（内置 rules/ 打底 + 自定义覆盖）。"""
    global ASSET_RULES, ATLAS_ORDER, SURFACE_MAX_FRAC, MISSING_PREFIX, ALIAS_CFG, PREFAB_CFG
    global SCRIPT_RULES, ITEM_LIST_COMP, BUTTON_SCRIPT, REDDOT_SCRIPT
    global CLASSIFY, MISS_CAT, ACTIONABLE, CONFIRM_ONLY, MISSING_ORDER
    global CJK_RE, DEFAULT_NAME_RE, SOLID_RE, DISPLAY_NAME_RE
    global NAMING, GEOM, STYLES, RENDER, LANHU, CANVAS_W, CANVAS_H
    rd = rules_dir or DEFAULT_RULES_DIR
    ASSET_RULES = load_asset_rules(rd)
    ATLAS_ORDER = ASSET_RULES["atlas_order"]
    SURFACE_MAX_FRAC = float(ASSET_RULES["surface_max_frac"])
    MISSING_PREFIX = rx(ASSET_RULES["missing_prefix"])
    ALIAS_CFG = load_alias(rd)
    PREFAB_CFG = load_prefab_rules(rd)
    SCRIPT_RULES = load_script_rules(rd)
    ITEM_LIST_COMP = SCRIPT_RULES["item_list_comp"]
    BUTTON_SCRIPT = SCRIPT_RULES["button_script"]
    REDDOT_SCRIPT = SCRIPT_RULES["reddot_script"]
    CLASSIFY = load_classify_rules(rd)
    pat = CLASSIFY["patterns"]
    CJK_RE = rx(pat.get("cjk") or r"[\u4e00-\u9fff]")
    DEFAULT_NAME_RE = rx(pat.get("default_name") or r"^$")
    SOLID_RE = rx(pat.get("solid") or r"^$")
    DISPLAY_NAME_RE = rx(pat.get("display_underscore") or r"^$")
    MISS_CAT = CLASSIFY["categories"]
    ACTIONABLE = tuple(MISS_CAT["actionable"])
    CONFIRM_ONLY = tuple(MISS_CAT["confirm_only"])
    MISSING_ORDER = dict(MISS_CAT["order"])
    NAMING = load_naming_rules(rd)
    GEOM = load_geometry_rules(rd)
    STYLES = load_styles_rules(rd)
    RENDER = load_render_rules(rd)
    LANHU = load_lanhu_rules(rd)
    cw, ch = GEOM["canvas"]["w"], GEOM["canvas"]["h"]
    CANVAS_W = int(cw) if float(cw).is_integer() else float(cw)
    CANVAS_H = int(ch) if float(ch).is_integer() else float(ch)


apply_rules(DEFAULT_RULES_DIR)


def _name_eq(a, b):
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    from ts_names import clean_name  # 延迟导入，避免与 ts_names 循环依赖
    return a == b or clean_name(a) == clean_name(b)


def alias_lookup(nm, w, h, tol=None):
    """按「图层名 + 尺寸」找已知别名（只认尺寸也对得上的，避免同名不同图误配）。"""
    if tol is None:
        tol = GEOM["alias_tol"]
    for r in ALIAS_CFG.get("by_name_size", []):
        if _name_eq(nm, r.get("name")) and abs((w or 0) - r.get("w", -99)) <= tol and abs((h or 0) - r.get("h", -99)) <= tol:
            return r
    return None


def classify_missing(item, cfg=None):
    """缺失图层分类（类别文案/顺序/阈值见 rules/classify.json）。

    需处理(要提醒用户/美术): 缺素材/位图 | 疑似漏切图 | 整屏拼合位图 | 拼合截图位图
    不用处理(占位/运行时生成): 预制体占位 | 动态/预制体 | 动态/非规范 | 空图层 | 空容器
    """
    cfg = cfg if cfg is not None else ALIAS_CFG
    cat, thr = MISS_CAT, CLASSIFY["thresholds"]
    tol = thr["size_tol"]
    nm = str(item.get("name") or "")
    t = item.get("type") or ""
    w, h = item.get("w", 0) or 0, item.get("h", 0) or 0
    if t == "emptyContainer":
        return cat["empty_container"]
    if w <= 0 or h <= 0:
        return cat["empty_layer"]
    # 0) 设计稿导出的拼合截图：整屏的位图，或 rules/name_alias.json composite_bitmaps 里登记过的区块截图
    for cb in cfg.get("composite_bitmaps", []):
        if _name_eq(nm, cb.get("name")) and abs(w - cb.get("w", -99)) <= tol and abs(h - cb.get("h", -99)) <= tol:
            return cb.get("kind") or cat["composite_bitmap"]
    # 整屏的默认名位图 = 设计稿导出的整屏拼合截图；名字带工程规范前缀的仍按缺切图处理，不降级
    if (item.get("pixel") or t in ("unknown", "image")) and w >= thr["screen_min_w"] and h >= thr["screen_min_h"] and not MISSING_PREFIX.match(nm):
        return cat["screen_bitmap"]
    # 1) 公共预制体容器本身，或它的子节点
    for pc in cfg.get("prefab_containers", []):
        if _name_eq(nm, pc.get("name")) and abs(w - pc.get("w", -99)) <= tol and abs(h - pc.get("h", -99)) <= tol:
            return cat["prefab_placeholder"]
        if item.get("parent") and _name_eq(item.get("parent"), pc.get("name")) \
                and abs((item.get("parent_w") or 0) - pc.get("w", -99)) <= tol and abs((item.get("parent_h") or 0) - pc.get("h", -99)) <= tol:
            return cat["prefab_placeholder"]
        for a in item.get("anc") or []:
            if isinstance(a, list) and len(a) >= 3 and _name_eq(a[0], pc.get("name")) \
                    and abs((a[1] or 0) - pc.get("w", -99)) <= tol and abs((a[2] or 0) - pc.get("h", -99)) <= tol:
                return cat["prefab_placeholder"]
    # 1b) 顶部资源条的散件子层：有的设计稿把它们平铺在顶层、没有「顶部」父容器
    for pp in cfg.get("prefab_parts", []):
        if _name_eq(nm, pp.get("name")) and abs(h - pp.get("h", -99)) <= pp.get("tol", tol):
            return cat["prefab_placeholder"]
    # 2) 动态 id 命名的节点（道具图标 iNNNN、头像 head_iNN）
    flat = nm.replace(" ", "")
    for dy in cfg.get("dynamic", []):
        if rx(dy.get("pattern", "^$")).search(flat):
            return cat["dynamic_prefab"]
    if item.get("pixel"):
        return cat["missing"]
    if t in ("unknown", "shape", "image"):
        if w >= thr["tile_min_w"] and h >= thr["tile_min_h"] and not MISSING_PREFIX.match(nm) and (CJK_RE.search(nm) or DEFAULT_NAME_RE.match(nm)):
            return cat["missing"]
        if MISSING_PREFIX.match(nm):
            return cat["suspected"]
    return cat["dynamic_nonstandard"]


def norm_display_name(nm):
    """图层 919 -> 图层 919（清单里把 clean_name 的占位下划线在中文默认名后还原成空格，便于对照设计稿）。"""
    nm = str(nm or "")
    return DISPLAY_NAME_RE.sub(lambda m: m.group(1) + CLASSIFY.get("display_sep", " "), nm)
