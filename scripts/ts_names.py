# -*- coding: utf-8 -*-
"""切图名清理、占位名登记与结构整理（脚本只做确定性结构处理，不猜语义名）。"""
import os
import re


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


def ascii_ok_name(v):
    return bool(re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", v or ""))
