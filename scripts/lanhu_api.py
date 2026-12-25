# -*- coding: utf-8 -*-
"""蓝湖取数 + Sketch JSON -> raw-tree 提取（纯 Python，直连蓝湖 API）。

登录态复用 lanhu-mcp 的 cookie 文件 ~/.lanhu-mcp/cookie.json（由 lanhu-mcp 的登录流程写入）。
不依赖 lanhu-mcp 的 MCP 工具是否已注册到会话里。

raw-tree 提取是 lanhu-mcp/src/core/raw.ts 的 Python 移植，规则保持一致：
  * 坐标三种方言：bounds > flat(left/top/width/height) > _orgBounds
  * 画板 = 可见、有子节点、类型 layerSection/groupLayer/group、尺寸约 720x1280 的顶层组
  * 节点坐标已减去画板左上角；同名画板加 #2 后缀
"""
import json
import math
import os
import re
import sys
import urllib.parse

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ts_config as C  # noqa: E402

LH = C.LANHU
BASE_URL = LH["base_url"]
COOKIE_FILE = os.path.expanduser(LH["cookie_file"])


def _int_canvas():
    return int(C.CANVAS_W), int(C.CANVAS_H)


class LanhuError(RuntimeError):
    pass


def load_auth(cookie_file=None):
    path = cookie_file or os.environ.get("LANHU_COOKIE_FILE") or COOKIE_FILE
    if not os.path.exists(path):
        raise LanhuError("找不到蓝湖登录态 %s；请先用 lanhu-mcp 的 lanhu_login 登录一次" % path)
    d = json.load(open(path, encoding="utf-8"))
    cookie = d.get("cookie")
    if not cookie:
        raise LanhuError("蓝湖登录态文件里没有 cookie：%s" % path)
    return cookie, d.get("userAgent")


# --------------------------------------------------------------------------- URL
def parse_lanhu_url(url):
    """解析蓝湖设计稿链接 -> {team_id, project_id, image_id, child_id, version_id}"""
    param_str = url.strip()
    if param_str.startswith("http"):
        frag = param_str.split("#", 1)
        if len(frag) < 2:
            raise LanhuError("无效的蓝湖 URL（缺少 # 后的参数）: %s" % url)
        fragment = frag[1]
        param_str = fragment.split("?", 1)[1] if "?" in fragment else fragment
    if param_str.startswith("?"):
        param_str = param_str[1:]
    params = {}
    for part in param_str.split("&"):
        if "=" in part:
            k, v = part.split("=", 1)
            params[k] = urllib.parse.unquote(v)
    team_id = params.get("tid") or params.get("team_id")
    project_id = params.get("pid") or params.get("project_id")
    image_id = params.get("image_id") or params.get("docId") or params.get("imageId")
    child_id = params.get("child")
    version_id = params.get("versionId") or params.get("version_id")
    if not project_id or not team_id:
        raise LanhuError("URL 解析失败：缺少 pid / tid 参数（%s）" % url)
    return {"team_id": team_id, "project_id": project_id, "image_id": image_id or None,
            "child_id": child_id or None, "version_id": version_id or None}


def pick_image_id(parsed, explicit=None):
    """detailDetach 链接里 image_id 常是父图，child 才是当前打开的设计稿。"""
    if explicit:
        return explicit, "explicit"
    if parsed.get("child_id"):
        return parsed["child_id"], "child"
    if parsed.get("image_id"):
        return parsed["image_id"], "url"
    return None, None


# --------------------------------------------------------------------------- client
class Lanhu:
    def __init__(self, cookie=None, ua=None, cookie_file=None):
        c, u = (cookie, ua) if cookie else load_auth(cookie_file)
        self.s = requests.Session()
        lh = C.LANHU
        self.s.headers.update({
            "User-Agent": u or lh["user_agent"],
            "Referer": lh["referer"],
            "Accept": "application/json, text/plain, */*",
            "Cookie": c,
            "request-from": "web",
            "real-path": "/item/project/product",
        })

    def _get_json(self, url, params=None, timeout=40):
        r = self.s.get(url, params=params, timeout=timeout)
        if r.status_code in (401, 403):
            raise LanhuError("蓝湖鉴权失败 HTTP %s（cookie 过期，重新登录 lanhu-mcp 即可）" % r.status_code)
        try:
            return r.json()
        except Exception:
            raise LanhuError("蓝湖返回非 JSON（HTTP %s）: %s" % (r.status_code, r.text[:200]))

    def list_designs(self, team_id, project_id):
        d = self._get_json(BASE_URL + "/api/project/images", {
            "project_id": project_id, "team_id": team_id, "dds_status": 1,
            "position": 1, "show_cb_src": 1, "comment": 1,
        })
        if d.get("code") != "00000":
            raise LanhuError("蓝湖 API 错误: %s (code=%s)" % (d.get("msg"), d.get("code")))
        data = d.get("data") or {}
        imgs = data.get("images") or []
        return data.get("name") or "", [{
            "id": i.get("id"), "name": i.get("name"), "width": i.get("width"),
            "height": i.get("height"), "update_time": i.get("update_time"),
        } for i in imgs]

    def get_design_json(self, team_id, project_id, image_id):
        d = self._get_json(BASE_URL + "/api/project/image", {
            "image_id": image_id, "project_id": project_id, "team_id": team_id, "dds_status": 1,
        })
        result = d.get("result") or d.get("data") or {}
        versions = result.get("versions") or []
        if not versions or not versions[0].get("json_url"):
            raise LanhuError("取设计稿 JSON URL 失败: %s" % json.dumps(d, ensure_ascii=False)[:300])
        v = versions[0]
        json_url = v["json_url"]
        if json_url.startswith("//"):
            json_url = "https:" + json_url
        preview_url = result.get("url") or v.get("url") or ""
        r = self.s.get(json_url, timeout=120)
        r.raise_for_status()
        sketch = r.json()
        meta = sketch.get("meta") or {}
        sd = C.LANHU["slice_scale_default"]
        slice_scale = sketch.get("sliceScale") or sketch.get("exportScale") or meta.get("sliceScale") or sd
        is_figma = (meta.get("host") or {}).get("name") == "figma"
        try:
            slice_scale = float(slice_scale)
        except Exception:
            slice_scale = sd
        return {"sketch": sketch, "slice_scale": slice_scale, "is_figma": is_figma, "preview_url": preview_url}

    def download_image(self, url):
        if url.startswith("//"):
            url = "https:" + url
        r = self.s.get(url, timeout=120, headers={"Accept": "image/*", "Referer": C.LANHU["referer"]})
        r.raise_for_status()
        return r.content


# --------------------------------------------------------------------------- raw.ts port
def _num(v):
    if isinstance(v, bool):
        return 0
    if isinstance(v, (int, float)) and math.isfinite(v):
        return v
    return 0


def _color_to_hex(c):
    if not c:
        return None
    if isinstance(c, str):
        return c.upper() if c.startswith("#") else None
    if isinstance(c, dict) and isinstance(c.get("value"), dict):
        c = c["value"]
    r = c.get("r", c.get("red"))
    g = c.get("g", c.get("green"))
    b = c.get("b", c.get("blue"))
    r, g, b = _num(r), _num(g), _num(b)
    if r == 0 and g == 0 and b == 0 and not c.get("r") and not c.get("red"):
        return None
    return "#%02X%02X%02X" % (round(r), round(g), round(b))


def _is_n(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def layer_box(layer):
    b = layer.get("bounds") if isinstance(layer, dict) else None
    if isinstance(b, dict) and all(_is_n(b.get(k)) for k in ("left", "top", "right", "bottom")):
        return {"left": b["left"], "top": b["top"], "width": b["right"] - b["left"], "height": b["bottom"] - b["top"]}
    if isinstance(layer, dict) and all(_is_n(layer.get(k)) for k in ("left", "top", "width", "height")):
        return {"left": layer["left"], "top": layer["top"], "width": layer["width"], "height": layer["height"]}
    ob = layer.get("_orgBounds") if isinstance(layer, dict) else None
    if isinstance(ob, dict):
        return {"left": _num(ob.get("left")), "top": _num(ob.get("top")),
                "width": _num(ob.get("right")) - _num(ob.get("left")),
                "height": _num(ob.get("bottom")) - _num(ob.get("top"))}
    return {"left": 0, "top": 0, "width": 0, "height": 0}


def classify_layer(layer):
    typ = str(layer.get("type") or "")
    if typ in ("textLayer", "text") or layer.get("textInfo"):
        return "text"
    if (layer.get("isAsset") or layer.get("isSlice") or layer.get("images")
            or (layer.get("image") or {}).get("imageUrl") or (layer.get("ddsImage") or {}).get("imageUrl")):
        return "image"
    if typ in ("layerSection", "groupLayer") or len(layer.get("layers") or []) > 0:
        return "container"
    if any(s in typ for s in ("shape", "rect", "oval")) or layer.get("fills"):
        return "shape"
    return "unknown"


def _to_node(layer, ox, oy):
    if not layer or layer.get("visible") is False or layer.get("opacity") == 0:
        return None
    name = str(layer.get("name") or "")
    if name.startswith(tuple(C.LANHU["skip_prefixes"])):
        return None
    box = layer_box(layer)
    node = {"name": name, "type": classify_layer(layer),
            "x": box["left"] - ox, "y": box["top"] - oy,
            "width": box["width"], "height": box["height"],
            "visible": layer.get("visible") is not False}
    if layer.get("pixels"):
        node["pixel"] = True   # PS 位图层（整张位图，不是切图）
    if node["type"] == "text":
        ti = layer.get("textInfo") or layer.get("textStyle") or {}
        raw_text = ti.get("text", layer.get("textContent", layer.get("text", layer.get("value", ""))))
        if not isinstance(raw_text, str):
            raw_text = str(raw_text) if raw_text is not None else ""
        ts = {
            "text": raw_text,
            "size": _num(ti.get("size", ti.get("fontSize"))) or None,
            "color": _color_to_hex(ti.get("color")),
            "bold": bool(ti.get("bold")),
            "font": ti.get("fontPostScriptName") or ti.get("fontName"),
            "align": ti.get("justification") or ti.get("align"),
            "leading": _num(ti.get("leading", ti.get("lineHeight"))) or None,
        }
        # 与 raw.ts 一致：值为 undefined 的字段不落盘
        node["textStyle"] = {k: v for k, v in ts.items() if v is not None}
    kids = [_to_node(c, ox, oy) for c in (layer.get("layers") or layer.get("children") or [])]
    kids = [k for k in kids if k is not None]
    if kids:
        node["children"] = kids
    return node


def is_artboard_layer(layer):
    """能否作为「一屏画板组」：可见、有子节点、类型是组、尺寸约 720x1280。

    宽度放宽到 650~920（实测有画板组 803 宽，是某个溢出元素把组 bbox 撑大了，仍是一屏）。
    """
    if not layer or layer.get("visible") is False or layer.get("opacity") == 0:
        return False
    if layer.get("type") == "backgroundLayer":
        return False
    lh = C.LANHU
    det = lh["detect"]
    name = str(layer.get("name") or "").strip()
    if name == lh["skip_name"]:
        return False
    if not (isinstance(layer.get("layers"), list) and len(layer["layers"]) > 0):
        return False
    if layer.get("type") not in lh["board_types"]:
        return False
    b = layer_box(layer)
    return det["board_w"][0] <= b["width"] <= det["board_w"][1] and det["board_h"][0] <= b["height"] <= det["board_h"][1]


def extract_artboards(sketch):
    return _collect(sketch)[0]


def _hidden_or_bg(l):
    """不参与成画的顶层图层：隐藏/全透明/背景层/名为「背景」/蓝湖标注层。"""
    if not isinstance(l, dict) or l.get('visible') is False or l.get('opacity') == 0:
        return True
    if l.get('type') == 'backgroundLayer':
        return True
    nm = str(l.get('name') or '')
    if nm.strip() == C.LANHU["skip_name"] or nm.startswith(tuple(C.LANHU["skip_prefixes"])):
        return True
    return False


def _is_full_size_layer(l):
    """整屏大小的位图/图层（>=650x1200）——散件平铺的一屏常由它定义边界。"""
    det = C.LANHU["detect"]
    b = layer_box(l)
    return b["width"] >= det["full_min_w"] and b["height"] >= det["full_min_h"]


def _tight_box(layer, _depth=0):
    """递归收紧包围盒：Sketch 脏 bounds 的组（bounds 被撑成整板 2220x1280，子层其实只占一屏）
    取其子层并集；正常组（不超出整屏容差）保持自身 bounds（子层可能带外扩光效/编号）。"""
    lh = C.LANHU
    det = lh["detect"]
    cw, ch = _int_canvas()
    own = layer_box(layer)
    kids = [k for k in (layer.get("layers") or []) if isinstance(k, dict) and k.get("visible") is not False]
    if not kids or layer.get("type") not in lh["board_types"]:
        return own
    boxes = [b for b in (_tight_box(k, _depth + 1) for k in kids) if b["width"] > 0 and b["height"] > 0]
    if not boxes:
        return own
    l0 = min(b["left"] for b in boxes)
    t0 = min(b["top"] for b in boxes)
    l1 = max(b["left"] + b["width"] for b in boxes)
    t1 = max(b["top"] + b["height"] for b in boxes)
    u = {"left": l0, "top": t0, "width": l1 - l0, "height": t1 - t0}
    if own["width"] <= cw + det["stretched_pad_w"] and own["height"] <= ch + det["stretched_pad_h"]:
        return own
    if u["width"] * u["height"] < own["width"] * own["height"]:
        return u
    return own


def _stretched_screen(layer):
    """脏 bounds 的画板组：组类型 + 多子层 + 自身 bounds 明显大于紧包围盒，且紧内容约一屏大小。
    返回按紧包围盒右下角对齐到整屏的屏幕矩形（多出的左/上溢出像负原点一样被屏幕裁掉）；不是则 None。"""
    lh = C.LANHU
    det = lh["detect"]
    cw, ch = _int_canvas()
    if not isinstance(layer, dict) or layer.get("type") not in lh["board_types"]:
        return None
    if layer.get("visible") is False or layer.get("opacity") == 0 or _hidden_or_bg(layer):
        return None
    kids = layer.get("layers")
    if not (isinstance(kids, list) and len(kids) >= det["stretched_min_layers"]):
        return None
    ob = layer_box(layer)
    tb = _tight_box(layer)
    if tb["width"] <= 0 or tb["height"] <= 0:
        return None
    if abs(tb["width"] - cw) > det["stretched_pad_w"] or abs(tb["height"] - ch) > det["stretched_pad_h"]:
        return None
    if ob["width"] * ob["height"] < tb["width"] * tb["height"] * det["stretched_own_area_ratio"]:
        return None
    ox = max(0, tb["left"] + tb["width"] - cw)
    oy = max(0, tb["top"] + tb["height"] - ch)
    return {"left": ox, "top": oy, "width": cw, "height": ch, "rect": (ox, oy, ox + cw, oy + ch)}


def _canon_size(b):
    """画板组尺寸规范化：正常范围保留原值；被溢出撑大的组（如 803 宽）按 720x1280 建屏。"""
    det = C.LANHU["detect"]
    cw, ch = _int_canvas()
    w = b["width"] if det["canon_w"][0] <= b["width"] <= det["canon_w"][1] else cw
    h = b["height"] if det["canon_h"][0] <= b["height"] <= det["canon_h"][1] else ch
    return w, h


def _collect(sketch):
    """返回 (artboards, nodes)。

    设计稿在 board.visible 里常见三种组织（可混用）：
      A. 多画板：若干 ~720x1280 的 layerSection/group（每个一屏，如军团02）；
      B. 散件平铺：没有画板组，整块 board 就是一屏，图层直接平铺（如 签到福利01）；
      C. 散件屏 + 共享浮层：多屏排版里某屏是散件（靠整屏大图层定界），且设计常把弹窗/按钮等浮层
         直接挂在 board 顶层、而不是放进画板组（如 邮件详情、排行榜第 4 屏）。
    处理：先找画板组；散件屏用整屏图层补；其余顶层图层按「中心点到画板矩形距离」归属到最近的一屏，
    并按原 z 序叠在画板组之上（顶层列表里排在组前面的算更上层）。
    """
    board = sketch.get("board") or {}
    vis = board.get("visible")
    artboards, nodes = [], {}
    if not isinstance(vis, list):
        return artboards, nodes
    cand = [l for l in vis if is_artboard_layer(l) or _stretched_screen(l)]
    cand_ids = {id(x) for x in cand}
    outside = [l for l in vis if id(l) not in cand_ids and not _hidden_or_bg(l)]
    lh = C.LANHU
    det = lh["detect"]
    tol = det["match_tol"]
    cw, ch = _int_canvas()
    bw = _num(board.get("width")) or cw
    bh = _num(board.get("height")) or ch

    def add_flat(name, raw_kids, ox=0, oy=0, w=None, h=None):
        nodes[name] = [k for k in (_to_node(c, ox, oy) for c in raw_kids) if k is not None]
        artboards.append({"name": name, "left": ox, "top": oy, "width": w or bw, "height": h or bh,
                          "children": len(nodes[name])})

    # 单屏散件稿：板宽只有一屏，且画板组不存在或只是夹带的页签栏组
    if bw <= det["single_board_max_w"] and ((not cand and outside) or (cand and len(outside) >= det["single_board_min_outside"] and len(outside) > det["single_board_ratio"] * len(cand))):
        add_flat(str(board.get("name") or "").strip() or lh["naming"]["default_board"], [l for l in vis if not _hidden_or_bg(l)])
        return artboards, nodes

    # ---------- 多屏：画板组 + 散件屏
    screens = []
    for g in cand:
        b = layer_box(g)
        st = None if is_artboard_layer(g) else _stretched_screen(g)
        if st:
            # 脏 bounds 的画板组（如「排行奖励」bounds=整板 2220x1280）：按紧内容定屏幕矩形
            screens.append({"left": st["left"], "top": st["top"], "width": st["width"], "height": st["height"],
                            "rect": st["rect"], "group": g, "overlays": [], "bg_name": ""})
            continue
        w, h = _canon_size(b)
        screens.append({"left": b["left"], "top": b["top"], "width": w, "height": h,
                        "rect": (b["left"], b["top"], b["left"] + b["width"], b["top"] + b["height"]),
                        "group": g, "overlays": [], "bg_name": ""})
    for l in outside:
        if not _is_full_size_layer(l):
            continue
        b = layer_box(l)
        cx, cy = b["left"] + b["width"] / 2.0, b["top"] + b["height"] / 2.0
        hit = next((s for s in screens if s["rect"][0] <= cx <= s["rect"][2] and s["rect"][1] <= cy <= s["rect"][3]), None)
        if hit is not None:
            # Sketch 编组 bounds 被撑大的画板组（如 2921x1607 跨了多屏，中心落进别的屏里）：
            # 自身 left/top 没被任何屏占用、是组且把已有屏整个包住 → 仍按它自己的 left/top 建一屏
            r0, t0, r1, t1 = b["left"], b["top"], b["left"] + b["width"], b["top"] + b["height"]
            stretched = (l.get("type") in lh["board_types"]
                         and len(l.get("layers") or []) >= det["stretched_min_layers"]
                         and r0 <= hit["left"] and t0 <= hit["top"] and r1 >= hit["rect"][2] and t1 >= hit["rect"][3]
                         and not any(abs(s["left"] - r0) <= tol and abs(s["top"] - t0) <= tol for s in screens))
            if not stretched:
                continue
            screens.append({"left": r0, "top": t0, "width": cw, "height": ch,
                            "rect": (r0, t0, r0 + cw, t0 + ch),
                            "group": l, "overlays": [], "bg_name": ""})
            continue
        if any(abs(s["left"] - b["left"]) <= tol and abs(s["top"] - b["top"]) <= tol for s in screens):
            continue
        screens.append({"left": b["left"], "top": b["top"], "width": cw, "height": ch,
                        "rect": (b["left"], b["top"], b["left"] + cw, b["top"] + ch),
                        "group": None, "overlays": [], "bg_name": str(l.get("name") or "")})
    if not screens:
        add_flat(str(board.get("name") or "").strip() or lh["naming"]["default_board"], [l for l in vis if not _hidden_or_bg(l)])
        return artboards, nodes

    # 顶层图层归属最近的一屏（矩形距离，平手时看中心距离）
    for l in outside:
        b = layer_box(l)
        cx, cy = b["left"] + b["width"] / 2.0, b["top"] + b["height"] / 2.0
        best, bestkey = None, None
        for si, s in enumerate(screens):
            r = s["rect"]
            d = max(r[0] - cx, 0.0, cx - r[2]) + max(r[1] - cy, 0.0, cy - r[3])
            key = (round(d, 2), abs(cx - (r[0] + r[2]) / 2.0) + abs(cy - (r[1] + r[3]) / 2.0))
            if bestkey is None or key < bestkey:
                best, bestkey = si, key
        if best is not None and bestkey[0] <= det["overlay_max_dist"]:
            screens[best]["overlays"].append(l)

    order = {id(l): i for i, l in enumerate(vis)}
    # 跨屏残留：画板组里偶尔夹着另一个画板组/散件屏的整组副本（Sketch 里嵌套进了别屏的组，
    # 如 组 10 里嵌了主界面 组 7，宽 2921>720 明显不是一屏）——按 bbox 对上顶层屏组就剔除
    refs = []
    for si, s in enumerate(screens):
        gl = s["group"]
        if gl is not None:
            refs.append((si, id(gl), layer_box(gl)))
        for l in s.get("overlays") or []:
            if _is_full_size_layer(l):
                refs.append((si, id(l), layer_box(l)))

    def _foreign(child, own_si):
        # 只认「成组的图层」（layerSection/groupLayer/group 且有子层）：整屏背景位图 bbox 也等于屏，
        # 但那是本屏的底图，不能按 bbox 误杀
        if child.get("type") not in lh["board_types"] or not (child.get("layers") or []):
            return False
        cb = layer_box(child)
        for si, rid, rb in refs:
            if si == own_si:
                continue
            if abs(cb["left"] - rb["left"]) <= tol and abs(cb["top"] - rb["top"]) <= tol \
                    and abs(cb["width"] - rb["width"]) <= tol and abs(cb["height"] - rb["height"]) <= tol:
                return True
        return False

    seen = {}
    for si, s in enumerate(screens):
        g = s["group"]
        # NEG_ORIGIN_CLAMP：画板组越过整板左/上边界（如「秘境排行」left=-12、宽 732 盖住整板 -12..720）时，
        # 整板预览和游戏屏幕都从 0 起——画板起点按 0 对齐，越界的那一截自然成为负坐标溢出（被屏幕裁掉）。
        # 不夹的话子节点会全部按 -(-12)=+12 右移，右缘还丢 12px；origin 也随之记 0（对照图裁切才对得上预览）。
        ox, oy = max(0, s["left"]), max(0, s["top"])
        if g is not None:
            gi = order[id(g)]
            above = [l for l in s["overlays"] if order[id(l)] < gi]
            below = [l for l in s["overlays"] if order[id(l)] > gi]
            raw_kids = above + list(g.get("layers") or []) + below
            name = str(g.get("name") or "")
        else:
            raw_kids = list(s["overlays"])
            base = s.get("bg_name") or (str(raw_kids[0].get("name") or "") if raw_kids else lh["naming"]["floating_fallback"])
            nmf = lh["naming"]
            name = nmf["floating_fmt"] % (int(round(ox)), base[:nmf["floating_base_max"]])
        # 宽 >720 的嵌套整组副本不属于本屏（项目默认 720x1280，超过 720 必是另一个独立 UI）
        raw_kids = [c for c in raw_kids if not _foreign(c, si)]
        base_name = name
        seen[base_name] = seen.get(base_name, 0) + 1
        if seen[base_name] > 1:
            name = base_name + lh["naming"]["dup_suffix"] + str(seen[base_name])
        kids = [k for k in (_to_node(c, ox, oy) for c in raw_kids) if k is not None]
        artboards.append({"name": name, "left": ox, "top": oy, "width": s["width"], "height": s["height"],
                          "children": len(kids)})
        nodes[name] = kids
    return artboards, nodes


def to_raw_design(sketch):
    artboards, nodes = _collect(sketch)
    board = sketch.get("board") or {}
    return {
        "boardName": str(board.get("name") or ""),
        "boardWidth": _num(board.get("width")),
        "boardHeight": _num(board.get("height")),
        "sliceScale": _num(sketch.get("sliceScale")) or C.LANHU["slice_scale_default"],
        "artboards": artboards,
        "nodes": nodes,
    }


def count_nodes(nodes):
    n = 0
    for node in nodes or []:
        n += 1
        if node.get("children"):
            n += count_nodes(node["children"])
    return n


if __name__ == "__main__":
    # 自检：python lanhu_api.py "<lanhu url>"
    sys.stdout.reconfigure(encoding="utf-8")
    p = parse_lanhu_url(sys.argv[1])
    print(p)
    iid, src = pick_image_id(p)
    print("image_id=", iid, "source=", src)
