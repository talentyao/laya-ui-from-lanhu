# -*- coding: utf-8 -*-
"""离线渲染生成的 .lh，与蓝湖整板预览图按画板 origin 裁出的参考图并排对比（不依赖游戏运行时）。

输出: <work>/check_<n>_side.png（左=蓝湖设计稿 右=.lh 渲染）与 check_sheet.png（缩略总览）

用法: python render_check.py --specs <specs.json> --out-dir pages/demo --project <LayaAir工程根目录>
"""
import argparse
import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8")
from common import default_project as _default_project
import ts_config as C


DEFAULT_PROJECT = _default_project()
# 默认字体（工程没有 PlayerSettings.defaultFont 时的兜底）：按平台找第一个存在的字体，
# 不能写死 Windows 路径——CI 在 Linux 上跑，找不到字体会让文本排版/溢出检查全部失效。
_FONT_CANDIDATES = tuple(C.RENDER["font_candidates"])


def _default_font():
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return p
    return _FONT_CANDIDATES[0]


FONT = _default_font()


def _truetype(path, size):
    """truetype 加载；字体文件不存在（如 Linux 无中文字体）退回 Pillow 内置字体，至少不崩。"""
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        try:
            return ImageFont.load_default(size=size)
        except Exception:
            return ImageFont.load_default()
PF_NAMES = dict(C.RENDER["prefab_names"])
W, H = C.CANVAS_W, C.CANVAS_H


def slice9(im, w, h, grid):
    parts = [int(float(v)) for v in grid.split(",")]
    top, right, bottom, left = parts[:4]
    sw, sh = im.size
    out = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    xs_src = [(0, left), (left, sw - right), (sw - right, sw)]
    ys_src = [(0, top), (top, sh - bottom), (sh - bottom, sh)]
    xs_dst = [(0, left), (left, w - right), (w - right, w)]
    ys_dst = [(0, top), (top, h - bottom), (h - bottom, h)]
    for j, (y0, y1) in enumerate(ys_src):
        for i, (x0, x1) in enumerate(xs_src):
            tw, th = xs_dst[i][1] - xs_dst[i][0], ys_dst[j][1] - ys_dst[j][0]
            if tw <= 0 or th <= 0 or x1 <= x0 or y1 <= y0:
                continue
            out.paste(im.crop((x0, y0, x1, y1)).resize((tw, th), Image.LANCZOS), (xs_dst[i][0], ys_dst[j][0]))
    return out


class AssetIndex:
    """uuid -> 资源绝对路径（惰性遍历 assets 下的 *.meta，仅在遇到 res:// 或 prefab 实例时才建）。"""
    EXTS = tuple(C.RENDER["asset_exts"])

    def __init__(self, assets):
        self.assets = assets
        self.by_uuid = None

    def lookup(self, uuid):
        if not uuid:
            return None
        if self.by_uuid is None:
            idx = {}
            for root, _dirs, files in os.walk(self.assets):
                for fn in files:
                    if not fn.endswith(".meta"):
                        continue
                    stem = fn[:-5]
                    if os.path.splitext(stem)[1].lower() not in self.EXTS:
                        continue
                    try:
                        with open(os.path.join(root, fn), encoding="utf-8") as f:
                            u = json.load(f).get("uuid")
                    except Exception:
                        continue
                    if u:
                        idx[u] = os.path.join(root, stem)
            self.by_uuid = idx
        return self.by_uuid.get(uuid)

    def grid(self, path):
        """切图 .meta 自带的九宫格（importer.sizeGrid），渲染时可作为 sizeGrid 兜底。"""
        if not hasattr(self, "_grid"):
            self._grid = {}
        if path not in self._grid:
            g = None
            try:
                with open(path + ".meta", encoding="utf-8") as f:
                    sg = (json.load(f).get("importer") or {}).get("sizeGrid")
                if sg and any(int(x) for x in sg[:4]):
                    g = ",".join(str(int(x)) for x in sg)
            except Exception:
                g = None
            self._grid[path] = g
        return self._grid[path]


def _color(c, default=(255, 255, 255, 255)):
    if not c:
        return default
    c = str(c).strip()
    try:
        if c.startswith("#"):
            h = c[1:]
            if len(h) in (3, 4):
                h = "".join(ch * 2 for ch in h)
            if len(h) == 6:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)
            if len(h) == 8:
                return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16))
        m = re.match(r"rgba?\(([^)]+)\)", c)
        if m:
            ps = [x.strip() for x in m.group(1).split(",")]
            a = int(float(ps[3]) * 255) if len(ps) > 3 else 255
            return (int(float(ps[0])), int(float(ps[1])), int(float(ps[2])), a)
    except Exception:
        pass
    return default


def _fit_constraints(node, pw, ph):
    """按父容器实际尺寸 (pw, ph) 重新求带约束的子节点位置/尺寸（Laya 的 left/right/top/bottom/centerX/centerY）。
    prefab 实例被改宽高（如 CommonDialogView 拉到 647 高）时，内部 imgClose/标题/底图要跟着走，递归处理。"""
    keys = ("left", "right", "top", "bottom", "centerX", "centerY")
    c = node
    if any(c.get(k) is not None for k in keys):
        c = dict(c)
        cw, ch = c.get("width") or 0, c.get("height") or 0
        if c.get("left") is not None and c.get("right") is not None:
            c["width"] = pw - (c.get("left") or 0) - (c.get("right") or 0)
            cw = c["width"]
            c["x"] = c.get("left") or 0
        elif c.get("right") is not None:
            c["x"] = pw - cw - (c.get("right") or 0)
        elif c.get("centerX") is not None:
            c["x"] = (pw - cw) / 2.0 + (c.get("centerX") or 0)
        if c.get("top") is not None and c.get("bottom") is not None:
            c["height"] = ph - (c.get("top") or 0) - (c.get("bottom") or 0)
            ch = c["height"]
            c["y"] = c.get("top") or 0
        elif c.get("bottom") is not None:
            c["y"] = ph - ch - (c.get("bottom") or 0)
        elif c.get("centerY") is not None:
            c["y"] = (ph - ch) / 2.0 + (c.get("centerY") or 0)
        # Constraint results above are edges, while draw() expects anchor positions.
        for axis, span, start, end, center, anchor in (
                ("x", cw, "left", "right", "centerX", "anchorX"),
                ("y", ch, "top", "bottom", "centerY", "anchorY")):
            if c.get(end) is not None or c.get(center) is not None:
                c[axis] += span * (c.get(anchor) or 0)
    kids = c.get("_$child")
    if kids:
        nw, nh = c.get("width") or pw, c.get("height") or ph
        new_kids = []
        for k in kids:
            if k.get("_$override"):
                new_kids.append(k)
            else:
                new_kids.append(_fit_constraints(k, nw, nh))
        if c is node:
            c = dict(c)
        c["_$child"] = new_kids
    return c


_FONT_CACHE = {}


def _project_font(assets):
    """工程 settings/PlayerSettings.json 的 2D.defaultFont（uuid）→ 字体文件；找不到退回 msyh。"""
    key = os.path.abspath(assets)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    fp = FONT
    try:
        pj = os.path.join(os.path.dirname(key), "settings", "PlayerSettings.json")
        with open(pj, encoding="utf-8") as f:
            uuid = ((json.load(f).get("2D") or {}).get("defaultFont") or "").replace("res://", "").strip()
        if uuid:
            for root, _d, files in os.walk(key):
                for fn in files:
                    if not fn.endswith(".meta"):
                        continue
                    try:
                        with open(os.path.join(root, fn), encoding="utf-8") as f:
                            if (json.load(f).get("uuid") or "") != uuid:
                                continue
                    except Exception:
                        continue
                    cand = os.path.join(root, fn[:-5])
                    if os.path.exists(cand) and cand.lower().endswith((".ttf", ".otf", ".ttc")):
                        fp = cand
                        break
                if fp != FONT:
                    break
    except Exception:
        pass
    _FONT_CACHE[key] = fp
    return fp


def render_lh(d_lh, assets):
    # v1.6.23：根节点 bgColor 先铺底色（设计稿大背景缺图时模型会按取样色写 root.bgColor）
    _bg0 = tuple(C.RENDER["canvas_bg"])
    _bg = _color(d_lh.get("bgColor"), _bg0) if d_lh.get("bgColor") else _bg0
    canvas = Image.new("RGBA", (W, H), _bg)
    stat = {"image": 0, "label": 0, "box": 0, "list": 0, "button": 0, "prefab": 0, "label_overflow": 0, "placeholder": 0}
    missing = []
    index = AssetIndex(assets)
    pf_cache = {}
    font_path = _project_font(assets)

    def paste(im, left, top):
        left, top = int(round(left)), int(round(top))
        sx0, sy0 = max(0, -left), max(0, -top)
        sx1, sy1 = min(im.width, W - left), min(im.height, H - top)
        if sx1 <= sx0 or sy1 <= sy0:
            return
        canvas.alpha_composite(im.crop((sx0, sy0, sx1, sy1)), (max(0, left), max(0, top)))

    def load_prefab(uuid):
        """按 uuid 找 prefab(.lh) 并读入；找不到/解析失败返回 None。"""
        if uuid in pf_cache:
            return pf_cache[uuid]
        d = None
        p = index.lookup(uuid)
        if p and p.lower().endswith(".lh"):
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
            except Exception:
                d = None
        pf_cache[uuid] = d
        return d

    def draw_label(text, left, top, bw, bh, font_size, color, stroke=0, stroke_color="#000000",
                   align="left", valign="top", leading=0, word_wrap=False):
        """按 LayaAir Label 的排版语义画文本（与 IDE 预览同口径）：
        - 文本框 = 锚点换算后的 (left, top, bw, bh)；fitContent=yes 落盘时宽高已是引擎量出的贴合尺寸
        - 每行推进 = 字体行高(asc+desc) + leading（leading 是额外行间距；省略 = 0）
        - wordWrap=true 才按框宽折行（逐字贪心）；align 水平对齐 / valign 垂直对齐（引擎默认 left/top）
        - 字体用工程默认字体（PlayerSettings.defaultFont），与运行时同一字形；找不到退回 msyh
        返回是否溢出（固定尺寸框放不下文本），累计到 stat["label_overflow"]"""
        dr = ImageDraw.Draw(canvas)
        try:
            fnt = _truetype(font_path, max(6, int(round(font_size))))
        except Exception:
            return False
        t = str(text).replace("\r\n", "\n").replace("\r", "\n")
        asc, desc = fnt.getmetrics()
        line_h = asc + desc
        lead = leading or 0
        pitch = line_h + lead
        bw = float(bw or 0)
        bh = float(bh or 0)
        paras = t.split("\n")
        lines = []
        if word_wrap and bw > 0:
            for para in paras:
                cur = ""
                for ch in para:
                    if cur and fnt.getlength(cur + ch) > bw + 0.5:
                        lines.append(cur)
                        cur = ch
                    else:
                        cur += ch
                lines.append(cur)
        else:
            lines = paras
        n = max(1, len(lines))
        block_h = n * line_h + (n - 1) * lead
        block_w = max([fnt.getlength(ln) for ln in lines] + [0])
        va = valign if valign in ("top", "middle", "bottom") else "top"
        y0 = 0.0 if va == "top" else ((bh - block_h) / 2.0 if va == "middle" else bh - block_h)
        al = align if align in ("left", "center", "right") else "left"
        sw = int(stroke or 0)
        fill = _color(color)
        for i, ln in enumerate(lines):
            if not ln:
                continue
            lw = fnt.getlength(ln)
            lx = 0.0 if al == "left" else ((bw - lw) / 2.0 if al == "center" else bw - lw)
            dr.text((left + lx, top + y0 + i * pitch), ln, font=fnt, fill=fill, anchor="la",
                    stroke_width=sw, stroke_fill=_color(stroke_color, (0, 0, 0, 255)))
        # 溢出：横向超框（未折行时）或纵向超框（固定高、非自适应）
        tol = C.RENDER["overflow_tol"]
        over = (not word_wrap and block_w > bw + tol) or block_h > bh + tol
        return bool(over and bw > 0 and bh > 0)

    def draw(node, ox, oy, pdepth=0, count=True, ovr=None, xf=None):
        nonlocal canvas
        # prefab 实例的 overrides：{"_$override": <prefab 内子节点 id>, ...props}
        if ovr and node.get("_$id") in ovr:
            merged = dict(node)
            for k, v in ovr[node["_$id"]].items():
                if k != "_$override":
                    merged[k] = v
            node = merged
        if node.get("visible") is False:
            return
        typ = node.get("_$type")
        ax, ay = node.get("anchorX", 0), node.get("anchorY", 0)
        w, h = node.get("width"), node.get("height")
        psx, psy = xf or (1, 1)
        sx1, sy1 = (node.get("scaleX") or 1) * psx, (node.get("scaleY") or 1) * psy
        if sx1 in (None, 0):
            sx1 = 1
        if sy1 in (None, 0):
            sy1 = 1
        if w is not None and sx1 != 1:
            w = w * sx1
        if h is not None and sy1 != 1:
            h = h * sy1
        x, y = ox + node.get("x", 0) * psx, oy + node.get("y", 0) * psy
        if node.get("_$prefab"):
            if count:
                stat["prefab"] += 1
            pf = load_prefab(node["_$prefab"]) if pdepth < C.RENDER["prefab_max_depth"] else None
            if pf is not None:
                # 展开 prefab：把实例当透明容器，按实例位置画 prefab 根下的子节点（子节点坐标相对 prefab 根）
                # 实例自身的 scale/anchor 传给内部子节点（如 HeroStarListItem 的 scale 0.4~0.8）
                # prefab 实例自带的 overrides 在展开子节点时套用
                inner = {c["_$override"]: c for c in (node.get("_$child") or []) if c.get("_$override")}
                # 实例没写 width/height 时（人类写法：Button1 实例只有 x/y/anchor 0.5）用 prefab 根尺寸算锚点偏移
                ew = w if w is not None else ((pf.get("width") or 0) * sx1)
                eh = h if h is not None else ((pf.get("height") or 0) * sy1)
                px, py = x - ew * ax, y - eh * ay
                # 实例高度/宽度改写后，prefab 内带 bottom/right/centerX/centerY 约束的子节点（如 CommonDialogView 的
                # imgClose: bottom=-61）要跟着实例尺寸重新定位（Laya 运行时同样按约束布局）
                pw_l, ph_l = (ew / sx1) if sx1 else ew, (eh / sy1) if sy1 else eh
                fit = (pw_l != pf.get("width") or ph_l != pf.get("height"))
                for c in pf.get("_$child") or []:
                    if fit and not c.get("_$override"):
                        c = _fit_constraints(c, pw_l, ph_l)
                    draw(c, px, py, pdepth + 1, False, inner or None, (sx1, sy1))
                return
            key = node["_$prefab"][:8]
            pw, ph = w or 0, h or 0
            dr = ImageDraw.Draw(canvas)
            dr.rectangle([x, y, x + pw - 1, y + ph - 1], fill=(40, 40, 20, 150), outline=(255, 230, 0, 255), width=2)
            dr.text((x + pw / 2, y + ph / 2), "<%s>" % PF_NAMES.get(key, key), font=_truetype(FONT, 12), fill=(255, 230, 0), anchor="mm")
            return
        if typ == "Image":
            stat["image"] += 1
            skin = node.get("skin")
            if skin and "/_pv/" in skin:
                stat["placeholder"] += 1          # --cover-missing 的 preview 裁切占位图（不可交付，交付验收应为 0）
            if not skin:
                return
            if skin.startswith("res://"):
                p = index.lookup(skin[6:])
            else:
                p = os.path.join(assets, skin.replace("/", os.sep))
            if not p or not os.path.exists(p):
                missing.append(skin)
                return
            im = Image.open(p).convert("RGBA")
            if node.get("useSourceSize"):
                w, h = im.size
                if sx1 != 1 or sy1 != 1:
                    w, h = w * sx1, h * sy1
                left, top = x - w * ax, y - h * ay
                paste(im.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS), left, top)
                return
            left, top = x - w * ax, y - h * ay
            grid = node.get("sizeGrid") or index.grid(p)
            if grid and (im.size != (int(w), int(h))):
                im = slice9(im, int(w), int(h), grid)
            elif im.size != (int(w), int(h)):
                im = im.resize((int(w), int(h)), Image.LANCZOS)
            paste(im, left, top)
        elif typ == "List":
            stat["list"] += 1
            real = canvas
            sub = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            canvas = sub
            tmpl = (node.get("_$child") or [None])[0]
            if tmpl:
                iw, ih = (tmpl.get("width", 0) or 0) * sx1, (tmpl.get("height", 0) or 0) * sy1
                spx, spy = (node.get("spaceX", 0) or 0) * sx1, (node.get("spaceY", 0) or 0) * sy1
                for rr in range(int(node.get("repeatY") or 1)):
                    for cc in range(int(node.get("repeatX") or 1)):
                        ix = x + cc * (iw + spx)
                        iy = y + rr * (ih + spy)
                        if tmpl.get("_$prefab"):
                            # 列表项模板是 prefab 实例：直接展开画（实例自带宽高），重复项不重复计数
                            if count and rr == 0 and cc == 0:
                                stat["prefab"] += 1
                            draw(tmpl, ix - tmpl.get("x", 0)*sx1, iy - tmpl.get("y", 0)*sy1, pdepth, False, None, (sx1, sy1))
                        else:
                            if tmpl.get("_$type") in ("Image", "Button", "Label") and not tmpl.get("_$child"):
                                # 列表项模板本身是叶子节点（如 HeroStarListItem 的 img_com_star）
                                draw(tmpl, ix, iy, pdepth, True, None, (sx1, sy1))
                            else:
                                for ch in tmpl.get("_$child") or []:
                                    draw(ch, ix, iy, pdepth, True, None, (sx1, sy1))
            canvas = real
            vx0, vy0 = int(round(x)), int(round(y))
            sx0, sy0 = max(0, vx0), max(0, vy0)
            sx2, sy2 = min(W, vx0 + int(w)), min(H, vy0 + int(h))
            if sx2 > sx0 and sy2 > sy0:
                canvas.alpha_composite(sub.crop((sx0, sy0, sx2, sy2)), (sx0, sy0))
        elif typ == "Panel":
            # 进度条填充面板：把子节点裁剪到面板宽高以内（pbPl.width 即已完成进度宽度）
            real = canvas
            sub = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            canvas = sub
            left, top = x - (w or 0) * ax, y - (h or 0) * ay
            for c in node.get("_$child") or []:
                draw(c, left, top, pdepth, False, ovr, (sx1, sy1))
            canvas = real
            px0, py0 = int(round(left)), int(round(top))
            cx0, cy0 = max(0, px0), max(0, py0)
            cx1, cy1 = min(W, px0 + int(w or 0)), min(H, py0 + int(h or 0))
            if cx1 > cx0 and cy1 > cy0:
                canvas.alpha_composite(sub.crop((cx0, cy0, cx1, cy1)), (cx0, cy0))
        elif typ == "Button":
            stat["button"] += 1
            skin = node.get("skin")
            left, top = x - (w or 0) * ax, y - (h or 0) * ay
            sn = int(node.get("stateNum", 1) or 1)
            si = 1 if (sn > 1 and node.get("selected")) else 0
            if skin:
                if skin.startswith("res://"):
                    p = index.lookup(skin[6:])
                else:
                    p = os.path.join(assets, skin.replace("/", os.sep))
                if not p or not os.path.exists(p):
                    missing.append(skin)
                else:
                    im = Image.open(p).convert("RGBA")
                    if sn > 1:
                        sh = im.height // sn
                        im = im.crop((0, si * sh, im.width, (si + 1) * sh))
                    if im.size != (int(w), int(h)):
                        im = im.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS)
                    paste(im, left, top)
            label = node.get("label")
            if label and str(label).strip():
                cols = str(node.get("labelColors") or C.RENDER["label_default_color"]).split(",")
                # Laya.Button 选中态 state=2（down），两态按钮的 labelColors 也是 up,over,down 三值
                li = 2 if (sn > 1 and node.get("selected")) else 0
                col = cols[li] if li < len(cols) else cols[0]
                if draw_label(str(label), left, top, w or 0, h or 0, node.get("labelSize", C.RENDER["button_label_default_size"]), col,
                              node.get("labelStroke", 0) or 0, node.get("labelStrokeColor", C.RENDER["label_default_stroke_color"]),
                              "center", "middle") and pdepth == 0:
                    stat["label_overflow"] += 1
                    stat.setdefault("_ovf", []).append("btn:" + str(label)[:24])
            # 按钮的普通子节点（如文字不在按钮矩形正中时的子 Label，随按钮一起画、一起动）
            for c in node.get("_$child") or []:
                if c.get("_$override"):
                    continue
                if c.get("_$type") in ("Label", "Image", "Box", "Button"):
                    draw(c, left, top, pdepth, count, ovr, (sx1, sy1))
        elif typ == "FontClip":
            # v1.6.23：位图数字条（skin=0-9 字形横条，sheet="0123456789"）按字形格切出来画 value
            stat["fontclip"] = stat.get("fontclip", 0) + 1
            skin = node.get("skin")
            sheet = node.get("sheet") or C.RENDER["fontclip_default_sheet"]
            val = str(node.get("value", ""))
            if not skin or not val:
                return
            p = index.lookup(skin[6:]) if skin.startswith("res://") else os.path.join(assets, skin.replace("/", os.sep))
            if not p or not os.path.exists(p):
                missing.append(skin)
                return
            im = Image.open(p).convert("RGBA")
            n = max(1, len(sheet))
            cw = im.width / float(n)
            ch = im.height
            adv = cw * (sy1 if sy1 else 1)
            total = adv * len(val)
            left, top = x - (w or 0) * ax, y - (h or 0) * ay
            al = node.get("align") or "left"
            if al == "center":
                cur = left + ((w or 0) - total) / 2.0
            elif al == "right":
                cur = left + (w or 0) - total
            else:
                cur = left
            for c in val:
                i = sheet.find(c)
                if i < 0:
                    cur += adv
                    continue
                g = im.crop((int(round(i * cw)), 0, int(round((i + 1) * cw)), ch))
                gh = (h or ch) * (sy1 if sy1 else 1)
                gw = cw * (sy1 if sy1 else 1)
                g = g.resize((max(1, int(round(gw))), max(1, int(round(gh)))), Image.LANCZOS)
                paste(g, cur, top)
                cur += adv
        elif typ == "Label":
            stat["label"] += 1
            text = node.get("text", "")
            if not text:
                return
            # prefab 内部（运行时才填数据的模板）的默认占位文案不画，避免 "Label/label" 干扰对比
            if pdepth > 0 and text in C.NAMING["placeholder_texts"]["render_label"]:
                return
            left, top = x - (w or 0) * ax, y - (h or 0) * ay
            over = draw_label(text, left, top, w or 0, h or 0, node.get("fontSize", C.RENDER["label_default_size"]) * sy1, node.get("color", C.RENDER["label_default_color"]),
                              node.get("stroke", 0) or 0, node.get("strokeColor", C.RENDER["label_default_stroke_color"]),
                              node.get("align") or "left", node.get("valign") or "top",
                              (node.get("leading", 0) or 0) * sy1, bool(node.get("wordWrap")))
            # 溢出只统计设计稿里固定尺寸的文本：fitContent=yes 引擎会自适应宽高，不会溢出；
            # prefab 内部的默认占位文案（pdepth>0，运行时由代码填）不算设计稿的问题
            if over and pdepth == 0 and node.get("fitContent") != "yes":
                stat["label_overflow"] += 1
                stat.setdefault("_ovf", []).append(str(text)[:24])
        elif typ == "Box":
            stat["box"] += 1
            for c in node.get("_$child") or []:
                draw(c, x, y, pdepth, count, ovr, (sx1, sy1))

    for c in d_lh.get("_$child") or []:
        draw(c, 0, 0)
    if missing:
        stat["missing_skin"] = len(missing)
    return canvas.convert("RGB"), stat, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--specs", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--preview", default=None, help="默认取 specs.json 同目录的 preview.png")
    ap.add_argument("--only", nargs="*", type=int, default=None)
    args = ap.parse_args()
    assets = os.path.join(args.project, "assets")
    specs_dir = os.path.dirname(os.path.abspath(args.specs))
    lh_dir = os.path.join(assets, args.out_dir.replace("/", os.sep))
    pv = args.preview or os.path.join(specs_dir, "preview.png")
    shot = Image.open(pv).convert("RGB") if os.path.exists(pv) else None
    if shot is None:
        print("!! 没有预览图，跳过对比（仅渲染 .lh）")
    specs = json.load(open(args.specs, encoding="utf-8"))
    from ts_selectors import sample_view
    from ts_cards import card_preview
    sample_index = AssetIndex(assets)

    def resolve_sample(uuid):
        path = sample_index.lookup(uuid)
        if path and path.lower().endswith(".lh"):
            with open(path, encoding="utf-8-sig") as handle:
                return json.load(handle)

    thumbs = []
    for u in specs:
        if args.only and u["index"] not in args.only:
            continue
        d = json.load(open(os.path.join(lh_dir, u["file"]), encoding="utf-8"))
        img, stat, missing = render_lh(d, assets)
        img.save(os.path.join(specs_dir, "check_%02d_lh.png" % u["index"]))
        sample = sample_view(u, d, resolve_sample)
        cards = card_preview(u["tree"], sample if sample is not None else d, resolve_sample)
        if cards is not None:
            sample = cards
        if sample is not None:
            filled, _, _ = render_lh(sample, assets)
            path = os.path.join(specs_dir, "check_%02d_samples.png" % u["index"])
            filled.save(path)
            print("设计样例模拟（不计入 MAE）", path)
        if shot is not None:
            ox, oy = int(round(u["origin"][0])), int(round(u["origin"][1]))
            ref = Image.new("RGB", (W, H), (30, 30, 30))
            sx0, sy0 = max(0, ox), max(0, oy)
            sx1, sy1 = min(shot.width, ox + W), min(shot.height, oy + H)
            if sx1 > sx0 and sy1 > sy0:
                ref.paste(shot.crop((sx0, sy0, sx1, sy1)), (sx0 - ox, sy0 - oy))
            ref.save(os.path.join(specs_dir, "check_%02d_ref.png" % u["index"]))
            side = Image.new("RGB", (W * 2 + 16, H), (30, 30, 30))
            side.paste(ref, (0, 0))
            side.paste(img, (W + 16, 0))
            side.save(os.path.join(specs_dir, "check_%02d_side.png" % u["index"]))
            t = Image.new("RGB", (360 * 2 + 8, 640 + 24), (20, 20, 20))
            t.paste(ref.resize((360, 640), Image.LANCZOS), (0, 24))
            t.paste(img.resize((360, 640), Image.LANCZOS), (368, 24))
            ImageDraw.Draw(t).text((6, 4), "#%02d %s | %s" % (u["index"], u["group"], u["file"]),
                                   font=_truetype(FONT, 14), fill=(255, 255, 255))
            thumbs.append(t)
            # 粗指标：整帧平均绝对差（0~255，含文字抗锯齿与字体差异，只作趋势参考）
            try:
                import numpy as np
                a = np.asarray(ref.convert("L"), dtype=np.int16)
                b = np.asarray(img.convert("L"), dtype=np.int16)
                stat["mean_abs_diff"] = round(float(np.abs(a - b).mean()), 2)
            except Exception:
                pass
        print("[%d] %-22s %s%s" % (u["index"], u["file"], stat, (" 缺skin=%d" % len(missing)) if missing else ""))
    if thumbs:
        cols = min(4, len(thumbs))
        rows = (len(thumbs) + cols - 1) // cols
        tw, th = thumbs[0].size
        sheet = Image.new("RGB", (cols * (tw + 6), rows * (th + 6)), (10, 10, 10))
        for i, t in enumerate(thumbs):
            sheet.paste(t, ((i % cols) * (tw + 6), (i // cols) * (th + 6)))
        sp = os.path.join(specs_dir, "check_sheet.png")
        sheet.save(sp)
        print("sheet:", sp, sheet.size)


if __name__ == "__main__":
    main()
