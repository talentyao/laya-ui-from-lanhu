# -*- coding: utf-8 -*-
"""raw-tree.json -> 流水线内部 specs 格式（Image/Label/Box/List 节点树 + 坐标 + 尺寸 + skin 路径）。

转换规则（与已验证的军团 13 屏流水线一致，并加入学习得到的改进）:
  1) 坐标: raw 节点是相对画板的绝对坐标; Image/Box/List 取左上角, Label 取 bbox 中心 + anchor 0.5;
     容器 Box 的尺寸/原点取「子节点递归 bbox」; 子节点坐标相对父
  2) 类型: text -> Label; container -> Box; image/unknown/shape -> 用清理后的名字查 atlas, 命中 -> Image, 否则记入缺失清单
  3) 顺序: Sketch 从上到下 -> Laya 从底到顶, children = raw 逆序
  4) 重复容器组 (兄弟 container 去数字后同名 >=2 且规则排列) -> List + itemRender(首行首列作模板)；
     嵌套同行（外层行 container 里还套着内层行 container）合并成一行一个 item；整层落在合并行 bbox 内的
     根层小层（名次徽章/名次数字/角标等行内动态内容）吸进该行 children（v1.6.9，运行时按行数据换图/文字）
  5) 命名: 清掉 " 拷贝 N" / "*NN%" / 多余空格; Label 名 = "txt_"+去空白文本; 同层重名 _2,_3
  6) 文本: fontSize = round(raw size), color 小写; align=center / valign=middle / fitContent=yes
  7) 切图名模糊归一化: img_mp_huang1 -> img_mp_huang, img_mp_lan缩放80 -> img_mp_lan,
     btn_zjm_zc选中 -> btn_zjm_zc, btn_com_huangs（缩放90） -> btn_com_huangs
     (只去「缩放/透明度/选中/改色」描述后缀或尾数字, 且必须 atlas 真有该文件)
  8) 九宫格: 图片优先拉伸到设计稿尺寸；切图被拉伸/压缩(尺寸 != 切图自然尺寸)且有 rules/grid_db.json 经验值或 .meta sizeGrid 时自动写 sizeGrid
  9) 缺失清单分三类: 缺素材/位图 (PS 位图层 pixels:true, 或 >=100x100 且中文/默认名的大图)、
     疑似漏切图 (规范前缀 img_/btn_/bg_... 却不在 atlas)、动态/非规范 (其余)
 10) 缺失图片搜索: --asset-search 指定美术资源目录(可多次/分号分隔，如 .../ui_export)。
     atlas 找不到时按名(精确->模糊)去素材目录里找；--copy-found 时把命中的图片拷到
     <project>/assets/<found-dir>（默认 atlas/<UI导出目录名>，与 pages/<UI导出目录名> 同名）并直接生成 Image

用法:
  python to_specs.py --raw <dir或raw-tree.json> --names "组 249=MailDetailView" [--name X] [--out specs.json]
"""
import argparse
import copy
import glob
import hashlib
import io
import json
import os
import re
import shutil
import sys
from collections import defaultdict

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
from common import default_project as _default_project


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


# ---------------------------------------------------------------- atlas
def _norm_cands(nm):
    """图层名规整候选：去掉设计稿手滑打出的空格/重复下划线后再比（img_jbxt__xbt3 -> img_jbxt_xbt3）。"""
    s = str(nm or "").strip()
    out = []
    for v in (re.sub(r"_+", "_", s.replace(" ", "_")), re.sub(r"_+", "_", s.replace(" ", "")), s.replace(" ", "")):
        v = v.strip("_")
        if v and v != s and v not in out:
            out.append(v)
    return out


class Atlas:
    def __init__(self, assets):
        self.assets = assets
        self.idx = defaultdict(list)
        for pat in (os.path.join(assets, "atlas", "**", "*.png"), os.path.join(assets, "atlas", "**", "*.jpg")):
            for p in glob.glob(pat, recursive=True):
                rel = os.path.relpath(p, assets).replace("\\", "/")
                self.idx[os.path.splitext(os.path.basename(p))[0]].append(rel)
        for b in list(self.idx):
            # 切图库文件名里多打的空格（如 "img_zqmj_kpxz .png"）/重复下划线：按规整名再登记一份索引
            for v in [b.strip()] + _norm_cands(b):
                v = v.strip()
                if v and v != b and v not in self.idx:
                    self.idx[v].extend(self.idx[b])
        for b in self.idx:
            self.idx[b].sort(key=self._pref)
        self._nat = {}

    @staticmethod
    def _pref(rel):
        parts = rel.split("/")
        try:
            i = ATLAS_ORDER.index(parts[1])
        except ValueError:
            i = 99
        return (i, len(rel), rel)

    def natural_size(self, rel):
        if rel not in self._nat:
            try:
                from PIL import Image
                with Image.open(os.path.join(self.assets, rel.replace("/", os.sep))) as im:
                    self._nat[rel] = im.size
            except Exception:
                self._nat[rel] = None
        return self._nat[rel]

    def bbox_fit(self, rel, w, h):
        """切图四周透明留白、内容区才是设计稿节点（见 _bbox_fit）。"""
        if not hasattr(self, "_bb"):
            self._bb = {}
        if rel not in self._bb:
            self._bb[rel] = _alpha_bbox(os.path.join(self.assets, rel.replace("/", os.sep)))
        return _bbox_fit(self._bb[rel], self.natural_size(rel), w, h)

    def meta_grid(self, rel):
        """.meta importer.sizeGrid（切图自带的九宫格；grid_db 没有时的兜底）。无/全 0 返回 None。"""
        if not hasattr(self, "_mg"):
            self._mg = {}
        if rel not in self._mg:
            g = None
            try:
                with open(os.path.join(self.assets, rel.replace("/", os.sep) + ".meta"), encoding="utf-8") as f:
                    sg = (json.load(f).get("importer") or {}).get("sizeGrid")
                if sg and any(int(x) for x in sg[:4]):
                    g = ",".join(str(int(x)) for x in sg)
            except Exception:
                g = None
            self._mg[rel] = g
        return self._mg[rel]

    @staticmethod
    def _strip_desc(nm):
        """去掉「缩放90」「（缩放90）」「透明度到80%」「选中」等设计器状态描述（半角/全角括号、*NN% 都认）。"""
        s = re.sub(r"\s*[（(]\s*(?:缩放|透明度|改色|选中|置灰|高亮|透明)[^（）()]*[）)]\s*$", "", nm)
        s = re.split(r"[_]?(?:缩放|透明度|改色|选中|置灰|高亮|透明)", s)[0]
        return s.strip()

    @classmethod
    def fuzzy_candidates(cls, nm):
        out = []
        for base in (cls._strip_desc(nm), nm):
            if base and base != nm and base not in out:
                out.append(base)
        for x in list(out) + [nm]:
            m = re.match(r"^(.*?)(\d+)$", x)
            if m and not x.endswith("）"):
                out.append(m.group(1))
        res = []
        for x in out:
            x = x.strip("_")
            if x and x != nm and x not in res:
                res.append(x)
        return res

    def lookup(self, nm):
        """返回 (skin_rel, via)；via = exact / exact-norm / fuzzy / None"""
        if not nm:
            return None, None
        if self.idx.get(nm):
            return self.idx[nm][0], "exact"
        # 设计稿手滑：图层名里多打了空格（img_jbxt _xbt3 -> img_jbxt__xbt3）或重复下划线/数字后缀，规整后再精确比一次
        for v in _norm_cands(nm):
            if self.idx.get(v):
                return self.idx[v][0], "exact-norm"
        for c in self.fuzzy_candidates(nm):
            if self.idx.get(c):
                return self.idx[c][0], "fuzzy"
        return None, None


# ---------------------------------------------------------------- 美术资源搜索 / 导入
def _alpha_bbox(path):
    """非透明像素外接框 (l, t, r, b)；无 alpha 通道/全透明/读失败返回 None。"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
                return im.convert("RGBA").split()[3].getbbox()
    except Exception:
        pass
    return None


def _bbox_fit(bb, sz, w, h):
    """整张素材 = 四周透明留白 + 中间内容区：只有「确有留白」且内容区尺寸与节点尺寸 ±20% 内才返回 (l, t, cw, ch)。
    典型：卡牌名字底 img_wjsz_szkpmzd.png 162x245，只有底部 160x60 有像素，设计稿图层正好 160x60@179,1087。
    无留白的普通图（哪怕 RGBA 不透明）返回 None —— 不能抢掉九宫格拉伸。摆放见 make_node。"""
    if not bb or not sz or not w or not h:
        return None
    W, H = sz
    if W <= 0 or H <= 0:
        return None
    if bb[0] <= 0 and bb[1] <= 0 and bb[2] >= W and bb[3] >= H:
        return None                                  # 没有透明留白
    rx, ry = W / float(w), H / float(h)
    if abs(rx - ry) / max(rx, ry) < 0.10:
        return None                                  # 整张与节点宽高比一致（差 <10%）：照旧拉伸到节点框即可，不改摆放
                                                     # （这里不套 _is_multistate：竖排多态是 btn_ 切图的特征，而 162x245 的名字底正好 4 倍高）
    cw, ch = bb[2] - bb[0], bb[3] - bb[1]
    if cw <= 0 or ch <= 0:
        return None
    if abs(cw / float(w) - 1) <= 0.2 and abs(ch / float(h) - 1) <= 0.2:
        return (bb[0], bb[1], cw, ch)
    return None


class SearchIndex:
    """美术资源目录（如 .../ui_export）里的散图索引：切图名 -> 绝对路径。"""
    EXTS = (".png", ".jpg", ".jpeg", ".webp")
    PREF = tuple(ASSET_RULES["asset_search_pref"])

    def __init__(self, dirs):
        self.dirs = [os.path.abspath(d) for d in dirs if d and os.path.isdir(d)]
        self.idx = defaultdict(list)
        for d in self.dirs:
            for root, _dirs, files in os.walk(d):
                for f in files:
                    stem, ext = os.path.splitext(f)
                    if ext.lower() in self.EXTS:
                        p = os.path.join(root, f)
                        key = stem.strip().lower()
                        for k in [key] + _norm_cands(key):
                            if p not in self.idx[k]:
                                self.idx[k].append(p)
        for k in self.idx:
            self.idx[k].sort(key=self._pref)
        self._sz = {}
        self.last_rejected = []

    def _pref(self, p):
        parts = p.replace("\\", "/").split("/")
        r = min([parts.index(x) for x in self.PREF if x in parts] or [99])
        return (r, len(parts), p)

    def rel(self, p):
        for d in self.dirs:
            try:
                r = os.path.relpath(p, d)
                if not r.startswith(".."):
                    return r.replace("\\", "/")
            except ValueError:
                pass
        return p

    def size(self, p):
        if p not in self._sz:
            try:
                from PIL import Image
                with Image.open(p) as im:
                    self._sz[p] = im.size
            except Exception:
                self._sz[p] = None
        return self._sz[p]

    def content_bbox(self, p):
        if not hasattr(self, "_bb"):
            self._bb = {}
        if p not in self._bb:
            self._bb[p] = _alpha_bbox(p)
        return self._bb[p]

    def bbox_fit(self, p, w, h):
        return _bbox_fit(self.content_bbox(p), self.size(p), w, h)

    def fits(self, p, w, h, is_btn=False):
        """素材图尺寸与设计稿节点是否对得上——防同名误配（如 720×1279 的背景层「聊天」配到素材库里
        4568×2591 的聊天界面拼图 聊天.jpg）。容差：同尺寸 ±20%；等比放大切片 @2x/@3x（两轴同比例 1.4~4.5）；
        btn_ 按钮的竖排多态合并图（宽≈节点宽、高≈节点高×2/3/4）。"""
        sz = self.size(p)
        if not sz or not w or not h or sz[0] <= 0 or sz[1] <= 0:
            return True
        rx, ry = sz[0] / float(w), sz[1] / float(h)
        if abs(rx - 1) <= 0.2 and abs(ry - 1) <= 0.2:
            return True
        if abs(rx - ry) <= 0.15 and 1.4 <= rx <= 4.5:
            return True
        if is_btn and abs(rx - 1) <= 0.2 and 2 <= round(ry) <= 4 and abs(ry - round(ry)) <= 0.15:
            return True
        if self.bbox_fit(p, w, h):
            return True
        return False

    def lookup(self, nm, w=None, h=None, is_btn=False):
        """按名（精确→归一→模糊）在素材目录找图；给了节点宽高时只认尺寸对得上的候选，
        对不上的记进 last_rejected（写进 missing.md，提示疑似同名误配）。"""
        self.last_rejected = []
        if not nm:
            return None
        cands, seen = [], set()

        def add(lst):
            for q in lst or []:
                if q not in seen:
                    seen.add(q)
                    cands.append(q)
        add(self.idx.get(nm.lower()))
        for v in _norm_cands(nm):
            add(self.idx.get(v.lower()))
        for c in Atlas.fuzzy_candidates(nm):
            add(self.idx.get(c.lower()))
        for q in cands:
            if w is None or h is None or self.fits(q, w, h, is_btn):
                return q
            sz = self.size(q) or (0, 0)
            self.last_rejected.append("%s %sx%s" % (self.rel(q), sz[0], sz[1]))
        return None


# ---------------------------------------------------------------- helpers
def num(v):
    v = round(float(v), 4)
    return int(v) if v.is_integer() else v


def clean_name(n):
    prev = None
    while prev != n:
        prev = n
        n = n.strip()
        n = re.sub(r"\s+拷贝(\s+\d+)?$", "", n).strip()
        n = re.sub(r"\s*\*\d+[%％]$", "", n).strip()
        n = re.sub(r"\s*[（(]\s*(?:缩放|透明度|改色|选中|置灰|高亮|透明)[^（）()]*[）)]$", "", n).strip()
    n = re.sub(r"\s+\$", "$", n)
    n = re.sub(r"\s+", "_", n)
    return n


def norm_base(nm):
    return re.sub(r"_?\d+$", "", clean_name(nm))


def dedup(used, name):
    if name not in used:
        used.add(name)
        return name
    i = 2
    while "%s_%d" % (name, i) in used:
        i += 1
    nm = "%s_%d" % (name, i)
    used.add(nm)
    return nm


# 组件命名只用 ASCII 标识符（代码里直接点出属性，中文/全角符号没法当标识符用）
ASCII_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
NON_IDENT = re.compile(r"[^A-Za-z0-9_]+")
NAME_FALLBACK = {"Label": "txt", "Button": "btn", "Image": "img", "Box": "box", "Panel": "panel",
                 "List": "list", "ListRender": "list", "Prefab": "node"}


def ascii_ident(name, typ=None):
    """把设计稿层名/文本名转成合法 ASCII 标识符：非 [A-Za-z0-9_] 折叠成 _；
    结果为空或以数字开头时用类型前缀兜底（txt/box/img/btn/list/node）。已是 ASCII 标识符的原样返回。"""
    if ASCII_IDENT.match(name or ""):
        return name
    s = re.sub(r"_+", "_", NON_IDENT.sub("_", name or "")).strip("_")
    fb = NAME_FALLBACK.get(typ or "", "node")
    if not s:
        return fb
    if s[0].isdigit():
        return fb + "_" + s
    return s


def sanitize_names(kids, renames):
    """就地清洗一组兄弟节点（递归）的 props.name：保证 ASCII 标识符且同级不重名；记录 (原名, 新名)。
    中文名的 Image/Button 若切图名本身是 ASCII 标识符（如 底→img_com_yqqhd），直接用切图名当节点名。"""
    used = set()
    for n in kids:
        p = n.get("props") or {}
        old = p.get("name")
        if old is not None:
            src = old
            sk = p.get("skin")
            if not ASCII_IDENT.match(old or "") and sk and n.get("type") in ("Image", "Button"):
                stem = os.path.splitext(os.path.basename(str(sk)))[0]
                if ASCII_IDENT.match(stem):
                    src = stem
            new = ascii_ident(src, n.get("type"))
            new = dedup(used, new)
            if new != old:
                p["name"] = new
                renames.append((old, new))
        if n.get("children"):
            sanitize_names(n["children"], renames)


# ============ 层级整理（v1.6.13：结构性、无歧义；命名不猜） ============
# ① 空 Box（无孩子且无 bgColor/skin/graphics）删；
# ② 只有一个孩子的纯 Box 组不单独成组（孩子提级、坐标加上组偏移）；
# ③ 视图 Root 下唯一的纯 Box 外壳拆掉（子节点提级到 Root）。
# ★ 命名：脚本只做 ASCII 清洗（sanitize_names），**不按文案/皮肤猜语义名**（那样出来的
#   txt_rank / txt_attrValue / box_color / txt_num 满屏同构，读不出界面结构）。
#   仍是占位名的节点（类型兜底 txt/btn、纯数字后缀 txt_3、原始层号 box_284、哈希、i215…）
#   记进 decisions.md「待语义命名」，由模型看 outline 写语义名 plan → regroup.py apply。
_GENERIC_NAME = re.compile(r"^(?:btn|txt|img|box|panel|list|node|label|item|cell|group|container|layer|image)(?:_\d+)*$")
_NUMERIC_TAIL_NAME = re.compile(r"^(?:txt|img|btn|box|grp|node|group|item|panel|container|cell|label|list)_\d+(?:_\d+)*$")
_HEX_NAME = re.compile(r"^(?=[0-9a-f]*\d)[0-9a-f]{6,10}$")
_HEX_PREFIX_NAME = re.compile(r"^(?:box|grp|img|btn|txt|node)_(?=[0-9a-f]*\d)[0-9a-f]{4,8}(?:_\d+)*$")
_DIGITS_NAME = re.compile(r"^\d+$")
_ITEM_ID_NAME = re.compile(r"^i\d{2,}$")


def _junk_name(nm):
    nm = nm or ""
    return (not nm or bool(_GENERIC_NAME.match(nm) or _NUMERIC_TAIL_NAME.match(nm)
                           or _HEX_NAME.match(nm) or _HEX_PREFIX_NAME.match(nm)
                           or _DIGITS_NAME.match(nm) or _ITEM_ID_NAME.match(nm)))


def _tidy_kids(kids, stats, log):
    """递归整理一组兄弟节点：先处理子 Box（删空 / 塌缩单孩子纯组）。"""
    flat = []
    for n in kids:
        t = n.get("type")
        p = n.get("props") or {}
        if t == "Box":
            if n.get("children"):
                n["children"] = _tidy_kids(n["children"], stats, log)
            pure = not p.get("bgColor") and not p.get("skin") and not p.get("graphics")
            if pure and p.get("name") not in ("itemRender", "Root"):
                ch = n.get("children") or []
                if not ch:
                    log.append("移除空 Box `%s`" % (p.get("name") or ""))
                    stats["tidy_drop"] = stats.get("tidy_drop", 0) + 1
                    continue
                if len(ch) == 1:
                    c = ch[0]
                    cp = c.setdefault("props", {})
                    cp["x"] = num(num(cp.get("x", 0) or 0) + num(p.get("x", 0) or 0))
                    cp["y"] = num(num(cp.get("y", 0) or 0) + num(p.get("y", 0) or 0))
                    log.append("单孩子组塌缩 `%s` → 子节点 `%s` 提级" % (p.get("name") or "", cp.get("name") or ""))
                    stats["tidy_collapse"] = stats.get("tidy_collapse", 0) + 1
                    n = c
        elif t == "List":
            if n.get("children"):
                n["children"] = _tidy_kids(n["children"], stats, log)
        flat.append(n)
    return flat


def _junk_notes(kids, stats, path=""):
    """收集仍是占位名的节点（给模型写语义命名 plan 用）。"""
    out = stats.setdefault("junk", [])
    for n in kids:
        p = n.get("props") or {}
        nm = p.get("name") or ""
        if _junk_name(nm):
            t = n.get("type")
            hint = ""
            if t == "Label":
                hint = re.sub(r"\s+", " ", p.get("text") or "")[:20]
            elif p.get("skin"):
                hint = os.path.splitext(os.path.basename(str(p.get("skin"))))[0]
            out.append("%s/%s  [%s%s]" % (path or "", nm, t, (" " + hint) if hint else ""))
        if n.get("children"):
            _junk_notes(n["children"], stats, (path + "/" if path else "") + nm)


def polish_tree(kids, stats):
    """v1.6.13 收尾：删空 Box、塌缩单孩子纯 Box 组、Root 唯一纯 Box 外壳拆壳；登记待语义命名节点。"""
    log = stats.setdefault("tidy", [])
    kids = _tidy_kids(kids, stats, log)
    while len(kids) == 1 and kids[0].get("type") == "Box":
        b = kids[0]
        p = b.get("props") or {}
        if p.get("bgColor") or p.get("skin") or p.get("name") == "itemRender" or not (b.get("children") or []):
            break
        bx, by = num(p.get("x", 0) or 0), num(p.get("y", 0) or 0)
        ch = b["children"]
        for c in ch:
            cp = c.setdefault("props", {})
            cp["x"] = num(num(cp.get("x", 0) or 0) + bx)
            cp["y"] = num(num(cp.get("y", 0) or 0) + by)
        log.append("视图 Root 唯一子 Box `%s` 外壳拆掉（%d 个子节点提级到 Root）" % (p.get("name"), len(ch)))
        stats["tidy_collapse"] = stats.get("tidy_collapse", 0) + 1
        kids = ch
    _junk_notes(kids, stats)
    return kids


def _degenerate(n):
    """空容器/零尺寸容器（如跨屏残留的 `组 271 拷贝` -2300,0 0x0）：不参与包围盒，也不生成节点。"""
    if n.get("type") != "container":
        return False
    if not (n.get("children") or []):
        return True
    return (n.get("width") or 0) <= 0 or (n.get("height") or 0) <= 0


def extent(n):
    x, y, w, h = n.get("x", 0), n.get("y", 0), n.get("width", 0), n.get("height", 0)
    box = [x, y, x + w, y + h]
    if n.get("type") == "container" and n.get("children"):
        # 容器尺寸/原点取「子节点递归包围盒」（与工程惯例一致）。raw 里 Sketch 编组的 bounds 偶尔是整块画板
        # （如 5198x2584 的 天赋详情/队伍调整 组，子层才是真实绝坐标），此时不能用自身矩形兜底，否则会生成
        # 一个覆盖全画板的巨 Box。
        kids = [extent(c) for c in n["children"] if c.get("visible", True) and not _degenerate(c) and not _off_canvas(c)]
        if kids:
            cb = [min(k[0] for k in kids), min(k[1] for k in kids),
                  max(k[2] for k in kids), max(k[3] for k in kids)]
            cbw, cbh = cb[2] - cb[0], cb[3] - cb[1]
            # 「紧贴子层」= 自身矩形不比子层包围盒多出 max(16px, 15%)：编组 bounds 被撑大（组 277 720×1572 屏底堆了
            # 画板外的多余图层、或整板 bounds）时退回子层包围盒
            tight = (w <= cbw + max(24, 0.15 * cbw)) and (h <= cbh + max(24, 0.15 * cbh))
            own_ok = (w > 0 and h > 0 and cbw > 0 and cbh > 0
                      and x - 2 <= cb[0] and y - 2 <= cb[1] and cb[2] <= x + w + 2 and cb[3] <= y + h + 2
                      and (w * h) <= cbw * cbh * 2.5 and tight)
            # 容器自身矩形正常（紧贴子层）就用它；矩形明显畸大（整板 bounds）或子层越界时退回子节点包围盒
            if not own_ok:
                box = cb
    return box


def _off_canvas(n):
    """整层落在画板竖向范围之外（y≥1280 或 y+h≤0）：设计稿里常把多余状态/重复图层堆在屏下方，渲染不到也不该进 .lh。"""
    e = extent(n)
    return e[1] >= CANVAS_H or e[3] <= 0


# ============ 自动分组：把「视觉上在一起」的兄弟层收进 Box 组 ============
CANVAS_W, CANVAS_H = 720.0, 1280.0
AUTO_GROUP = True         # main 里 --no-group 可关
AUTO_NODE_IDS = set()     # auto_group 造出来的 Box 组（按 id 记）：跨层级识别「散装托盘」用


def _node_wh(n, ctx=None):
    p = n.get("props") or {}
    w, h = p.get("width"), p.get("height")
    if (w is None or h is None) and n.get("type") == "Prefab":
        if ctx is not None and n.get("prefab_path"):
            pd = ctx.prefab_def(n.get("prefab_path"))
            r = (pd or {}).get("root") or {}
            if w is None:
                w = r.get("width", 0)
            if h is None:
                h = r.get("height", 0)
    return num(w or 0), num(h or 0)


def _rect(n, ctx=None):
    """节点在父坐标系里的包围盒 [x0,y0,x1,y1]（Label/Prefab 的 x,y 是锚点不是左上角，要换算）。"""
    p = n.get("props") or {}
    w, h = _node_wh(n, ctx)
    x, y = num(p.get("x", 0) or 0), num(p.get("y", 0) or 0)
    ax, ay = num(p.get("anchorX", 0) or 0), num(p.get("anchorY", 0) or 0)
    x0, y0 = x - w * ax, y - h * ay
    return [x0, y0, x0 + w, y0 + h]


def _rarea(r):
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def _rinter(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _runion(rs):
    return [min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs)]


def _shift_node(n, dx, dy):
    """节点整体平移 (dx,dy)：x/y 是锚点/左上角，平移量相同直接减；children 是相对坐标不动。"""
    m = dict(n)
    p = dict(n.get("props") or {})
    p["x"] = num(num(p.get("x", 0) or 0) - dx)
    p["y"] = num(num(p.get("y", 0) or 0) - dy)
    m["props"] = p
    if id(n) in AUTO_NODE_IDS:
        AUTO_NODE_IDS.add(id(m))
    return m


def _group_stem(nm):
    s = clean_name(nm or "")
    for pre in ("img_", "bg_", "icon_", "pic_"):
        if s.lower().startswith(pre):
            s = s[len(pre):]
            break
    return s or "grp"


def auto_group(kids, ctx=None, stats=None):
    """视觉上在一起的兄弟层自动收进 Box 组（输出仍是同层兄弟，只多一层 Box；层级语义留给模型复核改名）：
      A 底板吸收：小底板（Image，面积 ≤ 画布 15%）把压在它上面的零散层（文字/角标/图标/内层容器，向内 ≥70%）收成一组。
        加成格 = 槽底图 + 图标字 + 角标（角标底板先吸它的 "3"，再一起被槽底图吸收）；卡片 = 卡底图 + 内容；气泡 = 气泡底 + 两行字。
      B 整并：只有一个孩子且尺寸贴合的 Box 壳 → 用孩子替换；全是同规格底板小组的「散装托盘」Box（组 11 = 两格并排）拆开、孩子提级。
      C 合并：同层两 Box 相交 ≥ 较小者 60% → 并成一个 Box（标题+分割线与格子区本就是一块）；
        剩余散层按「行带相邻」（上下间隙 ≤12 且左右间隙 ≤12）聚成一行 Box（底栏文字+取消/确认）。
    """
    if not AUTO_GROUP or len(kids) < 2:
        return kids
    C = CANVAS_W * CANVAS_H
    ents = [{"n": k, "r": _rect(k, ctx), "kind": None} for k in kids]
    used = set((k.get("props") or {}).get("name") for k in kids)
    glog = stats.setdefault("groups", []) if stats is not None else None

    def log(s):
        if glog is not None:
            glog.append(s)

    def make_group(members, nm, kind):
        r = _runion([e["r"] for e in members])
        gx, gy = r[0], r[1]
        children = [_shift_node(e["n"], gx, gy) for e in members]
        node = {"type": "Box", "props": {"name": nm, "x": num(gx), "y": num(gy),
                                          "width": num(r[2] - gx), "height": num(r[3] - gy)}, "children": children}
        AUTO_NODE_IDS.add(id(node))
        return {"n": node, "r": r, "kind": kind}

    def inset(ents_list, idxs, g):
        """删除 idxs（升序）对应项，在最小下标处插入 g。"""
        lead = idxs[0]
        keep = [e for k, e in enumerate(ents_list) if k not in set(idxs)]
        return keep[:lead] + [g] + keep[lead:]

    # ---- A 底板吸收（从小到大处理底板，角标/小底板先成组再被更大的底板吸收）----
    while True:
        cand = sorted((_rarea(ents[i]["r"]), i) for i, e in enumerate(ents)
                      if e["kind"] is None and e["n"].get("type") == "Image" and 0 < _rarea(ents[i]["r"]) <= C * SURFACE_MAX_FRAC)
        done = False
        surfs = [(i, _rarea(e["r"]), e["r"]) for i, e in enumerate(ents)
                 if e["kind"] is None and e["n"].get("type") == "Image" and 0 < _rarea(e["r"]) <= C * SURFACE_MAX_FRAC]
        for sa, i in cand:
            s = ents[i]
            sr = s["r"]
            mem = []
            for j, e in enumerate(ents):
                if j == i:
                    continue
                if e["n"].get("type") in ("Prefab", "List"):
                    continue
                ea = _rarea(e["r"])
                if ea <= 0 or ea >= sa:
                    continue
                if _rinter(e["r"], sr) / ea < 0.7:
                    continue
                # 只归「最上层盖住它的那块底板」：提示气泡的气泡底画在加成格之上，压住格子的那行字属于气泡，
                # 不能被格子底图吸走（否则气泡只剩半截）
                top = max((si for si, ar, rr in surfs if ar > ea and _rinter(e["r"], rr) / ea >= 0.7), default=i)
                if top != i:
                    continue
                mem.append(j)
            if not mem:
                continue
            # 只认「底板在成员下面」（draw 序在前）或成员完全被包住；底板若在上层盖住内容（如高亮框）也允许：框是底板之一
            idxs = sorted([i] + mem)
            mem_ents = [ents[k] for k in idxs]
            sname = (s["n"].get("props") or {}).get("name") or "img"
            nm = dedup(used, "grp_" + _group_stem(sname))
            g = make_group(mem_ents, nm, "surface")
            log("%s %sx%s ← 底板 %s + %d 层" % (nm, num(g["r"][2] - g["r"][0]), num(g["r"][3] - g["r"][1]), sname, len(mem)))
            ents = inset(ents, idxs, g)
            done = True
            break
        if not done:
            break

    # ---- B1 单孩子 Box 壳（孩子和盒子一样大且贴 0,0）→ 用孩子替换 ----
    def collapse(ents):
        out = []
        for e in ents:
            n, r = e["n"], e["r"]
            ch = n.get("children") or []
            if n.get("type") == "Box" and len(ch) == 1:
                c = ch[0]
                cr = _rect(c, ctx)
                if abs(cr[0]) <= 3 and abs(cr[1]) <= 3 and abs(cr[2] - (r[2] - r[0])) <= 3 and abs(cr[3] - (r[3] - r[1])) <= 3:
                    c2 = _shift_node(c, -r[0], -r[1])
                    c2["props"]["name"] = dedup(used, (c2.get("props") or {}).get("name") or "box")
                    out.append({"n": c2, "r": r, "kind": e["kind"] or ("surface" if id(c) in AUTO_NODE_IDS else None)})
                    continue
            out.append(e)
        return out

    # ---- B2 散装托盘：Box 的孩子全是同规格、互不相交的底板小组（组 11 = 并排两格）→ 提级为独立小组 ----
    def dissolve(ents):
        out = []
        for e in ents:
            n, r = e["n"], e["r"]
            ch = n.get("children") or []
            if n.get("type") == "Box" and len(ch) >= 2 and all(c.get("type") == "Box" and (c.get("children") or []) and id(c) in AUTO_NODE_IDS for c in ch):
                crs = [_rect(c, ctx) for c in ch]
                disj = all(_rinter(crs[a], crs[b]) <= 0.02 * max(1.0, min(_rarea(crs[a]), _rarea(crs[b])))
                           for a in range(len(ch)) for b in range(a + 1, len(ch)))
                areas = [_rarea(x) for x in crs]
                if disj and areas and max(areas) <= min(areas) * 1.6:
                    log("%s(托盘) 拆成 %d 个独立小组" % ((n.get("props") or {}).get("name"), len(ch)))
                    for c, cr in zip(ch, crs):
                        c2 = _shift_node(c, -r[0], -r[1])
                        c2["props"]["name"] = dedup(used, (c2.get("props") or {}).get("name") or "box")
                        out.append({"n": c2, "r": [cr[0] + r[0], cr[1] + r[1], cr[2] + r[0], cr[3] + r[1]], "kind": "surface"})
                    continue
            out.append(e)
        return out

    # ---- C1 相交 Box 合并 ----
    def merge_overlap(ents):
        while True:
            hit = None
            boxes = [i for i, e in enumerate(ents) if e["n"].get("type") == "Box" and (e["n"].get("children") or [])]
            for a in range(len(boxes)):
                for b in range(a + 1, len(boxes)):
                    i, j = boxes[a], boxes[b]
                    ra, rb = _rarea(ents[i]["r"]), _rarea(ents[j]["r"])
                    if min(ra, rb) <= 0:
                        continue
                    inter = _rinter(ents[i]["r"], ents[j]["r"])
                    # 两块大小相当（min/max ≥ 0.5）且相交 ≥ 较小者 60% 才算同一块（标题+分割线 与 格子区）；
                    # 小卡片整个落在大容器里(面积差几个量级)不算——那是从属关系，不能并进外层
                    if inter >= 0.6 * min(ra, rb) and min(ra, rb) >= 0.5 * max(ra, rb):
                        hit = (i, j, inter / min(ra, rb))
                        break
                if hit:
                    break
            if not hit:
                return ents
            i, j = hit[0], hit[1]
            mem = [ents[k] for k in sorted((i, j))]
            na = (mem[0]["n"].get("props") or {}).get("name") or "box"
            nb = (mem[1]["n"].get("props") or {}).get("name") or "box"
            nm = dedup(used, "grp_" + _group_stem(na))
            g = make_group(mem, nm, "merged")
            log("%s = %s + %s（相交 %d%%）" % (nm, na, nb, int(100 * hit[2])))
            ents = inset(ents, sorted((i, j)), g)

    # ---- C2 行带：散层（文字/小图/小 prefab/Button）上下间隙 ≤12 且左右间隙 ≤12 的连通块 → 一行 Box ----
    def band_leaves(ents):
        def ok(e):
            t = e["n"].get("type")
            a = _rarea(e["r"])
            if a <= 0 or a > C * SURFACE_MAX_FRAC or e["kind"] is not None or t in ("Box", "List"):
                return False
            return t in ("Label", "Image", "Button", "Prefab") and (t != "Prefab" or a <= C * 0.05)
        idx = [i for i, e in enumerate(ents) if ok(e)]
        par = {i: i for i in idx}
        def find(x):
            while par[x] != x:
                par[x] = par[par[x]]
                x = par[x]
            return x
        for a in range(len(idx)):
            for b in range(a + 1, len(idx)):
                i, j = idx[a], idx[b]
                ri, rj = ents[i]["r"], ents[j]["r"]
                if max(ri[1], rj[1]) - min(ri[3], rj[3]) <= 12 and max(ri[0], rj[0]) - min(ri[2], rj[2]) <= 12:
                    par[find(i)] = find(j)
        comp = defaultdict(list)
        for i in idx:
            comp[find(i)].append(i)
        kill, repl = set(), {}
        for _, ms in comp.items():
            if len(ms) < 2:
                continue
            ms.sort()
            mem = [ents[k] for k in ms]
            if not any(m["n"].get("type") in ("Button", "Prefab") for m in mem):
                continue   # 只收「操作行」（带按钮/预制体，如底栏 文字+取消/确认）；标题+分割线之类不收
            nm = dedup(used, "grp_" + _group_stem((mem[0]["n"].get("props") or {}).get("name") or "row"))
            g = make_group(mem, nm, "band")
            log("%s 行带 = %s" % (nm, " + ".join(((m["n"].get("props") or {}).get("name") or "?") for m in mem)))
            kill.update(ms)
            repl[ms[0]] = g
        if not kill:
            return ents
        out = []
        for k, e in enumerate(ents):
            if k in kill:
                if k in repl:
                    out.append(repl[k])
                continue
            out.append(e)
        return out

    # ---- D 单行 List 合成网格：同一父容器里「同规格的单行 List」上下等距排列 → 一个网格 List ----
    # 设计稿常把每行单独编组（组 11217）或一行散一层，逐层识别会拆成 listAward / listAward_2；
    # 合成后 repeatX=列数、repeatY=行数、spaceY=行距-格高（工程人类版一个奖励面板就是一个 4×2 的 List）。
    def tmpl_sig(n):
        ch = n.get("children") or []
        if not ch:
            return None
        c = ch[0]
        cp = c.get("props") or {}
        if c.get("type") == "Prefab":
            return ("Prefab", c.get("prefab_path") or c.get("prefab"), cp.get("width"), cp.get("height"))
        return ("Box", cp.get("width"), cp.get("height"),
                tuple((k.get("type"), (k.get("props") or {}).get("skin"), (k.get("props") or {}).get("name"))
                      for k in (c.get("children") or [])[:8]))

    def blocks(rk, ra, rb):
        """两行之间夹了别的兄弟（标题/按钮等）就不合并；包含整体区域的底框不算夹东西。"""
        uni = [ra[0], ra[1], ra[2], rb[3]]
        if _rinter(rk, uni) <= 0:
            return False
        contains = rk[0] <= ra[0] + 2 and rk[1] <= ra[1] + 2 and rk[2] >= ra[2] - 2 and rk[3] >= rb[3] - 2
        return not contains

    def merge_grid_lists(ents):
        buckets = defaultdict(list)
        for i, e in enumerate(ents):
            n = e["n"]
            if n.get("type") != "List" or e["kind"] is not None:
                continue
            p = n.get("props") or {}
            if (p.get("repeatY") or 1) != 1 or (p.get("repeatX") or 1) < 2:
                continue
            sg = tmpl_sig(n)
            if sg is None:
                continue
            key = (sg, num(p.get("width")), num(p.get("repeatX")), num(p.get("spaceX")), num(p.get("x")))
            buckets[key].append(i)
        kill = set()
        for _, idxs in buckets.items():
            if len(idxs) < 2:
                continue
            idxs.sort(key=lambda i: (ents[i]["r"][1], ents[i]["r"][0]))
            runs, cur = [], [idxs[0]]
            for i in idxs[1:]:
                a, b = ents[cur[-1]], ents[i]
                pitch = b["r"][1] - a["r"][1]
                if len(cur) == 1:
                    ok = pitch >= (a["r"][3] - a["r"][1]) * 0.8
                else:
                    p0 = ents[cur[1]]["r"][1] - ents[cur[0]]["r"][1]
                    ok = abs(pitch - p0) <= max(2.0, p0 * 0.02)
                if ok and not any(k not in cur and k != i and blocks(ents[k]["r"], ents[cur[0]]["r"], b["r"])
                                  for k in range(len(ents))):
                    cur.append(i)
                else:
                    runs.append(cur)
                    cur = [i]
            runs.append(cur)
            for run in runs:
                if len(run) < 2 or any(i in kill for i in run):
                    continue
                p = ents[run[0]]["n"]["props"]
                itemH = num(p.get("height"))
                ys = [ents[i]["r"][1] for i in run]
                pitch = (ys[-1] - ys[0]) / float(len(run) - 1)
                names = [ents[i]["n"]["props"].get("name") for i in run]
                p["repeatY"] = len(run)
                p["spaceY"] = num(pitch - itemH)
                p["height"] = num(itemH + pitch * (len(run) - 1))
                log("%s 单行 List 合成网格：%s → repeatX=%s repeatY=%d spaceY=%s" % (
                    p.get("name"), " + ".join(str(x) for x in names), p.get("repeatX"), len(run), num(pitch - itemH)))
                if stats is not None:
                    stats["_merged"] = stats.get("_merged", 0) + len(run) - 1   # make_list 已按单行各记 1 条，合并后扣掉
                kill.update(run[1:])
        if not kill:
            return ents
        return [e for k, e in enumerate(ents) if k not in kill]

    ents = collapse(ents)
    ents = dissolve(ents)
    ents = collapse(ents)
    ents = merge_grid_lists(ents)
    ents = merge_overlap(ents)
    ents = band_leaves(ents)
    ents = collapse(ents)
    return [e["n"] for e in tidy(ents)]


def tidy(ents):
    """同层自动小组按阅读顺序（先行后列）排一下，.lh 的 children 顺序更像人写的。
    与别的兄弟有交叠的小组（悬浮气泡盖住格子）算 overlay：不参与排序、保持原有相对顺序垫到最后（仍在最上层）。
    互不相交的小组调换顺序不影响渲染。"""
    n = len(ents)
    auto = [i for i, e in enumerate(ents) if id(e["n"]) in AUTO_NODE_IDS]
    # overlay = 压在别的兄弟之上的自动小组（如提示气泡盖住格子）：保持相对顺序垫到最后；被盖的格子照常参与排序
    overlay = [i for i in auto if any(j < i and _rinter(ents[i]["r"], ents[j]["r"]) > 0.5 for j in range(n))]
    mov = [i for i in auto if i not in overlay]
    if len(mov) + len(overlay) < 2:
        return ents
    slots = sorted(mov + overlay)
    new = sorted((ents[i] for i in mov), key=lambda e: (round(e["r"][1] / 8.0), e["r"][0])) + [ents[i] for i in sorted(overlay)]
    out = list(ents)
    for pos, e in zip(slots, new):
        out[pos] = e
    return out


def _srect(n):
    """规格节点在父坐标系里的矩形（考虑 anchorX/Y：x/y 是锚点位置）。"""
    p = n.get("props") or {}
    x, y = num(p.get("x", 0) or 0), num(p.get("y", 0) or 0)
    w, h = num(p.get("width", 0) or 0), num(p.get("height", 0) or 0)
    ax, ay = num(p.get("anchorX", 0) or 0), num(p.get("anchorY", 0) or 0)
    return (x - w * ax, y - h * ay, x - w * ax + w, y - h * ay + h)


def _shift_spec(n, dx, dy):
    """深拷贝规格节点并把 props.x/y 平移 (dx,dy)（子节点是相对父坐标不动）。"""
    m = copy.deepcopy(n)
    p = dict(m.get("props") or {})
    p["x"] = num(num(p.get("x", 0) or 0) + dx)
    p["y"] = num(num(p.get("y", 0) or 0) + dy)
    m["props"] = p
    return m


def _spec_kind(n):
    t = n.get("type")
    if t == "Label":
        return "text"
    if t == "Box" and (n.get("children") or []):
        return "container"
    return "image"


def _spec_des(n):
    """变体/去重用的描述：皮肤或文本。"""
    p = n.get("props") or {}
    if n.get("type") == "Label":
        return "文本 %r" % (p.get("text") or "")
    return str(p.get("skin") or p.get("name") or "")


def _merge_spec_variants(tpl_children, other_cells, stats=None, label=""):
    """网格单元格状态合并（v1.7.0）：单个格子模板要合并设计稿多个格子的状态特性——
    同槽位同类的变体（不同皮肤/不同文本）不重复加节点、记进 decisions；没有同槽位的独有元素（如已镶嵌格的角标/图标组合）
    并进模板 children 末尾（绘制在上层）。返回 (extra_children, notes)。"""
    entries = [{"node": c, "kind": _spec_kind(c), "rect": _srect(c)} for c in tpl_children]
    extras, notes, seen_extra = [], [], set()

    def same_dup(c):
        k, r = _spec_kind(c), _srect(c)
        key = (k, _spec_des(c), round(r[0]), round(r[1]), round(r[2] - r[0]), round(r[3] - r[1]))
        if key in seen_extra:
            return True
        for e in entries:
            if e["kind"] != k or not _isame_slot(e["rect"], r):
                continue
            if _spec_des(e["node"]) == _spec_des(c):
                return True
        return False

    for kids in other_cells:
        for c in kids or []:
            k, r = _spec_kind(c), _srect(c)
            hit = None
            if k == "text":
                for e in entries:
                    if e["kind"] == "text" and _isame_slot(e["rect"], r) and \
                            (e["node"].get("props") or {}).get("text", "") == (c.get("props") or {}).get("text", ""):
                        hit = e
                        break
            if hit is not None:
                continue                       # 同槽位同文本：数据变体，忽略
            if k == "text":
                p1, p2 = entries, c.get("props") or {}
                for e in entries:
                    q = e["node"].get("props") or {}
                    if e["kind"] == "text" and _isame_slot(e["rect"], r) and \
                            abs(num(q.get("fontSize", 0) or 0) - num(p2.get("fontSize", 0) or 0)) <= 2 and \
                            str(q.get("color") or "").lower() == str(p2.get("color") or "").lower():
                        hit = e
                        break
            elif k == "image":
                for e in entries:
                    if e["kind"] != "image" or not _isame_slot(e["rect"], r):
                        continue
                    er = e["rect"]
                    w1, h1, w2, h2 = er[2] - er[0], er[3] - er[1], r[2] - r[0], r[3] - r[1]
                    if str((e["node"].get("props") or {}).get("skin") or "") == str((c.get("props") or {}).get("skin") or ""):
                        hit = e
                        break
                    if abs(w1 - w2) <= max(6, 0.12 * max(w1, w2)) and abs(h1 - h2) <= max(6, 0.12 * max(h1, h2)):
                        hit = e
                        break
            elif k == "container":
                for e in entries:
                    if e["kind"] == "container" and _isame_slot(e["rect"], r) and \
                            _vbase((e["node"].get("props") or {}).get("name", "")) == _vbase((c.get("props") or {}).get("name", "")):
                        hit = e
                        break
            if hit is not None:
                d1, d2 = _spec_des(hit["node"]), _spec_des(c)
                if d2 and d2 != d1:
                    notes.append("%s 变体[%s→%s]" % (_vbase((hit["node"].get("props") or {}).get("name", "")) or hit["kind"], d1, d2))
                continue
            if same_dup(c):
                continue
            nc = copy.deepcopy(c)
            extras.append(nc)
            entries.append({"node": nc, "kind": k, "rect": r})
            er = _srect(nc)
            seen_extra.add((k, _spec_des(nc), round(er[0]), round(er[1]), round(er[2] - er[0]), round(er[3] - er[1])))
    return extras, notes


def promote_grids(children, stats=None):
    """规格层网格 → gridList（v1.7.0）：同层 ≥3 个「尺寸相近的 Box 格子/卡片」排成规则网格
    （行内等距、列对齐、行距一致；单行 ≥3 列，多行每行等列）→ 提升为一个 gridList（repeatX=列数 repeatY=行数），
    模板取中位尺寸里最靠左上的一格，并合并其余格子的状态特性（_merge_spec_variants）。
    高亮框/光效包壳（v1.6.12）：Box（2~3 孩子、含 1 个 ≥50% 面积的同族子 Box）→ 子 Box 当格子，
    外壳整块移除，边框/光效子节点平移并进模板最上层（item 选中态特性，不作 List 叠加层）；
    压在网格上的浮动提示（气泡等，与网格区交集 ≤30%）保留为上层兄弟并记 decisions，>30% 压住就不算网格。"""
    if not children or len(children) < 3:
        return children

    def cxy(r):
        return ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)

    used = set((c.get("props") or {}).get("name") for c in children if isinstance(c, dict))
    box_bases = set(norm_base(((c.get("props") or {}).get("name")) or "") for c in children
                    if isinstance(c, dict) and c.get("type") == "Box" and (c.get("children") or []))
    cells, wrappers = [], set()
    for n in children:
        if not isinstance(n, dict) or n.get("type") != "Box" or not (n.get("children") or []):
            continue
        r = _srect(n)
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 48 or h < 48:
            continue
        ch = n.get("children") or []
        inner = None
        if 2 <= len(ch) <= 3:
            for c in ch:
                if not isinstance(c, dict) or c.get("type") != "Box" or not (c.get("children") or []):
                    continue
                cr = _srect(c)
                cw, chh = cr[2] - cr[0], cr[3] - cr[1]
                # 只拆「高亮框/光效外壳包着另一张同名族卡片」：内层 Box 的归一名必须也是同层某个 Box 的名字族
                # （否则卡片自身「底图 + 内容 Box」也会被误拆成内容 Box）
                if norm_base(((c.get("props") or {}).get("name")) or "") not in box_bases:
                    continue
                if cw * chh >= 0.5 * w * h and cr[0] >= -1 and cr[1] >= -1 and cr[2] <= w + 1 and cr[3] <= h + 1:
                    inner = (c, (r[0] + cr[0], r[1] + cr[1], r[0] + cr[2], r[1] + cr[3]))
                    break
        if inner is not None:
            cells.append({"n": inner[0], "r": inner[1], "wrap": n})
            wrappers.add(id(n))
        else:
            cells.append({"n": n, "r": r, "wrap": None})
    if len(cells) < 3:
        return children
    wmed = sorted(c["r"][2] - c["r"][0] for c in cells)[len(cells) // 2]
    hmed = sorted(c["r"][3] - c["r"][1] for c in cells)[len(cells) // 2]
    fam = [c for c in cells
           if abs((c["r"][2] - c["r"][0]) - wmed) <= max(8, 0.12 * wmed)
           and abs((c["r"][3] - c["r"][1]) - hmed) <= max(8, 0.12 * hmed)]
    if len(fam) < 3:
        return children
    mw = sorted(c["r"][2] - c["r"][0] for c in fam)[len(fam) // 2]
    mh = sorted(c["r"][3] - c["r"][1] for c in fam)[len(fam) // 2]
    tol_y = max(6.0, 0.10 * mh)
    rows = []
    for c in sorted(fam, key=lambda c: cxy(c["r"])[1]):
        cy = cxy(c["r"])[1]
        if rows and abs(cy - rows[-1]["cy"]) <= tol_y:
            rows[-1]["cells"].append(c)
        else:
            rows.append({"cy": cy, "cells": [c]})
    runs = []
    for ri, row in enumerate(rows):
        cs = sorted(row["cells"], key=lambda c: cxy(c["r"])[0])
        if len(cs) < 2:
            continue
        seg = [cs[0], cs[1]]
        for c in cs[2:]:
            p0 = cxy(seg[-1]["r"])[0] - cxy(seg[-2]["r"])[0]
            p1 = cxy(c["r"])[0] - cxy(seg[-1]["r"])[0]
            if abs(p1 - p0) <= max(4.0, 0.06 * max(p0, p1)):
                seg.append(c)
            else:
                runs.append((ri, seg))
                seg = [seg[-1], c]
        runs.append((ri, seg))

    cands = []
    for ri, seg in runs:
        k = len(seg)
        xs = [cxy(c["r"])[0] for c in seg]
        pitchX = (xs[-1] - xs[0]) / float(k - 1)
        tol_x = max(8.0, 0.05 * pitchX)

        def compat(rj):
            ocs = sorted(rows[rj]["cells"], key=lambda c: cxy(c["r"])[0])
            if len(ocs) != k:
                return None
            ox = [cxy(c["r"])[0] for c in ocs]
            if any(abs(ox[i] - xs[i]) > tol_x for i in range(k)):
                return None
            return ocs

        above, last_cy, gap0 = [], rows[ri]["cy"], None
        for rj in range(ri - 1, -1, -1):
            ocs = compat(rj)
            if ocs is None:
                break
            gap = last_cy - rows[rj]["cy"]
            if gap < mh * 0.8 or (gap0 is not None and abs(gap - gap0) > max(4.0, 0.10 * gap0)):
                break
            above.append((rj, ocs))
            last_cy, gap0 = rows[rj]["cy"], gap
        below, last_cy, gap0 = [], rows[ri]["cy"], None
        for rj in range(ri + 1, len(rows)):
            ocs = compat(rj)
            if ocs is None:
                break
            gap = rows[rj]["cy"] - last_cy
            if gap < mh * 0.8 or (gap0 is not None and abs(gap - gap0) > max(4.0, 0.10 * gap0)):
                break
            below.append((rj, ocs))
            last_cy, gap0 = rows[rj]["cy"], gap
        grid = list(reversed(above)) + [(ri, seg)] + below
        if len(grid) == 1 and k < 3:
            continue
        cys = [rows[rj]["cy"] for rj, _ in grid]
        if len(cys) >= 3:
            ds = [cys[i + 1] - cys[i] for i in range(len(cys) - 1)]
            if max(ds) - min(ds) > max(4.0, 0.06 * max(ds)):
                continue
        cells_g = [c for _, sg in grid for c in sg]
        grect = (min(c["r"][0] for c in cells_g), min(c["r"][1] for c in cells_g),
                 max(c["r"][2] for c in cells_g), max(c["r"][3] for c in cells_g))
        ga = max(1.0, _rarea(grect))
        mids = set(id(c["n"]) for c in cells_g)
        # 高亮框/光效外壳（wrap）不是叠加层：它是 item 的「选中」状态特性，之后并进 item 模板（v1.6.12）
        overlays, bad = [], False
        for n in children:
            if id(n) in mids or id(n) in wrappers:
                continue
            inter = _rinter(grect, _srect(n))
            if inter <= 16:
                continue
            if inter > 0.30 * ga:
                bad = True
                break
            overlays.append(n)
        if bad:
            continue
        cands.append({"grid": grid, "cells": cells_g, "grect": grect, "overlays": overlays,
                      "pitchX": pitchX, "k": k})
    if not cands:
        return children
    cands.sort(key=lambda c: -_rarea(c["grect"]) * len(c["cells"]))
    cur, used_ids = list(children), set()
    for cd in cands:
        grid, cells_g, k = cd["grid"], cd["cells"], cd["k"]
        if any(id(c["n"]) in used_ids for c in cells_g):
            continue
        used_ids.update(id(c["n"]) for c in cells_g)
        grect = cd["grect"]
        ox, oy = grect[0], grect[1]
        tps = [c for c in cells_g if abs((c["r"][2] - c["r"][0]) - mw) <= 1 and abs((c["r"][3] - c["r"][1]) - mh) <= 1]
        tp = (tps or cells_g)[0]
        tpl_children = [copy.deepcopy(c) for c in tp["n"].get("children") or []]
        others = [[copy.deepcopy(c) for c in (cc["n"].get("children") or [])] for cc in cells_g if cc is not tp]
        nrows = len(grid)
        label = "r%dx%d" % (k, nrows)
        extras, notes = _merge_spec_variants(tpl_children, others, stats, label)
        # v1.6.12：选中态高亮框/光效外壳（wrap）→ 并进 item 模板（相对格子左上平移，叠在内容之上；运行时按选中态显隐）
        halo, seen_halo = [], set()
        for cc in cells_g:
            wr = cc["wrap"]
            if wr is None:
                continue
            wl = _srect(wr)
            dxh, dyh = wl[0] - cc["r"][0], wl[1] - cc["r"][1]
            for hc in wr.get("children") or []:
                if hc is cc["n"]:
                    continue
                nh = _shift_spec(hc, dxh, dyh)
                hr = _srect(nh)
                hk = (str((nh.get("props") or {}).get("skin") or (nh.get("props") or {}).get("name")),
                      round(hr[0]), round(hr[1]))
                if hk in seen_halo:
                    continue
                seen_halo.add(hk)
                halo.append(nh)
        tpl_children = tpl_children + extras + halo
        _gnames = stats.setdefault("_grid_names", set()) if stats is not None else set()
        nm = dedup(used | _gnames, "gridList")
        used.add(nm)
        _gnames.add(nm)
        cys2 = []
        for rj, sg in grid:
            cs = sorted(cxy(c["r"])[1] for c in sg)
            cys2.append(cs[len(cs) // 2])
        pitchY = (cys2[-1] - cys2[0]) / float(nrows - 1) if nrows > 1 else float(mh)
        pitchX = cd["pitchX"]
        sx, sy = pitchX - mw, pitchY - mh
        W, totalH = pitchX * (k - 1) + mw, pitchY * (nrows - 1) + mh
        item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                         "width": num(mw), "height": num(mh)}, "children": tpl_children}
        lst = {"type": "List", "props": {"name": nm, "x": num(ox), "y": num(oy),
                                         "width": num(W), "height": num(totalH),
                                         "repeatX": k, "repeatY": nrows, "spaceX": num(sx), "spaceY": num(sy),
                                         "scrollType": 2, "_comp": ITEM_LIST_COMP}, "children": [item]}
        # 成员格 + 其外层高亮框包装整块删掉（内容都已进 item 模板）；其余浮动叠加层（提示气泡等）挪到 List 之后
        mem_ids = set(id(c["n"]) for c in cells_g) | set(id(c["wrap"]) for c in cells_g if c["wrap"] is not None)
        ov_ids = set(id(o) for o in cd["overlays"])
        ov_nodes = [ch for ch in cur if id(ch) in ov_ids]
        out, placed = [], False
        for ch in cur:
            if id(ch) in mem_ids:
                if not placed:
                    out.append(lst)
                    out.extend(ov_nodes)
                    placed = True
                continue
            if id(ch) in ov_ids:
                continue
            out.append(ch)
        if not placed:
            out.extend([lst] + ov_nodes)
        cur = out
        if stats is not None:
            stats["lists"].append("%s %s r%dx%d %dx%d%s%s" % (
                nm, "tile", k, nrows, num(W), num(totalH),
                ("（叠加层保留: " + "、".join(str((o.get("props") or {}).get("name")) for o in cd["overlays"]) + "）")
                if cd["overlays"] else "",
                ("（选中态高亮框并入 item: " + "、".join(str((x.get("props") or {}).get("name")) for x in halo) + "）")
                if halo else ""))
            stats.setdefault("list_notes", []).append("%s %s 网格合并 %d 个格子的状态特性：并入 %d 个独有元素（%s）%s%s" % (
                nm, label, len(cells_g), len(extras) + len(halo),
                "、".join(str((x.get("props") or {}).get("name")) for x in (extras + halo)),
                "；选中态高亮框并进模板（随 item 状态显隐，不压在 List 上）" if halo else "",
                ("；同槽位变体 " + "，".join(dict.fromkeys(notes))[:160]) if notes else ""))
    return cur


def find_groups(nodes):
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children")]
    by = defaultdict(list)
    for c in conts:
        by[norm_base(c.get("name", ""))].append(c)
    groups = []
    for base, mem in by.items():
        if len(mem) < 2:
            continue
        cnts = sorted(len(m.get("children", [])) for m in mem)
        med = cnts[len(cnts) // 2]
        tol = max(3, int(med * 0.25))
        if any(abs(len(m.get("children", [])) - med) > tol for m in mem):
            continue
        # 同组容器必须同尺寸（宽高各自在 ±10% 内）：同名归并会把「组 11」这种整块灰槽(233x103)和
        # 单个加成格「组 288」(104x107) 算成一组，不卡尺寸会生成错位的 gridList 并把灰槽吞掉
        ews = sorted(extent(m)[2] - extent(m)[0] for m in mem)
        ehs = sorted(extent(m)[3] - extent(m)[1] for m in mem)
        mw, mh = ews[len(ews) // 2], ehs[len(ehs) // 2]
        if any(abs((extent(m)[2] - extent(m)[0]) - mw) > max(6, 0.1 * mw) or
               abs((extent(m)[3] - extent(m)[1]) - mh) > max(6, 0.1 * mh) for m in mem):
            continue
        ms = sorted(mem, key=lambda n: (n.get("y", 0), n.get("x", 0)))
        rows = []
        for m in ms:
            cy = extent(m)[1]
            if rows and abs(cy - rows[-1]["y"]) <= 8:
                rows[-1]["items"].append(m)
            else:
                rows.append({"y": cy, "items": [m]})
        for r in rows:
            r["items"].sort(key=lambda n: extent(n)[0])
        cols = max(len(r["items"]) for r in rows)
        if cols <= 1:
            minxs = [extent(r["items"][0])[0] for r in rows]
            if max(minxs) - min(minxs) > 10:
                continue
            hs = [extent(r["items"][0])[3] - extent(r["items"][0])[1] for r in rows]
            if max(hs) - min(hs) > max(8, 0.08 * sorted(hs)[len(hs) // 2]):
                continue
            if len(rows) >= 2:
                ys = [extent(r["items"][0])[1] for r in rows]
                diffs = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
                if len(diffs) >= 2:
                    m = sum(diffs) / len(diffs)
                    if any(abs(d - m) > max(3, m * 0.08) for d in diffs):
                        continue
        else:
            if len(set(len(r["items"]) for r in rows)) != 1:
                continue
            bad = False
            for r in rows:
                xs = [extent(m)[0] for m in r["items"]]
                if len(xs) >= 2:
                    diffs = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)]
                    avg = sum(diffs) / len(diffs)
                    if max(diffs) - min(diffs) > max(3, avg * 0.08):
                        bad = True
                        break
            if bad:
                continue
        groups.append({"base": base, "rows": rows, "members": mem, "done": False})
    return groups


class Ctx:
    def __init__(self, atlas, grid_db, bg_rules, use_grid=True, project=None, search=None, copy_found=False, found_dir=None):
        self.atlas = atlas
        self.grid_db = grid_db
        self.bg_rules = bg_rules
        self.use_grid = use_grid
        self.project = project
        self.search = search
        self.copy_found = copy_found
        self.found_dir = found_dir or "atlas/_found"
        self._pf_uuid = {}
        self._pf_def = {}
        self.preview_path = None
        self._preview = None
        self.facts = None          # project_facts.load()：工程真实用法统计（脚本/prefab/红点皮肤）
        self.reddot_names = set()  # 模型通过 --reddot 指定要挂 Reddot.ts 的按钮（层名或切图基名）
        self.siblings = []         # 当前兄弟 raw 节点（供 Button 吸收同区域的文本层）
        self.absorbed = set()      # 已被 Button 吸收的 raw 文本节点 id
        self.origin = (0, 0)       # 当前画板在拼接 preview.png 中的偏移 (left, top)
        self.board = (720, 1280)   # 当前画板尺寸（preview 裁切兜底时限制在画板矩形内）
        self.cover_missing = False # --cover-missing：缺失位图从 preview.png 裁出当视觉占位

    def preview(self):
        """设计稿整板预览图（用于判断双态按钮当前是选中/未选中态）。"""
        if self._preview is None:
            self._preview = False
            if self.preview_path:
                try:
                    from PIL import Image
                    self._preview = Image.open(self.preview_path).convert("RGB")
                except Exception:
                    self._preview = False
        return self._preview or None

    def prefab_uuid(self, rel):
        """工程 prefab（.lh）的 uuid，从 <assets>/<rel>.meta 读；不存在返回 None。"""
        if not rel or not self.project:
            return None
        if rel not in self._pf_uuid:
            p = os.path.join(self.project, "assets", rel.replace("/", os.sep) + ".meta")
            try:
                self._pf_uuid[rel] = json.load(open(p, encoding="utf-8")).get("uuid")
            except Exception:
                self._pf_uuid[rel] = None
        return self._pf_uuid[rel]

    def prefab_def(self, rel):
        """读工程 prefab(.lh)，返回 {root, nodes:[{id,name,type,...,x,y,w,h,cx,cy,text,label,skin}], by_name}；读不到返回 None。"""
        if rel in self._pf_def:
            return self._pf_def[rel]
        pd = None
        try:
            path = os.path.join(self.project, "assets", rel.replace("/", os.sep))
            with open(path, encoding="utf-8") as f:
                root = json.load(f)
            nodes, by_name = [], {}

            def walk(n, ox, oy, depth):
                if depth > 8:
                    return
                x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
                w, h = n.get("width", 0) or 0, n.get("height", 0) or 0
                ax, ay = n.get("anchorX", 0) or 0, n.get("anchorY", 0) or 0
                lx, ly = ox + x - w * ax, oy + y - h * ay
                it = {"id": n.get("_$id"), "name": n.get("name"), "type": n.get("_$type"),
                      "text": n.get("text"), "label": n.get("label"), "skin": n.get("skin"),
                      "x": lx, "y": ly, "w": w, "h": h, "cx": lx + w / 2.0, "cy": ly + h / 2.0,
                      "raw": n}
                nodes.append(it)
                if n.get("name") and n.get("name") not in by_name:
                    by_name[n.get("name")] = it
                for c in n.get("_$child") or []:
                    if c.get("_$override"):
                        continue
                    walk(c, lx, ly, depth + 1)

            for c in root.get("_$child") or []:
                walk(c, 0, 0, 0)
            pd = {"root": root, "nodes": nodes, "by_name": by_name}
        except Exception:
            pd = None
        self._pf_def[rel] = pd
        return pd

    def resolve_overrides(self, rel, raw_list):
        """把规则/自动填充里按子节点名写的 overrides 解析成 .lh 的 {"_$override": <id>, ...props} 列表。"""
        if not raw_list:
            return []
        pd = self.prefab_def(rel)
        if not pd:
            return []
        merged, order = {}, []
        for ov in raw_list:
            tgt = ov.get("target")
            node = pd["by_name"].get(tgt)
            if not node or not node.get("id"):
                continue
            oid = node["id"]
            if oid not in merged:
                merged[oid] = {"_$override": oid}
                order.append(oid)
            for k, v in ov.items():
                if k != "target":
                    merged[oid][k] = v
        return [merged[i] for i in order]

    def import_found(self, src):
        """把素材目录里找到的图拷到 <project>/assets/<found_dir>/，返回相对 assets 的 skin 路径。"""
        if not self.project:
            return None
        d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep))
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, os.path.basename(src))
        try:
            if not os.path.exists(dst) or os.path.getsize(dst) != os.path.getsize(src):
                shutil.copy2(src, dst)
        except Exception:
            return None
        return self.found_dir.rstrip("/") + "/" + os.path.basename(src)

    def clean_cover_dir(self):
        """不带 --cover-missing 重跑时，清掉上次 --cover-missing 留下的 preview 裁切占位图
        （assets/<found_dir>/_pv/_pv_*.png 及其 .meta），避免占位图残留进工程 atlas。返回删掉的 png 数。"""
        if not self.project:
            return 0
        d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep), "_pv")
        if not os.path.isdir(d):
            return 0
        n = 0
        try:
            names = os.listdir(d)
        except Exception:
            return 0
        for fn in names:
            if not fn.startswith("_pv_"):
                continue
            if fn.endswith(".png"):
                n += 1
            if fn.endswith((".png", ".png.meta")):
                try:
                    os.remove(os.path.join(d, fn))
                except Exception:
                    pass
        try:
            if not os.listdir(d):
                os.rmdir(d)
        except Exception:
            pass
        return n

    def cover_crop(self, n, w, h):
        """--cover-missing：缺失位图从整板 preview.png 裁出当占位图（存 assets/<found_dir>/_pv/）。
        只用于视觉对照/占位：裁出来的是设计稿最终画面，字/头像/按钮都已烤进图里，不可直接上线。
        按画板矩形裁剪（超出画板的部分不裁，避免裁到相邻画板）。
        返回 (相对 assets 的 skin, x, y, w, h) 或 None。"""
        if not (self.cover_missing and self.project):
            return None
        prev = self.preview()
        if prev is None:
            return None
        ox, oy = self.origin
        aw, ah = self.board
        x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
        x0, y0 = max(0.0, x), max(0.0, y)
        x1, y1 = min(aw, x + w), min(ah, y + h)
        if x1 - x0 < 1 or y1 - y0 < 1:
            return None
        px0, py0, px1, py1 = int(round(ox + x0)), int(round(oy + y0)), int(round(ox + x1)), int(round(oy + y1))
        if px1 > prev.width or py1 > prev.height or px0 < 0 or py0 < 0:
            return None
        im = prev.crop((px0, py0, px1, py1))
        buf = io.BytesIO()
        im.save(buf, "PNG")
        data = buf.getvalue()
        tag = hashlib.md5(data).hexdigest()[:8]
        slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "", str(n.get("name") or "")) or "layer"
        fn = "_pv_%s_%dx%d_%s.png" % (slug[:20], im.width, im.height, tag)
        try:
            d = os.path.join(self.project, "assets", self.found_dir.replace("/", os.sep), "_pv")
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, fn)
            if not os.path.exists(dst):
                with open(dst, "wb") as f:
                    f.write(data)
        except Exception:
            return None
        return self.found_dir.rstrip("/") + "/_pv/" + fn, x0, y0, im.width, im.height


def _parent_info(parent):
    if not parent:
        return {}
    d = {"parent": parent.get("name"), "parent_w": parent.get("w"), "parent_h": parent.get("h")}
    if parent.get("anc"):
        d["anc"] = parent["anc"]
    return d


def _main_image(n):
    """容器的「主图」：子层里宽度 ≥ 容器宽 90% 的图像层中面积最大的那张；返回 (规整基名, 宽) 或 None。"""
    ex = extent(n)
    cw = ex[2] - ex[0]
    best = None
    for c in n.get("children") or []:
        if c.get("type") not in ("unknown", "image"):
            continue
        ce = extent(c)
        w, h = ce[2] - ce[0], ce[3] - ce[1]
        if cw <= 0 or w < 0.9 * cw:
            continue
        if best is None or w * h > best[0]:
            best = (w * h, norm_base(str(c.get("name") or "")), w)
    return (best[1], best[2]) if best else None


def find_vstack_groups(nodes, exclude_ids=None):
    """变高纵向 List：item 高度不必完全相同——判据按主人定的「item 主图是不是同一张 + 连续排布」：
    同宽、同左、上下不重叠、相邻间隔一致（0..24px）、主图（整宽底图）规整名相同的多个 container → 一个垂直 List。"""
    exclude_ids = exclude_ids or set()
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children") and id(n) not in exclude_ids]
    buckets = defaultdict(list)
    for n in conts:
        mi = _main_image(n)
        if not mi:
            continue
        ex = extent(n)
        w = ex[2] - ex[0]
        buckets[(mi[0], int(round(w)), int(round(ex[0])))].append(n)
    out = []
    for (mk, w, x), mem in buckets.items():
        if len(mem) < 2:
            continue
        mem.sort(key=lambda n: extent(n)[1])
        runs, cur, gaps = [], [mem[0]], []
        for n in mem[1:]:
            pb = extent(cur[-1])[3]
            y = extent(n)[1]
            gap = y - pb
            ok = -2 <= gap <= 24 and (not gaps or abs(gap - gaps[0]) <= 4)
            if ok:
                gaps.append(gap)
                cur.append(n)
            else:
                runs.append(cur)
                cur, gaps = [n], []
        runs.append(cur)
        for run in runs:
            if len(run) >= 2:
                out.append({"members": run, "base": mk, "gap": gaps[0] if gaps else 0})
    return out


def merge_contained_stacks(nodes):
    """两组纵向等距叠套的 container（同一行：内层整个落在该行外层 bbox 里，行数相同、行距/间隔一致）
    → 合并为一行一个 container（raw 上层在前：内层 children 放前面 + 外层 children），外层原位置替换。
    典型：排行榜行 = 行底「组 253」+ 玩家信息「组 284」（View01）。"""
    conts = [n for n in nodes if n.get("type") == "container" and n.get("children")]
    if len(conts) < 2:
        return nodes, set()
    buckets = defaultdict(list)
    for n in conts:
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if w <= 0 or h <= 0:
            continue
        buckets[(int(round(w)), int(round(h)), int(round(ex[0])))].append(n)
    stacks = []
    for k, mem in buckets.items():
        if len(mem) < 2:
            continue
        mem = sorted(mem, key=lambda n: extent(n)[1])
        ys = [extent(m)[1] for m in mem]
        pitch = ys[1] - ys[0]
        h = k[1]
        if pitch <= h - 1 or pitch - h > max(24, 0.35 * h):   # 行高可不同：内层 94 高行距 122（gap 28）也要认
            continue
        if any(abs((ys[i + 1] - ys[i]) - pitch) > 4 for i in range(len(ys) - 1)):
            continue
        stacks.append({"mem": mem, "gap": pitch - h, "pitch": pitch, "area": k[0] * k[1],
                       "ys": [e for e in ys]})
    if len(stacks) < 2:
        return nodes, set()
    merged_of = {}     # id(outer) -> merged node
    removed = set()    # id(inner)
    alive = list(stacks)
    changed = True
    while changed:
        changed = False
        alive = [st for st in alive if any(id(m) not in removed for m in st["mem"])]
        for i in range(len(alive)):
            for j in range(len(alive)):
                if i == j:
                    continue
                A, B = alive[i], alive[j]
                if A["area"] <= B["area"] or len(A["mem"]) != len(B["mem"]):
                    continue
                # 行高可不同（外层 116 / 内层 94），叠套判据看行距一致 + 每行内层落在该行外层里
                if abs(A.get("pitch", 0) - B.get("pitch", 0)) > 2:
                    continue
                if any(id(m) in removed for m in A["mem"]) or any(id(m) in removed for m in B["mem"]):
                    continue
                ok = True
                for a, b in zip(A["mem"], B["mem"]):
                    ea, eb = extent(a), extent(b)
                    if not (eb[0] >= ea[0] - 4 and eb[1] >= ea[1] - 4 and eb[2] <= ea[2] + 4 and eb[3] <= ea[3] + 4):
                        ok = False
                        break
                    # 纵向叠套行（不是并排两格）：内层在外层的横向中部/内部且没盖满整行高也算，但必须纵向重叠大
                    if _rinter(ea, eb) < 0.8 * _rarea(eb):
                        ok = False
                        break
                if not ok:
                    continue
                for a, b in zip(A["mem"], B["mem"]):
                    mn = dict(a)
                    mn["_merge_key"] = id(a)
                    mn["children"] = list(b.get("children") or []) + list(a.get("children") or [])
                    merged_of[id(a)] = mn
                    removed.add(id(b))
                # A 变成新栈（merged nodes 替换）；B 已消耗
                A["mem"] = [merged_of.get(id(m), m) for m in A["mem"]]
                for m in A["mem"]:
                    pass
                changed = True
                break
            if changed:
                break
    if not merged_of:
        return nodes, set()
    out = []
    for n in nodes:
        if id(n) in removed:
            continue
        out.append(merged_of.get(id(n), n))
        # 被替换的栈成员 id 已失效：merged_of 以原 id 为键，需同 id 映射
    return out, removed


def absorb_inside_rows(nodes):
    """合并行（带 _merge_key 的 container）之外、整层落在某行 bbox 内的根层小层（名次徽章/数字/角标）
    → 吸进该行 children 最前（raw 上层在前），成为 item 的一部分（运行时按该行数据换图/文字）。"""
    rows = [n for n in nodes if n.get("_merge_key") is not None and n.get("type") == "container"]
    if not rows:
        return nodes, set()
    removed = set()
    for n in nodes:
        if n.get("_merge_key") is not None or n.get("type") == "container":
            continue
        en = extent(n)
        if en[2] - en[0] <= 0 or en[3] - en[1] <= 0 or (en[2] - en[0]) * (en[3] - en[1]) > 0.25 * 720 * 1280:
            continue                                     # 整屏底图/大浮层不吸
        for r in rows:
            er = extent(r)
            if en[0] >= er[0] - 2 and en[1] >= er[1] - 2 and en[2] <= er[2] + 2 and en[3] <= er[3] + 2:
                r["children"] = [n] + list(r.get("children") or [])
                r.setdefault("_absorbed", []).append(str(n.get("name")))   # 记账：行内动态层（模板只留首行那份，其余行是同槽位变体）
                removed.add(id(n))
                break
    if not removed:
        return nodes, set()
    return [n for n in nodes if id(n) not in removed], removed


def find_flat_rows(nodes, exclude_ids=None):
    """识别「平铺散层」构成的等距列表：设计稿常把每行压成一张 550x153 位图（组 1 拷贝 9~12），
    而按钮/次数/价格等是同层散落的小图层，没有包在每行 container 里。find_groups 只认 container，
    这里按「同基名 + 同尺寸 + 同 x + 等距 y」找行锚点，再把每行覆盖范围内的散层收进该行。
    伴生层必须整个落在行带内（不能把整屏背景/弹窗底图这些中心恰好靠近行中心的大图层吞进来）。
    同几行既被行背景容器、又被行内容容器命中时只保留覆盖更全的那组（面积大的 = 带底框的那组）。"""
    exclude_ids = exclude_ids or set()
    cands = [n for n in nodes if n.get("type") in ("unknown", "image", "container")
             and (n.get("width") or 0) >= 200 and (n.get("height") or 0) >= 80 and id(n) not in exclude_ids]
    by = defaultdict(list)
    for n in cands:
        by[(norm_base(n.get("name", "")), num(n.get("width", 0)), num(n.get("height", 0)))].append(n)
    cand_out = []
    for (base, w, h), mem in by.items():
        if len(mem) < 3:
            continue
        ms = sorted(mem, key=lambda n: (n.get("y", 0), n.get("x", 0)))
        xs = [extent(n)[0] for n in ms]
        ys = [extent(n)[1] for n in ms]
        if max(xs) - min(xs) > 10:
            continue
        diffs = [ys[i + 1] - ys[i] for i in range(len(ys) - 1)]
        pitch = sum(diffs) / len(diffs)
        if pitch <= h + 2 or any(abs(d - pitch) > max(3, pitch * 0.08) for d in diffs):
            continue
        x0, y0 = xs[0], ys[0]
        mid = {id(m) for m in ms}
        companions = [[] for _ in ms]
        for n in nodes:
            if id(n) in mid or id(n) in exclude_ids:
                continue
            ex = extent(n)
            # 整层必须落在某一行带内（左右 ±10、上下 ±6），大底盘/整屏图不会被误收
            if ex[2] < x0 - 10 or ex[0] > x0 + w + 10:
                continue
            i = min(range(len(ms)), key=lambda z: abs((ex[1] + ex[3]) / 2.0 - (ys[z] + h / 2.0)))
            if ys[i] - 6 <= ex[1] and ex[3] <= ys[i] + h + 6:
                companions[i].append(n)
        members = list(ms) + [n for cs in companions for n in cs]
        cand_out.append({"base": base, "rows": ms, "template": ms[0],
                         "template_companions": companions[0], "members": members,
                         "w": w, "h": h, "pitch": pitch, "done": False})
    # 去重：面积大的组优先（带底框的整行），它的成员集合已覆盖的面积小的那组丢弃
    cand_out.sort(key=lambda g: -(g["w"] * g["h"]))
    out, taken = [], set()
    for g in cand_out:
        if any(id(r) in taken for r in g["rows"]):
            continue
        out.append(g)
        for m in g["members"]:
            taken.add(id(m))
    return out


def make_vlist(g, ox, oy, used, stats, ctx, parent=None):
    """变高纵向 List：itemRender 模板 = 第 1 个 container 的内容（Box 尺寸取其高度，运行时按数据改 item 高度）。"""
    mem = g["members"]
    tpl = mem[0]
    tx, ty = extent(tpl)[0], extent(tpl)[1]
    tw, th = extent(tpl)[2] - tx, extent(tpl)[3] - ty
    totalH = extent(mem[-1])[3] - ty
    extras, _vn = merge_row_variants(tpl.get("children", []), mem[1:], (tx, ty, tx + tw, ty + th), stats, "r1x%d" % len(mem))
    # raw 列表是「上层在前」（convert_children 会 reversed 成绘制序）；并进来的状态元素要画在行底图等之上 → 放最前
    item_kids = convert_children(extras + list(tpl.get("children") or []), tx, ty, stats, ctx,
                                 {"name": "List", "w": num(tw), "h": num(th)})
    item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                     "width": num(tw), "height": num(th)}, "children": item_kids}
    props = {"name": dedup(used, "rowList"), "x": num(tx - ox), "y": num(ty - oy),
             "width": num(tw), "height": num(totalH),
             "repeatX": 1, "repeatY": len(mem), "spaceX": 0, "spaceY": num(g["gap"]),
             "scrollType": 2, "_comp": ITEM_LIST_COMP}
    hs = [num(extent(m)[3] - extent(m)[1]) for m in mem]
    stats["lists"].append("%s %s r1x%d %dx%d 变高[%s]" % (props["name"], g["base"], len(mem), num(tw), num(totalH), ",".join(str(h) for h in hs)))
    return {"type": "List", "props": props, "children": [item]}


def make_flat_list(f, ox, oy, used, stats, ctx, parent=None):
    """把 find_flat_rows 的结果生成 List：itemRender 用第 1 行的图标/底条/按钮/文本，
    repeatY = 行数、spaceY = 行距 - 行高（与工程 LimitGiftView.giftList 的 spaceY=7 同写法）。"""
    rows = f["rows"]
    tpl, comps = f["template"], f["template_companions"]
    w, h, pitch = f["w"], f["h"], f["pitch"]
    x, y = extent(tpl)[0], extent(tpl)[1]
    li = list_item_rule(f["base"], w, h, raw_name=tpl.get("name"))
    li_uuid = ctx.prefab_uuid(li.get("prefab") or "") if li else None
    if li and li_uuid:
        # 行模板命中工程已有列表项 prefab（如 限时礼包行 = LimitGiftItem.lh）：itemRender 直接用 prefab 实例
        pname = li.get("name_en") or os.path.splitext(os.path.basename(li["prefab"]))[0]
        item = {"type": "Prefab", "prefab": li_uuid, "prefab_path": li["prefab"],
                "props": {"name": pname, "x": 0, "y": 0, "width": num(w), "height": num(h)}}
        # 第 1 行模板里的文本（礼包名/次数/领取…）填进 prefab 占位 Label/Button，静态预览就能看到设计稿内容
        tpl_kids = (tpl.get("children") or []) if tpl.get("type") == "container" else []
        texts = [n for n in (list(tpl_kids) + list(comps)) if n.get("type") == "text"]
        ovs_raw, _used_txt = fill_text_overrides(ctx, li["prefab"], texts, x, y)
        ovs = ctx.resolve_overrides(li["prefab"], ovs_raw)
        if ovs:
            item["overrides"] = ovs
        stats["prefab"].append("%s(itemRender) <- %s" % (pname, li["prefab"]))
    else:
        item_parent = {"name": "List", "w": num(w), "h": num(h)}
        kids = []
        if tpl.get("type") == "container":
            kids += convert_children(tpl.get("children", []), x, y, stats, ctx, item_parent)
        else:
            c = make_node(tpl, x, y, used, stats, ctx, item_parent)
            if c:
                kids.append(c)
        for comp in comps:
            c = make_node(comp, x, y, used, stats, ctx, item_parent)
            if c:
                kids.append(c)
        item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                         "width": num(w), "height": num(h)}, "children": kids}
    totalH = pitch * (len(rows) - 1) + h
    props = {"name": dedup(used, "rowList"), "x": num(x - ox), "y": num(y - oy),
             "width": num(w), "height": num(totalH),
             "repeatX": 1, "repeatY": len(rows), "spaceX": 0, "spaceY": num(pitch - h),
             "scrollType": 2, "_comp": ITEM_LIST_COMP}
    stats["lists"].append("%s %s r1x%d %dx%d" % (props["name"], f["base"] or "(num)", len(rows), num(w), num(totalH)))
    return {"type": "List", "props": props, "children": [item]}


def _prefab_name(rule):
    return rule.get("name") or os.path.splitext(os.path.basename(rule.get("prefab", "")))[0]


def _text_center(n):
    return (n.get("x", 0) + (n.get("width", 0) or 0) / 2.0, n.get("y", 0) + (n.get("height", 0) or 0) / 2.0)


def fill_text_overrides(ctx, rel, texts, ox, oy):
    """用设计稿的文本层填 prefab 里留给运行时赋值的占位 Label / Button 文案（方便开发时静态预览）。
    texts: raw 文本节点（绝对坐标）；ox,oy: prefab 实例左上角。返回 (raw_overrides, 已匹配文本节点 id 集合)。"""
    pd = ctx.prefab_def(rel)
    if not pd or not texts:
        return [], set()
    targets = []
    for nd in pd["nodes"]:
        if nd["type"] == "Label" and nd.get("text") in ("", None, "Label", "label", "Title", "title"):
            targets.append((nd, "label"))
        elif nd["type"] == "Button" and nd.get("label") in ("", None, "Title", "label"):
            targets.append((nd, "button"))
    pairs = []
    for ti, t in enumerate(texts):
        cx, cy = _text_center(t)
        rx, ry = cx - ox, cy - oy
        for nd, kind in targets:
            if kind == "button":
                inside = (nd["x"] - 12 <= rx <= nd["x"] + nd["w"] + 12 and nd["y"] - 12 <= ry <= nd["y"] + nd["h"] + 12)
                d = ((rx - nd["cx"]) ** 2 + (ry - nd["cy"]) ** 2) ** 0.5
                if inside or d <= 28:
                    pairs.append((d, ti, nd, kind))
            else:
                d = abs(rx - nd["cx"]) + abs(ry - nd["cy"])
                if d <= 75:
                    pairs.append((d, ti, nd, kind))
    pairs.sort(key=lambda x: x[0])
    used_t, used_n, ovs, matched = set(), set(), [], set()
    for d, ti, nd, kind in pairs:
        if ti in used_t or nd["name"] in used_n:
            continue
        used_t.add(ti)
        used_n.add(nd["name"])
        matched.add(id(texts[ti]))
        txt = (texts[ti].get("textStyle") or {}).get("text") or ""
        txt = txt.replace("\r\n", "\n").replace("\r", "\n").strip()
        if not txt:
            continue
        if kind == "button":
            ovs.append({"target": nd["name"], "label": txt})
        else:
            ovs.append({"target": nd["name"], "text": txt})
    return ovs, matched


def _det_hit(n, det, ctx, tol):
    if det.get("name") is not None and not _name_eq(n.get("name", ""), det["name"]):
        return False
    if det.get("skin") is not None:
        nm = clean_name(n.get("name", ""))
        if nm != det["skin"]:
            sk, _via = ctx.atlas.lookup(nm)
            if not sk or os.path.splitext(os.path.basename(sk))[0] != det["skin"]:
                return False
    w, h = n.get("width") or 0, n.get("height") or 0
    if det.get("w") is not None and abs(w - det["w"]) > tol:
        return False
    if det.get("h") is not None and abs(h - det["h"]) > tol:
        return False
    return True


def find_progress_binds(nodes, ctx):
    """进度条组件：同级里成对出现 `<底图>` 与 `<底图>$bar`（+ 覆盖其上的 `15/20` 文本）→ PanelProgressBar 预制体。
    按工程 BagFragmentItem.lh 的写法，用 overrides 改 bgImg/pbPl/pbImg/pbLb；静态预览把 pbPl 宽设成设计稿的已完成宽度。"""
    cfg = PREFAB_CFG.get("progress") or {}
    rel = cfg.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    if not uuid:
        return []
    suffix = cfg.get("suffix", "$bar")
    label_re = re.compile(cfg.get("label_re") or r"^\d+\s*/\s*\d+\s*%?$")
    out = []
    for bar in nodes:
        bn = clean_name(bar.get("name", ""))
        if not bn.endswith(suffix) or len(bn) <= len(suffix):
            continue
        base = bn[:-len(suffix)]
        bg = None
        for n in nodes:
            if n is bar or n.get("type") == "text":
                continue
            if clean_name(n.get("name", "")) == base:
                bg = n
                break
        if bg is None:
            continue
        bg_skin, _ = ctx.atlas.lookup(base)
        bar_skin, _ = ctx.atlas.lookup(bn)
        if not bg_skin or not bar_skin:
            continue
        gx, gy, gx2, gy2 = extent(bg)
        bx, by, bx2, by2 = extent(bar)
        gw, gh = gx2 - gx, gy2 - gy
        if gw <= 0 or gh <= 0:
            continue
        label = None
        for n in nodes:
            if n is bar or n is bg or n.get("type") != "text":
                continue
            txt = ((n.get("textStyle") or {}).get("text") or "").strip()
            if not label_re.match(txt):
                continue
            cx, cy = _text_center(n)
            if gx - 2 <= cx <= gx2 + 2 and gy - 2 <= cy <= gy2 + 2:
                label = n
                break
        absorbed = [bg, bar] + ([label] if label is not None else [])
        # 按工程真实用法（BagFragmentItem / CorpsAidAIView 等）：底图=外框尺寸；pbPl 贴内缩边（x,y）并设成设计稿已完成宽度；
        # pbImg 宽度给「内槽满宽」（运行时 set value 只改 pbPl.width，pbImg 不跟着变）；文本用设计稿 bbox 居中。
        ix, iy = num(bx - gx), num(by - gy)
        ih = num(by2 - by)
        iw_full = num(max(bx2 - bx, gw - 2 * ix))
        ovs = [
            {"target": "bgImg", "skin": bg_skin, "width": num(gw), "height": num(gh), "useSourceSize": False},
            {"target": "pbPl", "x": ix, "y": iy, "width": num(bx2 - bx), "height": ih},
            {"target": "pbImg", "skin": bar_skin, "width": iw_full, "height": ih, "useSourceSize": False},
        ]
        if label is not None:
            txt = ((label.get("textStyle") or {}).get("text") or "").strip()
            lx, ly, lx2, ly2 = extent(label)
            lw, lh = num(lx2 - lx), num(ly2 - ly)
            # 单行居中文案：x/y 按中心对齐到设计稿文本中心（Label fitContent 运行时会微调宽度，中心不变）
            ovs.append({"target": "pbLb", "text": txt,
                        "x": num((lx + lx2) / 2.0 - gx - lw / 2.0), "y": num((ly + ly2) / 2.0 - gy - lh / 2.0),
                        "width": lw, "height": lh, "fontSize": int(round((label.get("textStyle") or {}).get("size") or 20)),
                        "stroke": 1, "strokeColor": "#56575f"})
        out.append({"rule": {"id": "progress_bar"}, "uuid": uuid, "rel": rel, "name": cfg.get("name") or "bar",
                    "x": gx, "y": gy, "width": num(gw), "height": num(gh),
                    "absorbed": absorbed, "overrides": ovs, "done": False})
    return out


def find_head_binds(nodes, ctx, rule):
    """头像组件：头像框(如 img_mp_lan/img_zjm_txk) + 叠在框内的头像(如 img_wj_head*/head_*/角色头像) → CommonHeadItem 预制体。
    用 overrides 把框/头像贴图、位置、尺寸写进 prefab 的 img_zjm_txk2 / headImg，隐藏 prefab 里的等级/VIP/默认头像框。"""
    rel = rule.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel)
    if not uuid or not pd:
        return []
    fb = pd["by_name"].get(rule.get("frame_target"))
    hb = pd["by_name"].get(rule.get("head_target"))
    if not fb or not hb or not rule.get("frame_name_re") or not rule.get("head_name_re"):
        return []
    fre = re.compile(rule["frame_name_re"])
    hre = re.compile(rule["head_name_re"])
    out, claimed = [], set()
    for fr in nodes:
        nm = clean_name(fr.get("name", ""))
        if not fre.match(nm):
            continue
        fx, fy, fx2, fy2 = extent(fr)
        fw, fh = fx2 - fx, fy2 - fy
        if not (80 <= fw <= 140 and 80 <= fh <= 140):
            continue
        head = None
        for n in nodes:
            if n is fr or id(n) in claimed:
                continue
            hn = clean_name(n.get("name", ""))
            if not hre.match(hn):
                continue
            hw, hv = n.get("width") or 0, n.get("height") or 0
            if not (40 <= hw <= 130 and 40 <= hv <= 130):
                continue
            hx, hy = _text_center(n)
            if fx - 4 <= hx <= fx2 + 4 and fy - 4 <= hy <= fy2 + 4:
                head = n
                break
        if head is None or id(fr) in claimed or id(head) in claimed:
            continue
        claimed.add(id(fr))
        claimed.add(id(head))
        frame_skin, _ = ctx.atlas.lookup(nm)
        if not frame_skin:
            continue
        head_skin, _ = ctx.atlas.lookup(clean_name(head.get("name", "")))
        hx0, hy0, hx1, hy1 = extent(head)
        ox, oy = fx - fb["x"], fy - fb["y"]
        ovs = [
            {"target": fb["name"], "skin": frame_skin, "x": num(fb["x"]), "y": num(fb["y"]),
             "width": num(fw), "height": num(fh), "useSourceSize": False},
            {"target": hb["name"], "skin": head_skin or "", "x": num(hx0 - ox), "y": num(hy0 - oy),
             "width": num(hx1 - hx0), "height": num(hy1 - hy0), "useSourceSize": False},
        ]
        for hide in rule.get("hide") or ["quaImg", "frameImg", "lvBgImg", "vipBgImg"]:
            ovs.append({"target": hide, "visible": False})
        out.append({"rule": rule, "uuid": uuid, "rel": rel, "name": _prefab_name(rule),
                    "x": ox, "y": oy, "absorbed": [fr, head], "overrides": ovs, "done": False})
    return out


def find_star_rows(nodes, ctx, claimed):
    """横排等距的同尺寸 img_com_star -> HeroStarListItem 预制体实例（rules/prefab_rules.json 的 star_row）。
    人类写法：一个实例 + anchor 0.5 + scale=单星尺寸÷48，星数/星距用 overrides 调内部 listStar（repeatX/spaceX/width）。"""
    cfg = PREFAB_CFG.get("star_row") or {}
    rel = cfg.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel) if uuid else None
    if not uuid or not pd:
        return []
    lc = pd["by_name"].get(cfg.get("list_child"))
    if not lc or not lc.get("id"):
        return []
    skin = cfg.get("skin")
    if not skin:
        return []
    cands = []
    for n in nodes:
        if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
            continue
        nm = clean_name(n.get("name", ""))
        sk, _v = ctx.atlas.lookup(nm)
        if not sk:
            continue
        if os.path.splitext(os.path.basename(sk))[0] != skin:
            continue
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if w <= 0 or h <= 0 or w > 64 or h > 64:
            continue
        cands.append((n, ex, w, h))
    cands.sort(key=lambda t: (round((t[1][1] + t[1][3]) / 2.0), t[1][0]))
    out, used = [], set()
    for n, ex, w, h in cands:
        if id(n) in used:
            continue
        cy = (ex[1] + ex[3]) / 2.0
        peers = [(m, e, ww, hh) for (m, e, ww, hh) in cands
                 if id(m) not in used and abs((e[1] + e[3]) / 2.0 - cy) <= max(2.0, h * 0.2)
                 and abs(ww - w) <= 2 and abs(hh - h) <= 2]
        peers.sort(key=lambda t: t[1][0])
        runs, cur = [], [peers[0]]
        for a, b in zip(peers, peers[1:]):
            if b[1][0] - a[1][0] > w * 1.6:
                runs.append(cur)
                cur = [b]
            else:
                cur.append(b)
        runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            xs = [e[0] for _, e, _, _ in run]
            gaps = [xs[k + 1] - xs[k] for k in range(len(xs) - 1)]
            pitch = sum(gaps) / float(len(gaps))
            if pitch <= 0 or any(abs(g - pitch) > max(2.0, pitch * 0.12) for g in gaps):
                continue
            nstar = len(run)
            scale = round(w / 48.0, 4)
            spaceX = round(pitch / scale - 48.0, 2)
            tw_ = round(nstar * 48 + (nstar - 1) * spaceX, 2)
            cx = (xs[0] + xs[-1] + w) / 2.0
            cyy = run[0][1][1] + run[0][3] / 2.0
            members = [m for m, _, _, _ in run]
            for m in members:
                used.add(id(m))
                claimed.add(id(m))
            out.append({"rule": {"id": "star_row", "why": cfg.get("why", "")[:60]}, "uuid": uuid, "rel": rel,
                        "name": cfg.get("name") or "starList", "x": cx, "y": cyy, "width": tw_, "height": 48,
                        "props_extra": {"anchorX": 0.5, "anchorY": 0.5, "scaleX": scale, "scaleY": scale},
                        "overrides": [{"target": lc["name"], "repeatX": nstar, "spaceX": spaceX, "width": tw_}],
                        "absorbed": members, "done": False})
    return out


def find_button_binds(nodes, ctx, claimed):
    """通用按钮皮肤 -> Button1/Button2 预制体实例（rules/prefab_rules.json 的 buttons）。
    人类写法：实例 x,y 取按钮中心 + anchor 0.5；按钮文字用 overrides 写进内部 btn.label/labelSize/labelColors；
    红点由模型 --reddot 点名时挂到 prefab 实例的 _$comp（BtnSummon/btnAct 就是这样写的）。"""
    out = []
    for rule in PREFAB_CFG.get("buttons", []):
        rel = rule.get("prefab") or ""
        uuid = ctx.prefab_uuid(rel)
        pd = ctx.prefab_def(rel) if uuid else None
        if not uuid or not pd:
            continue
        rw, rh = pd["root"].get("width") or 0, pd["root"].get("height") or 0
        skin = rule.get("skin")
        for n in nodes:
            if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
                continue
            nm = clean_name(n.get("name", ""))
            sk, _v = ctx.atlas.lookup(nm)
            if not sk or os.path.splitext(os.path.basename(sk))[0] != skin:
                continue
            ex = extent(n)
            w, h = ex[2] - ex[0], ex[3] - ex[1]
            if w < 60 or h < 30:
                continue
            cx, cy = (ex[0] + ex[2]) / 2.0, (ex[1] + ex[3]) / 2.0
            extra = {"anchorX": 0.5, "anchorY": 0.5}
            if rw and abs(w - rw) > 1:
                extra["width"] = num(w)
            if rh and abs(h - rh) > 1:
                extra["height"] = num(h)
            absorbed = [n]
            ovs = []
            hit = find_button_label(ctx, n, w, h)
            if hit:
                tnode, txt, fsize, col = hit
                ctx.absorbed.add(id(tnode))
                absorbed.append(tnode)
                lc = rule.get("label_child") or "btn"
                ovs.append({"target": lc, "label": txt, "labelSize": fsize})
                if col:
                    ovs.append({"target": lc, "labelColors": "%s,%s,%s" % (col, col, col)})
            if skin in (ctx.reddot_names or set()) or nm in (ctx.reddot_names or set()):
                extra["_comp"] = [_fact_script(ctx, "reddot")]
            for m in absorbed:
                claimed.add(id(m))
            out.append({"rule": {"id": "button_prefab:" + skin, "why": rule.get("why", "")[:60]}, "uuid": uuid,
                        "rel": rel, "name": nm or skin, "x": cx, "y": cy,
                        "props_extra": extra, "absorbed": absorbed, "overrides": ovs, "done": False})
    return out


def find_cost_binds(nodes, ctx, claimed):
    """消耗显示：小图标(≤56×56) + 紧挨着的数量文本（10万/54万、1200…）→ CostIconText 预制体（icon + decLb）。
    人类写法（FairnessTalentView/FairnessSummonView 的 costItem）：实例放消耗位，图标 skin 与数量写 overrides。"""
    rule = PREFAB_CFG.get("cost") or {}
    rel = rule.get("prefab") or ""
    uuid = ctx.prefab_uuid(rel)
    pd = ctx.prefab_def(rel) if uuid else None
    if not uuid or not pd:
        return []
    ic, tc = rule.get("icon_child") or "icon", rule.get("text_child") or "decLb"
    if ic not in pd["by_name"] or tc not in pd["by_name"]:
        return []
    maxi = rule.get("icon_max", 56)
    tre = re.compile(rule.get("text_re") or r"^\d[\d.,]*万?(/\d[\d.,]*万?)?$")
    icons = []
    for n in nodes:
        if id(n) in claimed or n.get("type") not in ("unknown", "image", "shape"):
            continue
        ex = extent(n)
        w, h = ex[2] - ex[0], ex[3] - ex[1]
        if not (20 <= w <= maxi and 20 <= h <= maxi):
            continue
        nm = clean_name(n.get("name", ""))
        if any(nm.startswith(pre) for pre in ASSET_RULES["icon_exclude_prefix"]):
            continue
        icons.append((n, ex))
    out, used = [], set()
    for t in nodes:
        if id(t) in claimed or t.get("type") != "text":
            continue
        ts = t.get("textStyle") or {}
        txt = (ts.get("text") or "").strip()
        if not tre.match(txt):
            continue
        tx0, ty0, tx1, ty1 = extent(t)
        tcy = (ty0 + ty1) / 2.0
        best = None
        for n, ex in icons:
            if id(n) in used or ex[0] > tx0 + 4 or ex[2] < tx0 - 18:
                continue
            if not (ex[1] - 4 <= tcy <= ex[3] + 4):
                continue
            gap = tx0 - ex[2]
            if -4 <= gap <= 18:
                d = abs((ex[1] + ex[3]) / 2.0 - tcy) + gap
                if best is None or d < best[0]:
                    best = (d, n, ex)
        if best is None:
            continue
        _, inode, iex = best
        used.add(id(inode))
        claimed.add(id(inode))
        claimed.add(id(t))
        ovs = []
        sk, _v = ctx.atlas.lookup(clean_name(inode.get("name", "")))
        if sk:
            ovs.append({"target": ic, "skin": sk, "useSourceSize": False})
        col = (ts.get("color") or "").lower()
        ov = {"target": tc, "text": txt, "fontSize": int(round(ts.get("size") or 22))}
        if col:
            ov["color"] = col
        ovs.append(ov)
        out.append({"rule": {"id": "cost_icon_text", "why": rule.get("why", "")[:60]}, "uuid": uuid, "rel": rel,
                    "name": rule.get("name") or "costItem", "x": iex[0], "y": round(tcy - 20.0, 2),
                    "absorbed": [inode, t], "overrides": ovs, "done": False})
    return out


def find_prefab_binds(nodes, ctx):
    """在兄弟节点里找公共 prefab 的触发特征（rules/prefab_rules.json 的 bind / progress / kind=head_cluster）：
    detect 里每一项都要在同级找到一个对得上的层（名字+尺寸 / 切图名）；命中后 absorb 列出的层换成 prefab 实例节点，
    并用 overrides 填入设计值（进度、文本、头像贴图等）。"""
    out = []
    claimed = set()
    for rule in PREFAB_CFG.get("bind", []):
        rel = rule.get("prefab") or ""
        uuid = ctx.prefab_uuid(rel)
        if not uuid:
            continue
        if rule.get("kind") == "head_cluster":
            for b in find_head_binds(nodes, ctx, rule):
                if any(id(m) in claimed for m in b["absorbed"]):
                    continue
                for m in b["absorbed"]:
                    claimed.add(id(m))
                out.append(b)
            continue
        dets = rule.get("detect") or []
        if not dets:
            continue
        matched, ids, ok = [], set(), True
        for det in dets:
            tol = det.get("tol", 3)
            hit = None
            for n in nodes:
                if id(n) in ids or id(n) in claimed:
                    continue
                if not _det_hit(n, det, ctx, tol):
                    continue
                hit = n
                break
            if hit is None:
                ok = False
                break
            ids.add(id(hit))
            matched.append(hit)
        if not ok:
            continue
        anames = rule.get("absorb") or [d.get("name") for d in dets]
        detnames = {re.sub(r"\s+", "", str(d.get("name") or "")) for d in dets}
        absorbed = []
        for n in nodes:
            raw = str(n.get("name") or "")
            rn = clean_name(raw)
            if not any(_name_eq(raw, an) or re.fullmatch(re.escape(clean_name(an)) + r"\d*", rn) for an in anames):
                continue
            # detect 重名的层只吸收真正命中的那个，避免误伤
            if re.sub(r"\s+", "", raw) in detnames and id(n) not in ids:
                continue
            absorbed.append(n)
        place = rule.get("place") or {}
        if "x" in place and "y" in place:
            x, y = place["x"], place["y"]
        else:
            src = None
            for n in absorbed + matched:
                if _name_eq(n.get("name", ""), place.get("from", "")):
                    src = n
                    break
            if src is None:
                src = matched[0]
            ex = extent(src)
            x, y = ex[0] + place.get("dx", 0), ex[1] + place.get("dy", 0)
        if any(id(m) in claimed for m in absorbed + matched):
            continue
        b = {"rule": rule, "uuid": uuid, "rel": rel, "name": _prefab_name(rule),
             "x": x, "y": y, "absorbed": absorbed, "matched": matched, "overrides": [], "done": False}
        if rule.get("size_from_detect"):
            ex = extent(matched[0])
            b["width"], b["height"] = num(ex[2] - ex[0]), num(ex[3] - ex[1])
        if rule.get("fill_text"):
            region = extent(matched[0])
            texts = []
            for n in nodes:
                if id(n) in ids or n.get("type") != "text":
                    continue
                cx, cy = _text_center(n)
                if region[0] <= cx <= region[2] and region[1] <= cy <= region[3]:
                    texts.append(n)
            ovs, used = fill_text_overrides(ctx, rel, texts, x, y)
            b["overrides"] += ovs
            absorbed += [n for n in texts if id(n) in used]
        if rule.get("override_bg") and b.get("width"):
            b["overrides"].append({"target": rule.get("bg_target") or "imgBg",
                                   "width": b["width"], "height": b["height"], "useSourceSize": False})
        for m in absorbed + matched:
            claimed.add(id(m))
        out.append(b)
    out += find_button_binds(nodes, ctx, claimed)
    out += find_cost_binds(nodes, ctx, claimed)
    out += find_star_rows(nodes, ctx, claimed)
    out += find_progress_binds([n for n in nodes if id(n) not in claimed], ctx)
    for b in out:
        if b["rule"].get("id") == "progress_bar":
            for m in b["absorbed"]:
                claimed.add(id(m))
    return out


def make_prefab_node(b, ox, oy, used, stats, ctx):
    nm = dedup(used, b["name"])
    stats["prefab"].append("%s <- %s" % (nm, b["rel"]))
    props = {"name": nm, "x": num(b["x"] - ox), "y": num(b["y"] - oy)}
    if b.get("width") is not None:
        props["width"] = num(b["width"])
    if b.get("height") is not None:
        props["height"] = num(b["height"])
    for k, v in (b.get("props_extra") or {}).items():
        props[k] = v
    node = {"type": "Prefab", "prefab": b["uuid"], "prefab_path": b["rel"], "props": props}
    ovs = ctx.resolve_overrides(b["rel"], b.get("overrides") or [])
    if ovs:
        node["overrides"] = ovs
    rule = b.get("rule") or {}
    stats.setdefault("decisions", []).append({
        "kind": "prefab", "node": nm, "prefab": b["rel"], "rule": rule.get("id") or "progress_bar",
        "absorbed": [m.get("name") for m in (b.get("absorbed") or []) if m is not None],
        "overrides": ["%s:%s" % (o.get("target"), ",".join(sorted(k for k in o if k != "target"))) for o in (b.get("overrides") or [])],
        "note": rule.get("why", "")[:60]})
    return node


def list_item_rule(base, w, h, tol=3, raw_name=None):
    """平铺行模板 -> 工程列表项 prefab。base 是 norm_base 后的基名（会去掉尾部数字，如 组 1 -> 组），
    所以同时用模板原始层名（clean_name 后）再比一次，规则里写的是设计稿里的真实层名。"""
    cands = [base]
    if raw_name:
        cands.append(clean_name(raw_name))
    for r in PREFAB_CFG.get("list_items", []):
        if not any(_name_eq(nm, r.get("name")) for nm in cands):
            continue
        if abs((w or 0) - r.get("w", -99)) <= tol and abs((h or 0) - r.get("h", -99)) <= tol:
            return r
    return None


def convert_children(raw_nodes, ox, oy, stats, ctx, parent=None):
    nodes = [n for n in raw_nodes if n.get("visible", True) and not _degenerate(n) and not _off_canvas(n)]
    # 递归进子容器时保留外层 absorption 状态，返回后恢复
    prev_siblings, prev_absorbed = getattr(ctx, "siblings", None), getattr(ctx, "absorbed", set())
    ctx.siblings = nodes
    ctx.absorbed = set()
    # 公共 prefab 自动装配：命中特征（如 顶部 693x124 / 元宝资源+铜钱资源 散件）的层换成 prefab 实例
    pbinds = find_prefab_binds(nodes, ctx)
    by_abs = {}
    for b in pbinds:
        # 触发层（matched）也算在内：prefab 实例落在「它所有组成层里 z 序最低的那层」的位置，
        # 否则触发层在底层、被吸收层在上层时整个 prefab 会被画到上层内容之上（盖住行列表等）
        for m in b["absorbed"] + list(b.get("matched") or []):
            by_abs[id(m)] = b
    ctx.prefab_absorbed = set(by_abs)   # 已被 prefab 吸收的层不再作为 Button.label 候选
    rest = [n for n in nodes if id(n) not in by_abs]
    rest, merged_removed = merge_contained_stacks(rest)
    rest, absorbed_rows = absorb_inside_rows(rest)
    if absorbed_rows:
        merged_removed = set(merged_removed) | absorbed_rows   # 被吸进行 item 的根层小层不再单独出节点
    # 合并后的行节点是新对象：主循环遍历用合并后的替换（被并掉的内层容器不再单独出节点）
    _nmap = {n.get("_merge_key"): n for n in rest if n.get("_merge_key") is not None}
    it_nodes = []
    for n in nodes:
        if id(n) in by_abs:
            it_nodes.append(n)
        elif id(n) in merged_removed:
            continue
        elif id(n) in _nmap:
            it_nodes.append(_nmap[id(n)])
        else:
            it_nodes.append(n)
    groups = find_groups(rest)

    def _grect(g):
        rs = [extent(m) for m in g["members"]]
        return (min(r[0] for r in rs), min(r[1] for r in rs), max(r[2] for r in rs), max(r[3] for r in rs))

    # v1.6.6 List 区域严禁多层叠加：候选 List 范围内压着不属于该组的兄弟层（如两卡之间的箭头、行间独立小层）
    # → 滚动时这些层不会跟着联动，不能做成 List，退回普通 Box 组
    kept_groups = []
    for g in groups:
        gr = _grect(g)
        mset = set(id(m) for m in g["members"])
        overlap = [n for n in rest if id(n) not in mset and _rinter(gr, extent(n)) > 16
                   and _rarea(extent(n)) < 0.9 * max(1, _rarea(gr))]
        if overlap:
            if stats is not None:
                stats["lists"].append("拒绝成 List(区域叠加): %s 被 %s 压住" % (
                    g["base"], "、".join(str(o.get("name")) for o in overlap[:3])))
            continue
        kept_groups.append(g)
    groups = kept_groups
    gid = {}
    consumed = set()
    for g in groups:
        for m in g["members"]:
            gid[id(m)] = g
            consumed.add(id(m))
    # 变高纵向 List（同宽/同左/间隔一致/主图同一张）——item 高度可以不同
    vgid = {}
    for g in find_vstack_groups([n for n in rest if id(n) not in consumed], exclude_ids=set(by_abs)):
        if any(id(m) in consumed for m in g["members"]):
            continue
        for m in g["members"]:
            vgid[id(m)] = g
            consumed.add(id(m))
    # 平铺散层列表：在常规 container 分组之外再识别一轮
    flat = find_flat_rows([n for n in rest if id(n) not in consumed], exclude_ids=set(by_abs))
    fid = {}
    flat_extra = set()
    for f in flat:
        # 只有行锚点 + 模板行伴生层参与「List 落位」；其它行的伴生层（第 2..N 行内容）整行收进 List 后不再单独生成，
        # 否则它们里 z 序最低的那个会把整个 List 拽到底层（被弹窗底图盖住）
        anchors = set(id(m) for m in f["rows"]) | set(id(m) for m in f["template_companions"])
        for m in f["members"]:
            if id(m) in anchors:
                fid[id(m)] = f
            else:
                flat_extra.add(id(m))
    used = set()
    out = []
    for n in reversed(it_nodes):
        if id(n) in ctx.absorbed or id(n) in flat_extra:
            continue
        b = by_abs.get(id(n))
        if b is not None:
            if not b["done"]:
                b["done"] = True
                node = make_prefab_node(b, ox, oy, used, stats, ctx)
                if node:
                    out.append((None, node))
            continue
        g = gid.get(id(n))
        if g is not None:
            if g["done"]:
                continue
            g["done"] = True
            node = make_list(g, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        vg = vgid.get(id(n))
        if vg is not None:
            if vg.get("done"):
                continue
            vg["done"] = True
            node = make_vlist(vg, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        f = fid.get(id(n))
        if f is not None:
            if f["done"]:
                continue
            f["done"] = True
            node = make_flat_list(f, ox, oy, used, stats, ctx, parent)
            if node:
                out.append((None, node))
            continue
        node = make_node(n, ox, oy, used, stats, ctx, parent)
        if node:
            out.append((id(n), node))
    # 文本层可能先于所属 Button 被遍历；统一在遍历结束后剔除被吸收的层
    res = [s for rid, s in out if rid is None or rid not in ctx.absorbed]
    ctx.siblings, ctx.absorbed = prev_siblings, prev_absorbed
    # 视觉上在一起的兄弟层自动收进 Box 组（底板吸收 / 托盘拆分 / 相交合并 / 行带）
    res = auto_group(res, ctx, stats)
    # v1.7.0：规格层的规则网格（4x2 格子 / 3x1 卡片…）就地提升为 gridList（模板合并各格状态特性）
    return promote_grids(res, stats)


def _ibox(n):
    """节点 bbox（绝对坐标）：raw 节点用 x/y/width/height。"""
    x, y = n.get("x", 0) or 0, n.get("y", 0) or 0
    w, h = n.get("width", 0) or 0, n.get("height", 0) or 0
    return (x, y, x + w, y + h)


def _isame_slot(a, b):
    """两个节点是否占据同一槽位（位置/尺寸近似，含轻微位移的缩放态变体）。"""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    aw, ah, bw, bh = ax1 - ax0, ay1 - ay0, bx1 - bx0, by1 - by0
    if aw <= 0 or ah <= 0 or bw <= 0 or bh <= 0:
        return False
    if abs((ax0 + ax1) / 2.0 - (bx0 + bx1) / 2.0) > 12 or abs((ay0 + ay1) / 2.0 - (by0 + by1) / 2.0) > 12:
        return False
    iw = min(ax1, bx1) - max(ax0, bx0)
    ih = min(ay1, by1) - max(ay0, by0)
    if iw <= 0 or ih <= 0:
        return False
    inter = iw * ih
    return inter / float(min(aw * ah, bw * bh)) >= 0.55 or inter / float(max(aw * ah, bw * bh)) >= 0.45


def _vkind(n):
    t = n.get("type")
    if t == "text":
        return "text"
    if t == "container":
        return "container"
    return "image"


_EFFECT_RE = re.compile(r"(色相|饱和度|色阶|曲线|亮度|对比度|Levels|Curves|Hue)", re.I)


def _vbase(nm):
    """变体归族键：去拷贝/缩放NN%/括号描述/尾数字、手滑下划线（img_phb_mq01缩放70% -> img_phb_mq）。"""
    x = re.sub(r"[_\s]+", "_", clean_name(nm or ""))
    x = re.sub(r"缩放\d+%?$", "", x)
    x = re.sub(r"\d+%$", "", x)
    return norm_base(x).lower()


def _compat(e, c):
    """同类同槽位但不同名的两个元素能否算同一元素的变体（不同状态皮肤/文本），而不是两个独立元素。"""
    k = e["kind"]
    n1 = str(e["node"].get("name") or "")
    n2 = str(c.get("name") or "")
    if k == "text":
        s1, s2 = e["node"].get("textStyle") or {}, c.get("textStyle") or {}
        return abs((s1.get("size") or 0) - (s2.get("size") or 0)) <= 2 and \
            (s1.get("color") or "").lower() == (s2.get("color") or "").lower()
    if k == "image":
        if n1.startswith("btn_") != n2.startswith("btn_"):
            return False                       # 按钮 vs 状态章/图标：同槽位不同状态元素（都要进模板）
        b1, b2 = e["rel"], c["_rel"]
        w1, h1, w2, h2 = b1[2] - b1[0], b1[3] - b1[1], b2[2] - b2[0], b2[3] - b2[1]
        return abs(w1 - w2) <= max(6, 0.12 * max(w1, w2)) and abs(h1 - h2) <= max(6, 0.12 * max(h1, h2))
    return False


def merge_row_variants(tpl_children, other_items, tb, stats, list_label):
    """List 区域设计稿各 item 画得不一样——不是多个 item，而是同一 item 的**各种状态**（名次徽章 1/2/3 与名次数字 4/5、
    领取按钮与未达成/已完成状态章…），只为告诉开发「这个 item 会有这些状态」。做单个 item 模板时要**合并各 item 的特性**（v1.6.11）：
      - 模板先按首项建；其它 item 中首项没有的独有状态元素（同槽位不同元素：徽章图 vs 名次数字、按钮 vs 状态章）
        → 按相对位置并进模板（运行时按数据切显隐）；
      - 同槽位同类的变体（不同皮肤：img_phb_mq01→02/03、img_ggzj_wdd→ywch；不同文本：4→5、同字号同色）
        不重复加节点，记进 decisions（代表节点 + 变体清单，运行时换 skin/text）；
      - 设计稿的调色/调整层（色相/饱和度、曲线…）不是状态元素，忽略。
    返回 (extra_children, notes)：extra 已换算成模板坐标系（并入 tpl_children 一起 convert_children）。"""
    tpl_children = list(tpl_children or [])
    tx0, ty0 = tb[0], tb[1]
    entries = []                     # 模板侧槽位表
    for c in tpl_children:
        b = _ibox(c)
        entries.append({"node": c, "kind": _vkind(c), "key": _vbase(c.get("name")) if _vkind(c) != "text" else "",
                        "rel": (b[0] - tx0, b[1] - ty0, b[2] - tx0, b[3] - ty0), "variants": []})
    extras, rows_n = [], 0
    for it in other_items:
        if not isinstance(it, dict) or it.get("type") != "container":
            continue
        rows_n += 1
        ob = extent(it)
        dx, dy = ob[0] - tx0, ob[1] - ty0
        todo = []
        for c in it.get("children") or []:
            if not isinstance(c, dict) or _EFFECT_RE.search(str(c.get("name") or "")):
                continue
            cb = _ibox(c)
            if cb[2] <= cb[0] or cb[3] <= cb[1] or cb[0] >= 720 * 2 and False:
                continue
            c2 = dict(c)
            c2["_rel"] = (cb[0] - ob[0], cb[1] - ob[1], cb[2] - ob[0], cb[3] - ob[1])
            todo.append(c2)
        # 第一轮：同名/同族（_vbase）同槽位 → 变体
        rest = []
        for c in todo:
            ck = _vkind(c)
            hit = None
            if ck != "text":
                kb = _vbase(c.get("name"))
                if kb:
                    for e in entries:
                        if e["kind"] == ck and e.get("key") == kb and _isame_slot(e["rel"], c["_rel"]):
                            hit = e
                            break
            if hit is None and ck == "text":
                for e in entries:
                    if e["kind"] == "text" and _isame_slot(e["rel"], c["_rel"]) and \
                            ((e["node"].get("textStyle") or {}).get("text") or "").strip() == (c.get("textStyle") or {}).get("text", "").strip():
                        hit = e
                        break
            if hit is not None:
                _rec_variant(hit, c)
            else:
                rest.append(c)
        # 第二轮：同槽位同类兼容 → 变体；否则作为「独有状态元素」并进模板
        for c in rest:
            ck = _vkind(c)
            hit = None
            for e in entries:
                if e["kind"] == ck and _isame_slot(e["rel"], c["_rel"]) and _compat(e, c):
                    hit = e
                    break
            if hit is not None:
                _rec_variant(hit, c)
                continue
            nc = {k: v for k, v in c.items() if k != "_rel"}
            nc["x"], nc["y"] = c.get("x", 0) - dx, c.get("y", 0) - dy
            extras.append(nc)
            nb = _ibox(nc)
            entries.append({"node": c, "kind": ck, "added": True,
                            "rel": (c["_rel"][0], c["_rel"][1], c["_rel"][2], c["_rel"][3]),
                            "key": _vbase(c.get("name")) if ck != "text" else "", "variants": []})
    notes = []
    for e in entries:
        if e.get("variants"):
            nm = clean_name(e["node"].get("name", "")) or e["node"].get("type")
            notes.append("%s 变体[%s]" % (nm, "；".join(dict.fromkeys(e["variants"]))[:70]))
    if extras or notes:
        if stats is not None:
            stats.setdefault("list_notes", []).append(
                "%s item 合并 %d 个 item 的状态特性：并入 %d 个独有状态元素%s%s" % (
                    list_label, rows_n + 1, len(extras),
                    ("（" + "、".join(clean_name(x.get("name", "")) or str(x.get("type")) for x in extras) + "）") if extras else "",
                    ("；同槽位变体 " + "，".join(notes)) if notes else ""))
    return extras, notes


def _rec_variant(e, c):
    ck = e["kind"]
    rep = e["node"]
    if ck == "text":
        t1 = ((rep.get("textStyle") or {}).get("text") or "").strip()
        t2 = ((c.get("textStyle") or {}).get("text") or "").strip()
        if t2 and t2 != t1:
            e["variants"].append("文本 %r→%r" % (t1, t2))
    elif ck == "image":
        n1, n2 = clean_name(rep.get("name", "")), clean_name(c.get("name", ""))
        if n2 and n2 != n1:
            e["variants"].append("%s→%s" % (n1, n2))


def make_list(g, ox, oy, used, stats, ctx, parent=None):
    rows = g["rows"]
    nrows = len(rows)
    cols = max(len(r["items"]) for r in rows)
    tpl = g.get("tmpl") or rows[0]["items"][0]
    tb = extent(tpl)
    itemW = g.get("cellW") or (tb[2] - tb[0])      # v1.7.0 网格：中位格尺寸（被光效撑大的格子不当模板）
    itemH = g.get("cellH") or (tb[3] - tb[1])
    if cols <= 1:
        bs = [extent(r["items"][0]) for r in rows]
        pitchY = (bs[-1][1] - bs[0][1]) / (nrows - 1) if nrows > 1 else itemH
        spaceY = pitchY - itemH
        totalH = pitchY * (nrows - 1) + itemH
        W = max(b[2] - b[0] for b in bs)
        rx, ry, sx, sy = 1, nrows, 0, spaceY
        kind = "rowList"
    else:
        row0 = rows[0]["items"]
        bxs = [extent(m) for m in row0]
        pitchX = (bxs[-1][0] - bxs[0][0]) / (cols - 1) if cols > 1 else 0
        pitchY = (extent(rows[-1]["items"][0])[1] - extent(rows[0]["items"][0])[1]) / (nrows - 1) if nrows > 1 else itemH
        if g.get("pitchX") is not None:            # v1.7.0 网格：按格心距算（格子 bbox 尺寸略有差异时不偏）
            pitchX, pitchY = g["pitchX"], g["pitchY"]
        spaceX = pitchX - itemW
        spaceY = pitchY - itemH
        W = pitchX * (cols - 1) + itemW
        totalH = pitchY * (nrows - 1) + itemH
        rx, ry, sx, sy = cols, nrows, spaceX, spaceY
        kind = "gridList"
    x, y = tb[0], tb[1]
    if g.get("origin"):
        x, y = g["origin"]
    nm_merge = "r%dx%d" % (cols, nrows)
    item = None
    # 奖励/道具格（102×102 左右的格子，格内是道具图+数量）→ itemRender 直接用公共 IconItem 预制体，
    # 工程惯例是 List 名 listAward、repeatX=列数、spaceX=列距-格宽（IconTweenItem 13 处是同款入场动画变体）
    ir = PREFAB_CFG.get("icon_item") or {}
    iuuid = ctx.prefab_uuid(ir.get("prefab") or "") if ir else None
    if (iuuid and tpl.get("type") == "container" and abs(itemW - ir.get("w", 102)) <= ir.get("tol", 4)
            and abs(itemH - ir.get("h", 102)) <= ir.get("tol", 4)):
        iname = os.path.splitext(os.path.basename(ir["prefab"]))[0]
        item = {"type": "Prefab", "prefab": iuuid, "prefab_path": ir["prefab"],
                "props": {"name": iname, "x": 0, "y": 0}}
        stats["prefab"].append("%s(itemRender) <- %s" % (iname, ir["prefab"]))
        stats.setdefault("decisions", []).append({
            "kind": "prefab", "node": iname, "prefab": ir["prefab"], "rule": "icon_item",
            "absorbed": ["(格内 %d 个道具图层)" % len(tpl.get("children") or [])], "overrides": [], "note": ir.get("why", "")[:60]})
    nm = dedup(used, (ir.get("list_name") if item is not None and ir.get("list_name") else kind))
    if item is None:
        # v1.6.11：合并各 item 的状态特性（独有的状态元素并进模板、同槽位变体记账）
        others = [m for r in rows for m in r["items"] if m is not tpl]   # v1.7.0 模板不一定是首格（网格取中位格）
        extras, _vn = merge_row_variants(tpl.get("children", []), others, (x, y, x + itemW, y + itemH), stats, nm_merge)
        # raw 列表是「上层在前」；并进来的状态元素要画在行底图等之上 → 放最前（放末尾会被底图盖住看不见）
        item_kids = convert_children(extras + list(tpl.get("children") or []), x, y, stats, ctx,
                                     {"name": "List", "w": num(itemW), "h": num(itemH)})
        item = {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0,
                                         "width": num(itemW), "height": num(itemH)}, "children": item_kids}
    props = {"name": nm, "x": num(x - ox), "y": num(y - oy),
             "width": num(W), "height": num(totalH),
             "repeatX": rx, "repeatY": ry, "spaceX": num(sx), "spaceY": num(sy), "scrollType": 2,
             "_comp": ITEM_LIST_COMP}
    stats["lists"].append("%s %s r%dx%d %dx%d" % (nm, g["base"] or "(num)", rx, ry, num(W), num(totalH)))
    hit_abs = []
    for r0 in rows:
        for it in r0.get("items") or []:
            hit_abs += [str(x) for x in (it.get("_absorbed") or [])]
    if hit_abs:
        seen_a, uni_a = set(), []
        for x in hit_abs:
            if x not in seen_a:
                seen_a.add(x)
                uni_a.append(x)
        stats.setdefault("list_notes", []).append("%s 行内动态层吸进 item（模板只留首行那份，其余行=同槽位数据变体）: %s" % (
            nm, "、".join(uni_a)))
    return {"type": "List", "props": props, "children": [item]}


def _fact_script(ctx, kind):
    """从项目事实里取脚本组件定义（uuid + scriptPath）；事实里没有时退回内置常量。"""
    pat = {"button": r"Button\.ts$", "reddot": r"Reddot\.ts$"}.get(kind or "", r"$^")
    facts = getattr(ctx, "facts", None) if ctx is not None else None
    if facts:
        for u, inf in (facts.get("scripts") or {}).items():
            sp = str(inf.get("scriptPath") or "")
            if re.search(pat, sp):
                d = {"_$type": u, "scriptPath": sp}
                if kind == "reddot":
                    d["text"] = ""
                return d
    return dict(BUTTON_SCRIPT if kind == "button" else REDDOT_SCRIPT)


def _button_comps(base, ctx=None):
    """生成的 Button 一律挂 Button.ts（工程 1032 个 Button 里 824 个带它）；
    Reddot.ts **不靠名字猜**：只有模型通过 --reddot 点名的（层名/切图基名）才挂。"""
    comps = [_fact_script(ctx, "button")]
    rd = getattr(ctx, "reddot_names", None) or set()
    if base and base in rd:
        comps.append(_fact_script(ctx, "reddot"))
    return comps


def detect_button_selected(ctx, n, skin, nat, states, w, h):
    """双态/多态按钮：拿设计稿预览图里该按钮区域和各 state 切图比，判断当前显示的是第 2 态（选中/按下）。
    例：装备/专武切换（btn_com_qh01/qh03 140x120），设计稿里「装备」是蓝色选中态。"""
    if states < 2 or not nat:
        return False
    prev = ctx.preview()
    if prev is None:
        return False
    try:
        from PIL import Image
        import numpy as np
    except Exception:
        return False
    nw, nh = int(nat[0]), int(nat[1])
    sh = nh // states
    ox, oy = getattr(ctx, "origin", (0, 0))
    x, y = int(round(n.get("x", 0) + ox)), int(round(n.get("y", 0) + oy))
    w, h = int(round(w)), int(round(h))
    if w <= 0 or h <= 0 or sh <= 0:
        return False
    x, y = max(0, x), max(0, y)
    w, h = min(w, prev.width - x), min(h, prev.height - y)
    if w <= 0 or h <= 0:
        return False
    try:
        im = Image.open(os.path.join(ctx.atlas.assets, skin.replace("/", os.sep))).convert("RGBA")
    except Exception:
        return False
    d = np.asarray(prev.crop((x, y, x + w, y + h)), dtype=np.float32)
    errs = []
    for k in range(states):
        st = im.crop((0, k * sh, nw, (k + 1) * sh)).resize((w, h), Image.LANCZOS)
        a = np.asarray(st, dtype=np.float32)
        al = a[..., 3:4] / 255.0
        if float(al.mean()) < 0.05:
            errs.append(999.0)
            continue
        err = float((np.abs(a[..., :3] - d) * al).sum() / (al.sum() * 3.0))
        errs.append(err)
    best = int(min(range(len(errs)), key=lambda i: errs[i]))
    if best == 0:
        return False
    others = [e for i, e in enumerate(errs) if i != best]
    return bool(errs[best] < min(others) * 0.9 and (min(others) - errs[best]) > 3.0)


def find_button_label(ctx, n, w, h):
    """按钮（多态/单态）上的设计稿文本层 → Button.label 或 Button 子 Label（工程标准 BagEquipView.barEquip/barHeroEquip 写法及子 Label 先例）。
    返回 (text_node, txt, size, color)；中心在按钮矩形 ±12 内、非进度数字、未被吸收。"""
    bx, by = n.get("x", 0), n.get("y", 0)
    for t in getattr(ctx, "siblings", None) or []:
        if id(t) in ctx.absorbed or id(t) in (getattr(ctx, "prefab_absorbed", None) or set()) or t.get("type") != "text":
            continue
        ts = t.get("textStyle") or {}
        txt = (ts.get("text") or "").strip()
        if not txt or re.match(r"^\d+\s*/\s*\d+\s*%?$", txt):
            continue
        cx = t.get("x", 0) + t.get("width", 0) / 2.0
        cy = t.get("y", 0) + t.get("height", 0) / 2.0
        if bx - 12 <= cx <= bx + w + 12 and by - 12 <= cy <= by + h + 12:
            return t, txt, int(round(ts.get("size") or 24)), (ts.get("color") or "#ffffff").lower()
    return None


def _is_multistate(nat, w, h):
    """竖排多态按钮图：宽≈节点宽、整图高≈节点高×2/3/4（上下叠了 up/down 态，如 btn_wujsz 120x204 用于 120x95 节点）。
    这种图「自然尺寸」是整条多态带、不是显示尺寸，不能拿来做自然尺寸摆法拟合或宽高比比较。"""
    nw, nh = nat
    if w <= 0 or h <= 0 or nw <= 0 or nh <= 0:
        return False
    rx, ry = nw / float(w), nh / float(h)
    return abs(rx - 1) <= 0.2 and 2 <= round(ry) <= 4 and abs(ry - round(ry)) <= 0.15


def _size_mismatch(nat, w, h):
    """raw bbox 与素材自然尺寸「宽高比」明显不符（如带外发光/阴影的图层 bbox 被撑大、素材却不含效果）。
    典型：官职「锦带吴钩」页签 btn_jdwg raw 154x131，素材 158x108（rx=1.03, ry=0.82）→ 纵拉 1.21 倍、顶上溢出。
    只认宽高比变化（两轴缩放比例差 ≥10%）：等比缩放/微缩（158x108→154x105）不算；竖排多态按钮不算。"""
    nw, nh = nat
    if w <= 0 or h <= 0 or nw <= 0 or nh <= 0 or _is_multistate(nat, w, h):
        return False
    rx, ry = nw / float(w), nh / float(h)
    return abs(rx - ry) / max(rx, ry) >= 0.10


def make_node(n, ox, oy, used, stats, ctx, parent=None):
    t = n.get("type")
    raw_nm = str(n.get("name") or "")
    # 纯色块图层（如 排行榜的「纯色：e1eef5」720x520）：工程现有实现就是 Box bgColor，不是切图
    mcol = SOLID_RE.match(raw_nm.strip())
    if mcol and t in ("unknown", "shape", "image", "container"):
        c = mcol.group(1).lower()
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        props = {"name": dedup(used, clean_name(raw_nm) or "colorBox"),
                 "x": num(n.get("x", 0) - ox), "y": num(n.get("y", 0) - oy),
                 "width": num(n.get("width", 0)), "height": num(n.get("height", 0)),
                 "bgColor": "#" + c}
        stats["box"] += 1
        stats.setdefault("colors", []).append("%s -> #%s" % (raw_nm.strip(), c))
        return {"type": "Box", "props": props}
    if t == "text":
        ts = n.get("textStyle") or {}
        txt = (ts.get("text") or "").replace("\r\n", "\n").replace("\r", "\n")
        if not txt.strip():
            return None
        size = int(round(ts.get("size") or 24))
        cx = n.get("x", 0) + n.get("width", 0) / 2.0
        cy = n.get("y", 0) + n.get("height", 0) / 2.0
        base = "txt_" + re.sub(r"\s+", "", txt)
        props = {"name": dedup(used, base[:24]),
                 "x": num(cx - ox), "y": num(cy - oy),
                 "width": num(n.get("width", 0)), "height": num(n.get("height", 0)),
                 "anchorX": 0.5, "anchorY": 0.5,
                 "text": txt,
                 "fontSize": size,
                 "color": (ts.get("color") or "#ffffff").lower(),
                 "fitContent": "yes", "align": "center", "valign": "middle"}
        # 多行段落（含换行符，或文本框明显高于一行字）: 项目现有写法是 wordWrap + fitContent=height（按宽度折行，高度自适应）
        # 行距（leading）引擎语义 = 额外行间距（行推进 = 字号 + leading；见引擎 Label 排版 n += height + leading）。
        # 设计稿/PSD 的 leading 是行距/行高，换算：额外间距 = round(psd_leading) - 字号（≤0 不写）。
        laya_lead = (int(round(ts["leading"])) - size) if ts.get("leading") else 0
        t_align = "left" if (ts.get("align") or "left") == "left" else "center"
        if "\n" in txt:
            # 设计稿已给出显式分行：硬换行，不再 wordWrap（否则引擎按文本框宽度二次折行，"20-10" 被拆行撑高溢出）。
            # 工程既有写法同此：无 wordWrap + fitContent=yes + align=center + anchor 0.5（如 lockLb「开服00天\n解锁」）。
            props.update({"text": "\n".join(ln.strip() for ln in txt.split("\n")).strip(),
                          "fitContent": "yes", "align": t_align})
            if laya_lead > 0:
                props["leading"] = laya_lead
            stats["wrap"] += 1
        elif n.get("height", 0) > size * 1.75:
            # 无换行符但文本框明显高于一行字：按宽度自动折行，高度自适应（工程既有写法 wordWrap + fitContent=height）
            props.update({"wordWrap": True, "fitContent": "height", "align": t_align})
            if laya_lead > 0:
                props["leading"] = laya_lead
            stats["wrap"] += 1
        if ts.get("bold"):
            props["bold"] = True
        stats["label"] += 1
        return {"type": "Label", "props": props}

    if t in ("unknown", "shape", "image"):
        nm0 = clean_name(n.get("name", ""))
        w, h = num(n.get("width", 0)), num(n.get("height", 0))
        skin, via = ctx.atlas.lookup(nm0)
        # 工程已有切图的乱名/中文名图层（rules/name_alias.json：图层名 + 尺寸都对上才认）
        if not skin:
            rule = alias_lookup(nm0, w, h)
            if rule:
                stem = os.path.splitext(os.path.basename(rule["skin"]))[0]
                cands = ctx.atlas.idx.get(stem) or []
                if rule["skin"] in cands or (not cands and os.path.exists(os.path.join(ctx.atlas.assets, rule["skin"]))):
                    skin, via = rule["skin"], "alias"
                elif cands:
                    skin, via = cands[0], "alias"
        hit, hit_rel, rej, bbfit = None, None, [], None
        if not skin and ctx.search is not None:
            hit = ctx.search.lookup(nm0, w, h, nm0[:4] == "btn_")
            rej = list(getattr(ctx.search, "last_rejected", None) or [])
            if hit:
                hit_rel = ctx.search.rel(hit)
                bbfit = ctx.search.bbox_fit(hit, w, h)
                if ctx.copy_found:
                    rel = ctx.import_found(hit)
                    if rel:
                        skin, via = rel, "search"
        if skin and not bbfit and via not in ("cover",):
            # 工程 atlas 里已有的切图（含上次 --copy-found 拷进来的）同样按透明留白内容区对齐
            bbfit = ctx.atlas.bbox_fit(skin, w, h)
        cov = None
        if not skin and ctx.cover_missing:
            cov = ctx.cover_crop(n, w, h)
            if cov:
                skin, via = cov[0], "cover"
        if not skin:
            item = {"name": nm0 or n.get("name"), "w": w, "h": h, "type": t}
            if n.get("pixel"):
                item["pixel"] = True
            if hit_rel:
                item["found"] = hit_rel
            if rej:
                item["rejected"] = rej[:3]
            item.update(_parent_info(parent))
            stats["skip"].append(item)
            return None
        if via in ("fuzzy", "exact-norm"):
            stats["fuzzy"].append("%s->%s" % (nm0, os.path.splitext(os.path.basename(skin))[0]))
        elif via == "alias":
            stats.setdefault("alias", []).append("%s->%s" % (nm0, skin))
        elif via == "search":
            stats["found"].append("%s->%s (来自 %s)" % (nm0, skin, hit_rel))
        elif via == "cover":
            item = {"name": nm0 or n.get("name"), "w": w, "h": h, "type": t, "covered": skin}
            if n.get("pixel"):
                item["pixel"] = True
            item.update(_parent_info(parent))
            stats.setdefault("covered", []).append(item)
            stats.setdefault("coverlog", []).append("%s: raw %sx%s@%s,%s -> %s（preview 裁切占位，图里已烤进文字/头像，不可直接上线）" % (
                nm0, w, h, n.get("x", 0), n.get("y", 0), skin))
        if cov:
            bx, by, bw_, bh_ = cov[1], cov[2], cov[3], cov[4]
        elif bbfit:
            # 整张素材四周透明留白、内容区才是设计稿节点：整张按自然尺寸摆，内容区左上对齐节点 (x, y)
            nat = ctx.atlas.natural_size(skin) or ctx.search.size(hit) or (w, h)
            bx, by, bw_, bh_ = n.get("x", 0) - bbfit[0], n.get("y", 0) - bbfit[1], nat[0], nat[1]
            stats.setdefault("pxfit", []).append("%s: raw %sx%s@%s,%s -> 整张素材 %sx%s@%s,%s（透明留白 bbox 内容区 %sx%s 对齐节点）" % (
                nm0, w, h, n.get("x", 0), n.get("y", 0), bw_, bh_, bx, by, bbfit[2], bbfit[3]))
        else:
            bx, by, bw_, bh_ = n.get("x", 0), n.get("y", 0), w, h
        props = {"name": dedup(used, nm0 or "img"),
                 "x": num(bx - ox), "y": num(by - oy),
                 "width": num(bw_), "height": num(bh_), "skin": skin, "color": "#ffffff"}
        w, h = bw_, bh_
        base = os.path.splitext(os.path.basename(skin))[0]
        if base in ctx.bg_rules:
            r = ctx.bg_rules[base]
            props.update({"x": r.get("x", props["x"]), "y": r["y"], "width": r["w"], "height": r["h"], "useSourceSize": True})
        elif ctx.use_grid:
            nat = ctx.atlas.natural_size(skin)
            if nat and (abs(nat[0] - w) > 1 or abs(nat[1] - h) > 1) and w > 0 and h > 0:
                g = ctx.grid_db.get(base) or ctx.atlas.meta_grid(skin)   # 经验库优先，其次切图 .meta 自带的九宫格
                if g:
                    props["sizeGrid"] = g
                    stats["grid"] += 1
        stats["image"] += 1
        # btn_ 开头的切图按工程写法生成 Button；stateNum 由切图自然高/节点高推断（如 btn_com_mzmy 190x124 -> 2 态）
        if base.startswith("btn_") and w >= 30 and h >= 30:
            nat = ctx.atlas.natural_size(skin)
            sn = 1
            selected = False
            whole = False
            if nat and h > 0 and w > 0:
                ratio = nat[1] / float(h)
                if abs(ratio - 2) < 0.25:
                    sn = 2
                elif abs(ratio - 3) < 0.25:
                    sn = 3
                # 竖排两态整图页签（如 120x204，上暗态/下亮态，文字烤在切图里）：官方 Button.stateNum=2
                # 按竖直等比切分，节点尺寸必须等于单态 120x102，否则引擎会把单态压扁。
                # 两种设计稿导出形态：
                #   a) 整张两层当一层导出（h≈204）：单态贴底（y += h - sh），可见下半亮态 → selected=true；
                #   b) 只露出局部高度（如 道具 120x94，底边与亮态齐平）：同规范到单态高并底对齐，
                #      再用 preview 像素比判定当前态（暗态=未选，亮态=选中）。
                vertical_sheet = nat[1] >= 1.55 * nat[0] and w >= 0.8 * nat[0] and abs(w - nat[0]) <= 4
                sh = int(nat[1] // 2)
                whole_sheet = sn == 1 and vertical_sheet and abs(nat[1] - h) <= 2 and h >= 1.55 * nat[0]
                short_tab = sn == 2 and vertical_sheet and abs(h - sh) <= max(12, sh * 0.15)
                if whole_sheet or short_tab:
                    nw = num(nat[0])
                    props["x"] = num(n.get("x", 0) - ox + (w - nat[0]) / 2.0)
                    props["y"] = num(n.get("y", 0) - oy + h - sh)   # 底边对齐，两页签顶边齐平
                    props["width"] = nw
                    props["height"] = num(sh)
                    sn = 2
                    if whole_sheet:
                        selected = True
                    whole = True
                    stats.setdefault("tabs", []).append("%s -> %sx%s stateNum=2%s" % (
                        base, nw, sh, " selected" if selected else ""))
            if sn >= 2 and not whole:
                selected = detect_button_selected(ctx, n, skin, nat, sn, n.get("width", 0), n.get("height", 0))
            if sn >= 2 and whole and props["height"] != n.get("height", 0):
                # short_tab：按规范后的单态尺寸与 preview 比态（原节点局部高度对应 state0/state1）
                selected = detect_button_selected(ctx, n, skin, nat, sn, n.get("width", 0), n.get("height", 0))
            props.update({"stateNum": sn, "label": "", "labelSize": 24,
                          "labelColors": "#56596b,#56596b,#56596b",
                          "labelAlign": "center", "labelVAlign": "middle"})
            if sn >= 2 and selected:
                props["selected"] = True
            # 按钮上的设计稿文本 → 跟着按钮走（v1.6.10）：
            #   sn>=2 多态：Button.label + labelColors（up,over,down；selected 按下标 2 取色）
            #   sn==1 单态：文字居中于按钮矩形 → Button.label；文字偏在可见内容区（如切图带透明留白把节点矩形撑高、
            #     或按钮是选中页签药丸而文字在药丸中）→ Button 的子 Label（按设计稿坐标贴准，按钮移动文字跟着走）
            #   任何一种都不再作为按钮外的独立 txt 留在同级（原来会被按钮切图盖住/不随按钮走）
            label_from, label_mode, label_kids = None, None, None
            hit = find_button_label(ctx, n, n.get("width", 0), n.get("height", 0))
            if hit:
                tnode, txt, fsize, col = hit
                if sn >= 2:
                    ctx.absorbed.add(id(tnode))
                    label_from, label_mode = txt, "label"
                    props["label"] = txt
                    props["labelSize"] = fsize
                    # 工程标准写法：未选 #676989，选中 #fffdfa；selected 时设计稿字色即 down(选中)色，反之即 up 色
                    if selected:
                        props["labelColors"] = "#676989,#676989," + col
                    else:
                        props["labelColors"] = col + "," + col + ",#fffdfa"
                else:
                    tcx = tnode.get("x", 0) + tnode.get("width", 0) / 2.0
                    tcy = tnode.get("y", 0) + tnode.get("height", 0) / 2.0
                    bcx = ox + props.get("x", 0) + (props.get("width", 0) or 0) / 2.0
                    bcy = oy + props.get("y", 0) + (props.get("height", 0) or 0) / 2.0
                    ctx.absorbed.add(id(tnode))
                    label_from = txt
                    if abs(tcx - bcx) <= 6 and abs(tcy - bcy) <= 6:
                        label_mode = "label"
                        props["label"] = txt
                        props["labelSize"] = fsize
                        props["labelColors"] = col + "," + col + "," + col
                    else:
                        label_mode = "child"
                        label_kids = [{"type": "Label", "props": {
                            "name": dedup(used, "txt_label"), "x": num(tcx - (ox + props.get("x", 0))),
                            "y": num(tcy - (oy + props.get("y", 0))),
                            "width": num(tnode.get("width", 0)), "height": num(tnode.get("height", 0)),
                            "anchorX": 0.5, "anchorY": 0.5, "text": txt, "fontSize": fsize,
                            "color": col, "fitContent": "yes", "align": "center", "valign": "middle"}}]
            props["_comp"] = _button_comps(base, ctx)
            stats["button"] = stats.get("button", 0) + 1
            # ---- 决策记录（给模型复核用）：脚本/态/选中态都是可被模型推翻的判断 ----
            rd_names = ctx.reddot_names or set()
            fac = (ctx.facts or {}).get("buttons", {}).get("reddot_skins", {}) if ctx.facts else {}
            dec = {"kind": "button", "node": props["name"], "skin": base, "stateNum": sn,
                   "selected": bool(props.get("selected")), "wholeTab": bool(whole),
                   "buttonTs": True, "reddot": base in rd_names, "label": label_from or ""}
            if whole and props["height"] != n.get("height", 0):
                dec["how"] = "竖排两态页签：按官方 stateNum=2 规范成单态尺寸 %sx%s 并底对齐（%s）" % (
                    props["width"], props["height"], "下半亮态 selected" if selected else "上半暗态未选")
            elif whole:
                dec["how"] = "切图是竖排两态整图(高≈2×宽)，按官方 stateNum=2 取单态尺寸贴底并标 selected"
            elif selected:
                dec["how"] = "多态按钮：用 preview.png 裁剪区域与各 state 切图比像素，判定为选中态"
            else:
                dec["how"] = "按切图自然高/节点高推断 stateNum"
            if label_from and label_mode == "label":
                dec["how"] += "；吸收设计稿文本「%s」→ Button.label/labelColors" % label_from
            elif label_from and label_mode == "child":
                dec["how"] += "；吸收按钮上的设计稿文本「%s」→ Button 子 Label（文字不在按钮矩形正中/切图带透明留白，随按钮移动）" % label_from
            dec["note"] = ""
            if base in rd_names:
                dec["note"] = "红点：模型通过 --reddot 指定挂 Reddot.ts"
            elif fac.get(base):
                dec["note"] = "工程里同皮肤按钮有 Reddot.ts 先例 ×%d；本次未挂（要挂请加 --reddot %s）" % (fac.get(base), base)
            stats.setdefault("decisions", []).append(dec)
            btn_node = {"type": "Button", "props": props}
            if label_kids:
                btn_node["children"] = label_kids
            return btn_node
        return {"type": "Image", "props": props}

    if t == "container":
        b = extent(n)
        nm0 = clean_name(n.get("name", "")) or "box"
        bw, bh = num(b[2] - b[0]), num(b[3] - b[1])
        anc = list((parent or {}).get("anc") or []) + [[nm0, bw, bh]]
        kids = convert_children(n.get("children", []), b[0], b[1], stats, ctx, {"name": nm0, "w": bw, "h": bh, "anc": anc})
        if not kids:
            it = {"name": nm0, "type": "emptyContainer"}
            it.update(_parent_info(parent))
            stats["skip"].append(it)
            return None
        props = {"name": dedup(used, nm0),
                 "x": num(b[0] - ox), "y": num(b[1] - oy),
                 "width": bw, "height": bh}
        stats["box"] += 1
        return {"type": "Box", "props": props, "children": kids}

    it = {"name": "%s:%s" % (t, n.get("name")), "type": t or "?"}
    it.update(_parent_info(parent))
    stats["skip"].append(it)
    return None


def count_nodes(ns):
    c = 0
    for n in ns:
        c += 1
        if n.get("type") == "List":
            c += count_nodes(n["children"][0].get("children", []))
        else:
            c += count_nodes(n.get("children", []))
    return c


def walk_names(ns):
    for n in ns:
        yield n["props"]["name"]
        if n.get("type") == "List":
            yield from walk_names(n["children"][0].get("children", []))
        else:
            yield from walk_names(n.get("children", []))


def parse_names(s):
    """画板名=ViewName 映射。原名带首尾空格时（如「官职晋升 」与「官职晋升」是两个画板）保留原始键，
    查表时先按原名精确命中，再退回 trim / clean 归一。"""
    m = {}
    for part in (s or "").split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            if k != k.strip():
                m[k] = v.strip()
            m[k.strip()] = v.strip()
    return m


def resolve_view_names(arts, name, names_map, prefix):
    out = []
    used = set()
    ascii_ok = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
    for i, a in enumerate(arts):
        an = a["name"]
        v = names_map.get(an)
        if v is None and an != an.strip():
            v = names_map.get(an.strip())
        if v is None:
            v = names_map.get(clean_name(an))
        if v is None:
            if name and len(arts) == 1:
                v = name
            elif prefix:
                v = "%s_%d" % (prefix, i + 1)
            elif ascii_ok.match(clean_name(an)):
                v = clean_name(an)
            else:
                v = "View%02d" % (i + 1)
        base, k = v, 2
        while v in used:                       # 同名画板（归一后撞名）自动加后缀，避免互相覆盖
            v = "%s_%d" % (base, k)
            k += 1
        used.add(v)
        out.append(v)
    return out


def main():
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
    global ALIAS_CFG, PREFAB_CFG, AUTO_GROUP, ASSET_RULES, ATLAS_ORDER, MISSING_PREFIX, SURFACE_MAX_FRAC
    AUTO_GROUP = not args.no_group
    ALIAS_CFG = load_alias(args.rules)
    PREFAB_CFG = load_prefab_rules(args.rules)
    ASSET_RULES = load_asset_rules(args.rules)   # --rules 覆盖全部确定性参数（目录顺序/前缀/阈值）
    ATLAS_ORDER = ASSET_RULES["atlas_order"]
    MISSING_PREFIX = re.compile(ASSET_RULES["missing_prefix"])
    SURFACE_MAX_FRAC = float(ASSET_RULES["surface_max_frac"])
    SearchIndex.PREF = tuple(ASSET_RULES["asset_search_pref"])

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

    arts = raw["artboards"]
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

    out, missing, decs = [], [], []
    ren_all = []
    total = {"image": 0, "label": 0, "box": 0, "list": 0, "button": 0, "prefab": 0, "skip": 0, "fuzzy": 0, "grid": 0, "wrap": 0, "found": 0, "alias": 0, "colors": 0, "groups": 0, "pxfit": 0, "cover": 0}
    for i, (a, vn) in enumerate(zip(arts, vnames)):
        nodes = raw["nodes"].get(a["name"])
        if nodes is None:
            print("!! no nodes for artboard %r" % a["name"])
            continue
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
        renames = []
        sanitize_names(kids, renames)
        if not args.no_tidy:
            kids = polish_tree(kids, stats)
        if renames:
            stats["renames"] = renames
            ren_all.append((vn + args.suffix + ".lh", renames))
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
        out.append(unit)
        decs.append((unit["file"], stats.get("decisions") or [], stats.get("groups") or [], stats.get("pxfit") or [], stats.get("coverlog") or [],
                     stats.get("lists") or [], stats.get("list_notes") or [], stats.get("tidy") or [], stats.get("junk") or []))
        for k in ("image", "label", "box", "list", "button", "prefab", "grid", "fuzzy", "wrap", "found", "alias", "colors"):
            total[k] += len(stats[k]) if k in ("fuzzy", "found", "alias", "colors", "prefab") else stats[k]
        total["skip"] += len(stats["skip"])
        total["groups"] += len(stats.get("groups") or [])
        total["pxfit"] += len(stats.get("pxfit") or [])
        total["cover"] += len(stats.get("covered") or [])
        for s in stats["skip"]:
            s2 = dict(s)
            s2.update({"artboard": a["name"], "file": unit["file"]})
            missing.append(s2)
        for s in stats.get("covered") or []:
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

    json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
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
    mp = os.path.splitext(out_path)[0] + ".missing.json"
    json.dump(missing, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    # 缺失清单可读版
    from collections import Counter
    agg, ex = Counter(), {}
    for s in missing:
        k = (s["name"], s.get("w", 0), s.get("h", 0), s.get("type", ""), bool(s.get("pixel")))
        agg[k] += 1
        ex.setdefault(k, s)
    mdp = os.path.splitext(out_path)[0] + ".missing.md"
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


def ascii_ok_name(v):
    return bool(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", v or ""))


if __name__ == "__main__":
    main()
