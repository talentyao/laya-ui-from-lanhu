# -*- coding: utf-8 -*-
"""规则加载与全局配置状态（唯一可变配置源；--rules 覆盖时由 to_specs.main 写回本模块）。"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
from common import default_project as _default_project


HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)


DEFAULT_PROJECT = _default_project()

ITEM_LIST_COMP = [{"_$type": "8880cee8-37d5-453a-97d6-63294b3faec4",
                   "scriptPath": "../src/script/ItemListRenderHandler.ts"}]
# 工程脚本组件（与已实现 .lh 里的 scriptPath / uuid 一致）
BUTTON_SCRIPT = {"_$type": "6efc0bff-dcfd-4946-a4a3-4514bedd16e8", "scriptPath": "../src/script/Button.ts"}
REDDOT_SCRIPT = {"_$type": "dab216fb-3ecf-492b-ad7c-6a08b016aec2", "scriptPath": "../src/script/prefab/Reddot.ts", "text": ""}
def load_asset_rules(rules_dir):
    """确定性素材/几何参数（rules/asset_rules.json）；缺省通用值，不含业务语义名。
    项目专属目录顺序/前缀/阈值都走配置，模型可改规则文件而不动脚本。"""
    d = {"atlas_order": ["common"],
         "missing_prefix": r"^(img_|btn_|bg_|icon_|title_|progress_|mg_|pic_|tab_|bar_|mask_|frame_|box_|txt_|lab_)",
         "asset_search_pref": [], "icon_exclude_prefix": [], "surface_max_frac": 0.15}
    p = os.path.join(rules_dir, "asset_rules.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                d.update(json.load(f))
        except Exception:
            pass
    return d


ASSET_RULES = load_asset_rules(os.path.join(SKILL_DIR, "rules"))
ATLAS_ORDER = ASSET_RULES["atlas_order"]
SURFACE_MAX_FRAC = float(ASSET_RULES["surface_max_frac"])
BG_RULES = {}          # 由项目 rules/bg_rules.json 提供（可选）
MISSING_PREFIX = re.compile(ASSET_RULES["missing_prefix"])
# 设计稿里 PS 位图层的默认名（中文名/未标题/纯色块/形状等），不在 atlas 里通常是「素材还没出」
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
DEFAULT_NAME_RE = re.compile(r"^(图层|未标题|纯色|形状|椭圆|矩形|路径|编组|组|Rectangle|Ellipse|Layer)")
SOLID_RE = re.compile(r"^纯色[：:]\s*#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
# 需要向用户/美术提醒的缺失类别（其余是预制体/动态数据/矢量形状等占位，不当作缺切图）
# 整屏拼合位图 / 拼合截图位图：设计稿把整屏或整块界面直接导出成一张位图（文字/头像都烤进图里），不是能复用的切图，
# 但底图新版有没有单独出需要向美术确认，所以也列入提醒，单独归为「需确认」。
ACTIONABLE = ("缺素材/位图", "疑似漏切图", "整屏拼合位图", "拼合截图位图")
CONFIRM_ONLY = ("整屏拼合位图", "拼合截图位图")
MISSING_ORDER = {"缺素材/位图": 0, "疑似漏切图": 1, "整屏拼合位图": 2, "拼合截图位图": 3, "预制体占位": 4, "动态/预制体": 5, "动态/非规范": 6, "空图层": 7, "空容器": 8}


def load_alias(rules_dir):
    """乱名/占位层 -> 工程已有切图/预制体/动态资源的对应表（rules/name_alias.json）。"""
    p = os.path.join(rules_dir, "name_alias.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            d.setdefault("by_name_size", [])
            d.setdefault("prefab_containers", [])
            d.setdefault("dynamic", [])
            d.setdefault("composite_bitmaps", [])
            d.setdefault("prefab_parts", [])
            return d
        except Exception:
            pass
    return {"by_name_size": [], "prefab_containers": [], "dynamic": [], "composite_bitmaps": [], "prefab_parts": []}


ALIAS_CFG = load_alias(os.path.join(SKILL_DIR, "rules"))


def load_prefab_rules(rules_dir):
    """公共 prefab 装配规则：设计稿里出现的公共 prefab 截图/散件 -> 工程 prefab 路径（rules/prefab_rules.json）。"""
    p = os.path.join(rules_dir, "prefab_rules.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            d.setdefault("bind", [])
            d.setdefault("list_items", [])
            d.setdefault("scripts", {})
            d.setdefault("progress", {})
            d.setdefault("buttons", [])
            d.setdefault("star_row", {})
            d.setdefault("cost", {})
            d.setdefault("icon_item", {})
            return d
        except Exception:
            pass
    return {"bind": [], "list_items": [], "scripts": {}, "progress": {}, "buttons": [], "star_row": {}, "cost": {}, "icon_item": {}}


PREFAB_CFG = load_prefab_rules(os.path.join(SKILL_DIR, "rules"))


def _name_eq(a, b):
    a, b = str(a or "").strip(), str(b or "").strip()
    if not a or not b:
        return False
    from ts_names import clean_name  # 延迟导入，避免与 ts_names 循环依赖
    return a == b or clean_name(a) == clean_name(b)


def alias_lookup(nm, w, h, tol=3):
    """按「图层名 + 尺寸」找已知别名（只认尺寸也对得上的，避免同名不同图误配）。"""
    for r in ALIAS_CFG.get("by_name_size", []):
        if _name_eq(nm, r.get("name")) and abs((w or 0) - r.get("w", -99)) <= tol and abs((h or 0) - r.get("h", -99)) <= tol:
            return r
    return None


def classify_missing(item, cfg=None):
    """缺失图层分类。

    需处理(要提醒用户/美术): 缺素材/位图 | 疑似漏切图
    不用处理(占位/运行时生成): 预制体占位 | 动态/预制体 | 动态/非规范 | 空图层 | 空容器
    """
    cfg = cfg if cfg is not None else ALIAS_CFG
    nm = str(item.get("name") or "")
    t = item.get("type") or ""
    w, h = item.get("w", 0) or 0, item.get("h", 0) or 0
    if t == "emptyContainer":
        return "空容器"
    if w <= 0 or h <= 0:
        return "空图层"
    # 0) 设计稿导出的拼合截图：整屏（>=700x1200）的位图，或 rules/name_alias.json composite_bitmaps 里登记过的区块截图
    for cb in cfg.get("composite_bitmaps", []):
        if _name_eq(nm, cb.get("name")) and abs(w - cb.get("w", -99)) <= 3 and abs(h - cb.get("h", -99)) <= 3:
            return cb.get("kind") or "拼合截图位图"
    # 整屏（>=700x1200）的默认名位图 = 设计稿导出的整屏拼合截图；名字带工程规范前缀（img_/bg_/...）的仍按缺切图处理，不降级
    if (item.get("pixel") or t in ("unknown", "image")) and w >= 700 and h >= 1200 and not MISSING_PREFIX.match(nm):
        return "整屏拼合位图"
    # 1) 公共预制体容器本身，或它的子节点（如 顶部 = HomeHeadResourceView）
    for pc in cfg.get("prefab_containers", []):
        if _name_eq(nm, pc.get("name")) and abs(w - pc.get("w", -99)) <= 3 and abs(h - pc.get("h", -99)) <= 3:
            return "预制体占位"
        if item.get("parent") and _name_eq(item.get("parent"), pc.get("name")) \
                and abs((item.get("parent_w") or 0) - pc.get("w", -99)) <= 3 and abs((item.get("parent_h") or 0) - pc.get("h", -99)) <= 3:
            return "预制体占位"
        for a in item.get("anc") or []:
            if isinstance(a, list) and len(a) >= 3 and _name_eq(a[0], pc.get("name")) \
                    and abs((a[1] or 0) - pc.get("w", -99)) <= 3 and abs((a[2] or 0) - pc.get("h", -99)) <= 3:
                return "预制体占位"
    # 1b) 顶部资源条的散件子层：有的设计稿把它们平铺在顶层、没有「顶部」父容器（如 限时活动 里的 元宝资源/铜钱资源/微信关闭）
    for pp in cfg.get("prefab_parts", []):
        if _name_eq(nm, pp.get("name")) and abs(h - pp.get("h", -99)) <= pp.get("tol", 3):
            return "预制体占位"
    # 2) 动态 id 命名的节点（道具图标 iNNNN、头像 head_iNN）
    flat = nm.replace(" ", "")
    for dy in cfg.get("dynamic", []):
        if re.search(dy.get("pattern", "^$"), flat):
            return "动态/预制体"
    if item.get("pixel"):
        return "缺素材/位图"
    if t in ("unknown", "shape", "image"):
        if w >= 100 and h >= 100 and not MISSING_PREFIX.match(nm) and (CJK_RE.search(nm) or DEFAULT_NAME_RE.match(nm)):
            return "缺素材/位图"
        if MISSING_PREFIX.match(nm):
            return "疑似漏切图"
    return "动态/非规范"


def norm_display_name(nm):
    """图层 919 -> 图层 919（清单里把 clean_name 的占位下划线在中文默认名后还原成空格，便于对照设计稿）。"""
    nm = str(nm or "")
    return re.sub(r"^(图层|未标题|纯色：|组)_+", lambda m: m.group(1) + " ", nm)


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


AUTO_GROUP = True         # main 里 --no-group 可关
AUTO_NODE_IDS = set()     # auto_group 造出来的 Box 组（按 id 记）：跨层级识别「散装托盘」用
