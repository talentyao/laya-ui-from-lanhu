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

BASE_URL = "https://lanhuapp.com"
COOKIE_FILE = os.path.join(os.path.expanduser("~"), ".lanhu-mcp", "cookie.json")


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
        self.s.headers.update({
            "User-Agent": u or "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://lanhuapp.com/web/",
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
        slice_scale = sketch.get("sliceScale") or sketch.get("exportScale") or meta.get("sliceScale") or 2
        is_figma = (meta.get("host") or {}).get("name") == "figma"
        try:
            slice_scale = float(slice_scale)
        except Exception:
            slice_scale = 2.0
        return {"sketch": sketch, "slice_scale": slice_scale, "is_figma": is_figma, "preview_url": preview_url}

    def download_image(self, url):
        if url.startswith("//"):
            url = "https:" + url
        r = self.s.get(url, timeout=120, headers={"Accept": "image/*", "Referer": "https://lanhuapp.com/web/"})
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
    if name.startswith("__lanhu") or name.startswith("_annotation"):
        return None
    box = layer_box(layer)
    node = {"name": name, "type": classify_layer(layer),
            "x": box["left"] - ox, "y": box["top"] - oy,
            "width": box["width"], "height": box["height"],
            "visible": layer.get("visible") is not False}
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
    if not layer or layer.get("visible") is False or layer.get("opacity") == 0:
        return False
    if layer.get("type") == "backgroundLayer":
        return False
    name = str(layer.get("name") or "").strip()
    if name == "背景":
        return False
    if not (isinstance(layer.get("layers"), list) and len(layer["layers"]) > 0):
        return False
    if layer.get("type") not in ("layerSection", "groupLayer", "group"):
        return False
    b = layer_box(layer)
    return 700 <= b["width"] <= 770 and 1240 <= b["height"] <= 1320


def extract_artboards(sketch):
    return _collect(sketch)[0]


def _hidden_or_bg(l):
    """不参与成画的顶层图层：隐藏/全透明/背景层/名为「背景」/蓝湖标注层。"""
    if not isinstance(l, dict) or l.get('visible') is False or l.get('opacity') == 0:
        return True
    if l.get('type') == 'backgroundLayer':
        return True
    nm = str(l.get('name') or '')
    if nm.strip() == '背景' or nm.startswith('__lanhu') or nm.startswith('_annotation'):
        return True
    return False


def _collect(sketch):
    """返回 (artboards, nodes)。

    两种设计稿组织方式：
      A. 多画板：board.visible 下是若干 ~720x1280 的 layerSection/group，每个是一屏（军团02/竞技场1…）；
      B. 散件平铺：整块 board 就是一屏，图层直接平铺在 board.visible 下（签到福利01/限时礼包…），
         其中可能夹一个 720x1275 左右的「组 1」（只是底部页签栏）会被误当画板。
    判定：没有任何画板组，或画板组之外还有大量可见顶层图层（>=6 且超过画板组数的 2 倍）→ 走 B：整板当 1 个画板。
    """
    vis = (sketch.get("board") or {}).get("visible")
    artboards, nodes = [], {}
    if not isinstance(vis, list):
        return artboards, nodes
    cand = [l for l in vis if is_artboard_layer(l)]
    cand_ids = {id(x) for x in cand}
    outside = [l for l in vis if id(l) not in cand_ids and not _hidden_or_bg(l)]
    flat = (len(cand) == 0 and len(outside) > 0) or (len(cand) > 0 and len(outside) >= 6 and len(outside) > 2 * len(cand))
    board = sketch.get("board") or {}
    if flat:
        name = str(board.get("name") or "").strip() or "画板1"
        bw = _num(board.get("width")) or 720
        bh = _num(board.get("height")) or 1280
        kids = [_to_node(l, 0, 0) for l in vis if not _hidden_or_bg(l)]
        nodes[name] = [k for k in kids if k is not None]
        artboards.append({"name": name, "left": 0, "top": 0, "width": bw, "height": bh,
                          "children": len(nodes[name])})
        return artboards, nodes
    seen = {}
    for layer in cand:
        b = layer_box(layer)
        ox, oy = b["left"], b["top"]
        name = str(layer.get("name") or "")
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            name = name + "#" + str(seen[name])
        artboards.append({"name": name, "left": ox, "top": oy, "width": b["width"],
                          "height": b["height"], "children": len(layer.get("layers") or [])})
        kids = [_to_node(c, ox, oy) for c in (layer.get("layers") or [])]
        nodes[name] = [k for k in kids if k is not None]
    return artboards, nodes


def to_raw_design(sketch):
    artboards, nodes = _collect(sketch)
    board = sketch.get("board") or {}
    return {
        "boardName": str(board.get("name") or ""),
        "boardWidth": _num(board.get("width")),
        "boardHeight": _num(board.get("height")),
        "sliceScale": _num(sketch.get("sliceScale")) or 2,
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
