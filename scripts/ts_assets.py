# -*- coding: utf-8 -*-
"""atlas 索引与美术资源目录散图检索。"""
import glob
import json
import os
import re
from collections import defaultdict

import ts_config as C


def _norm_cands(nm):
    """图层名规整候选：去掉设计稿手滑打出的空格/重复下划线后再比（img_jbxt__xbt3 -> img_jbxt_xbt3）。"""
    s = str(nm or "").strip()
    out = []
    collapse = C.rx(C.NAMING["patterns"]["repeat_underscore"])
    for v in (collapse.sub("_", s.replace(" ", "_")), collapse.sub("_", s.replace(" ", "")), s.replace(" ", "")):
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
            i = C.ATLAS_ORDER.index(parts[1])
        except ValueError:
            i = C.ASSET_RULES["atlas_rank_fallback"]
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
        s = nm
        sd = C.NAMING["status_desc"]
        for pat in sd["strip"]:
            s = C.rx(pat).sub("", s)
        s = C.rx(sd["split"]).split(s)[0]
        return s.strip()

    @classmethod
    def fuzzy_candidates(cls, nm):
        out = []
        for base in (cls._strip_desc(nm), nm):
            if base and base != nm and base not in out:
                out.append(base)
        num_tail = C.rx(C.NAMING["patterns"]["num_tail"])
        skip_suffix = C.NAMING["fuzzy"]["suffix_skip"]
        for x in list(out) + [nm]:
            m = num_tail.match(x)
            if m and not x.endswith(skip_suffix):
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
    bf = C.GEOM["bbox_fit"]
    rx, ry = W / float(w), H / float(h)
    if abs(rx - ry) / max(rx, ry) < bf["ratio_diff"]:
        return None                                  # 整张与节点宽高比一致：照旧拉伸到节点框即可，不改摆放
                                                     # （这里不套 _is_multistate：竖排多态是 btn_ 切图的特征，而 162x245 的名字底正好 4 倍高）
    cw, ch = bb[2] - bb[0], bb[3] - bb[1]
    if cw <= 0 or ch <= 0:
        return None
    if abs(cw / float(w) - 1) <= bf["content_tol"] and abs(ch / float(h) - 1) <= bf["content_tol"]:
        return (bb[0], bb[1], cw, ch)
    return None


def canvas_half_fit(sz, w, h):
    """整屏底图的「半幅美术」：设计稿图层常是整画布位图（如 720x1280），素材库里只有切好的上/下半幅
    （同宽或同高、较短，如 bg_xxx.jpg 720x594，无 alpha 的 jpg）。整画布图层允许取这张图按自然尺寸顶对齐摆放，
    返回 (w, h)；其余情况返回 None。阈值见 geometry.search_fit.full_canvas。"""
    if not sz or not w or not h or sz[0] <= 0 or sz[1] <= 0:
        return None
    fc = C.GEOM["search_fit"]["full_canvas"]
    cw, ch = C.CANVAS_W, C.CANVAS_H
    if w < cw * fc["node_min_frac"] or h < ch * fc["node_min_frac"]:
        return None
    if abs(sz[0] - cw) <= cw * fc["width_tol"] and sz[1] <= ch * (1 + fc["height_tol"]) and sz[1] < h * fc["shorter_max"]:
        return tuple(sz)
    if abs(sz[1] - ch) <= ch * fc["height_tol"] and sz[0] <= cw * (1 + fc["width_tol"]) and sz[0] < w * fc["shorter_max"]:
        return tuple(sz)
    return None


class SearchIndex:
    """美术资源目录（如 .../ui_export）里的散图索引：切图名 -> 绝对路径。"""
    EXTS = (".png", ".jpg", ".jpeg", ".webp")
    PREF = ()

    def __init__(self, dirs):
        self.dirs = [os.path.abspath(d) for d in dirs if d and os.path.isdir(d)]
        exts = tuple(C.ASSET_RULES.get("search_exts") or self.EXTS)
        self.idx = defaultdict(list)
        for d in self.dirs:
            for root, _dirs, files in os.walk(d):
                for f in files:
                    stem, ext = os.path.splitext(f)
                    if ext.lower() in exts:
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
        prefs = C.ASSET_RULES.get("asset_search_pref") or []
        r = min([parts.index(x) for x in prefs if x in parts] or [C.ASSET_RULES["search_rank_fallback"]])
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
        sf = C.GEOM["search_fit"]
        rx, ry = sz[0] / float(w), sz[1] / float(h)
        if abs(rx - 1) <= sf["ratio_tol"] and abs(ry - 1) <= sf["ratio_tol"]:
            return True
        if abs(rx - ry) <= sf["scale_ratio_tol"] and sf["scale_min"] <= rx <= sf["scale_max"]:
            return True
        if is_btn and abs(rx - 1) <= sf["btn_ratio_tol"] and sf["btn_states_min"] <= round(ry) <= sf["btn_states_max"] \
                and abs(ry - round(ry)) <= sf["btn_ry_tol"]:
            return True
        if self.bbox_fit(p, w, h):
            return True
        return False

    def canvas_fit(self, p, w, h):
        """素材搜索候选的整画布·半幅美术判定（规则见 canvas_half_fit）。"""
        return canvas_half_fit(self.size(p), w, h)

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
            if w is not None and h is not None and self.canvas_fit(q, w, h):
                return q
            sz = self.size(q) or (0, 0)
            self.last_rejected.append("%s %sx%s" % (self.rel(q), sz[0], sz[1]))
        return None
