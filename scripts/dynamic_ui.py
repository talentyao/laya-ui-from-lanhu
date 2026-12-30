"""Inspect dynamic UI contracts. No design brief or writes to project assets required."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re


def walk(tree, parent=""):
    props = tree["props"]
    path = parent + "/" + str(props.get("name") or tree.get("type"))
    yield path, tree
    if tree.get("type") != "List":
        for child in tree.get("children", []):
            yield from walk(child, path)


def from_lh(node):
    return {"type": node.get("_$type", "Prefab"), "props": node,
            "children": [from_lh(c) for c in node.get("_$child", [])]}


def reference(project, filename):
    """Only a unique generated class pointing at the exact .lh can supply evidence."""
    stem = Path(filename).stem
    if not re.fullmatch(r"\w+", stem):
        return None
    paths = list((project / "src").rglob(stem + ".generated.ts"))
    if len(paths) != 1:
        return None
    source = paths[0]
    text = source.read_text("utf-8-sig")
    match = re.search(r"pages/[\w/.-]+\.lh\b", text)
    if not match or Path(match[0]).name != filename or ".." in Path(match[0]).parts:
        return None
    lh = project / "assets" / match[0]
    ts = source.with_name(stem + ".ts")
    if not lh.is_file() or not ts.is_file():
        return None
    root = json.loads(lh.read_text("utf-8-sig"))
    if not root.get("_$runtime"):
        return None
    code = ts.read_text("utf-8-sig")
    fields = {}
    for name, typ in re.findall(r"public\s+(\w+)!:\s*Laya\.(\w+)", text):
        uses = re.findall(r"\b(?:t|this)\." + re.escape(name) + r"\.(\w+)", code)
        fields[name] = (typ, sorted(set(uses)))
    return match[0], from_lh(root), fields


def classify(node):
    p = node["props"]
    typ = node.get("type")
    if typ == "List":
        return "列表", "高", "检查空列表、单项、超屏滚动和复用重置"
    if typ == "Button":
        return "按钮", "高", "核对点击范围、选中态和禁用态"
    if typ == "Label":
        text = str(p.get("text") or "")
        for pattern, role in [(r"\d{1,3}[:：]\d{2}", "时间"),
                              (r"\d+\s*/\s*\d+", "进度"),
                              (r"^[￥¥]?\d+(?:[.,]\d+)?[%万亿]?$", "数值")]:
            if re.search(pattern, text):
                return role, "中", "替换长文本检查截断，确认是否动态赋值"
    return None


def layout_checks(tree, parent=""):
    """Surface repeated cards and single-row scroll ambiguity without editing geometry."""
    p = tree["props"]
    path = parent + "/" + str(p.get("name") or tree["type"])
    if tree["type"] == "List":
        if (p.get("repeatY") == 1 and isinstance(p.get("repeatX"), (int, float))
                and p["repeatX"] > 1 and p.get("scrollType") == 2):
            yield f"{path} 单行多列配置纵向滚动，核对横滑或换行、实际可见数和溢出提示"
    groups = defaultdict(list)
    for child in tree.get("children", []):
        yield from layout_checks(child, path)
        q = child["props"]
        if child["type"] != "Box" or q.get("visible") is False:
            continue
        dims = q.get("width"), q.get("height")
        xy = q.get("x", 0), q.get("y", 0)
        if not all(isinstance(v, (float, int)) for v in dims + xy) or min(dims) <= 0:
            continue
        # Require two common text slots, but allow other badges and controls to vary.
        labels = {str(c["props"].get("text") or "").strip() for c in child.get("children", [])
                  if c["type"] in ("Text", "Label")}
        for label in sorted(labels - {""}):
            groups[dims, label].append((xy, labels))
    seen = set()
    for (dims, _), cards in groups.items():
        positions = frozenset(xy for xy, labels in cards)
        if len(positions) < 4 or len(positions) != len(cards) or positions in seen:
            continue
        xs, ys = (sorted({pt[i] for pt in positions}) for i in (0, 1))
        if (min(len(xs), len(ys)) < 2 or len(xs) * len(ys) > len(cards) * 1.5
                or len(set.intersection(*(labels for xy, labels in cards)) - {""}) < 2):
            continue
        if any(min(b-a for a, b in zip(axis, axis[1:])) < size * .9
               for axis, size in zip((xs, ys), dims)):
            continue
        seen.add(positions)
        yield f"{path} {len(cards)} 个同尺寸卡片分布在 {len(xs)} 列 {len(ys)} 行，核对网格 List、差异状态和独立遮罩"


def inspect_unit(project, unit, apply=False):
    tree = unit["tree"]
    props = tree["props"]
    from list_check import scan_unlinked
    rows, issues, changes = [], [], []
    by_name = defaultdict(list)
    for path, node in walk(tree):
        p = node["props"]
        by_name[p.get("name")].append(node)
        role = classify(node)
        if role:
            rows.append([path, *role])
        if p.get("visible") is False:
            rows.append([path, "默认隐藏", "高", "检查状态切换与复用重置"])
        if node.get("type") == "List":
            above, _ = scan_unlinked(tree, p.get("name"), project)
            for layer in above:
                issues.append(f"{path} 上方有独立节点 {layer['name']}，相交 {layer['cover']}%，核对滚动和点击")
            children = node.get("children") or []
            if len(children) != 1:
                issues.append(path + " 需核对 itemRender 数量")
            elif children[0].get("children"):
                for sub, child in walk(children[0], path):
                    desc = classify(child)
                    if desc:
                        rows.append([sub, *desc])
                    if child["props"].get("visible") is False:
                        rows.append([sub, "模板隐藏态", "高", "复用时重置"])
    issues.extend(layout_checks(tree))
    try:
        ref = reference(project, unit["file"])
    except (OSError, ValueError) as exc:
        issues.append("工程参照不可读 " + str(exc))
        ref = None
    if ref:
        rel, old, fields = ref
        orig = old["props"]
        known = {(n["props"].get("name"), n["type"]) for _, n in walk(old)
                 if n["props"].get("_$var")}
        matches = []
        for name, (typ, uses) in fields.items():
            candidate = by_name[name]
            if len(candidate) != 1 or candidate[0]["type"] != typ or (name, typ) not in known:
                actual = "、".join(n["type"] for n in candidate) or "缺失"
                issues.append(f"核对原字段 {name}，预期单个 {typ}，当前 {actual}。检查公开标记及组件接口")
                continue
            if uses:
                matches.append((name, candidate[0]))
                rows.append([name, typ, "高", "原业务代码使用 " + ", ".join(uses)])
        # Do not transfer bindings on partial or ambiguous matches.
        if (apply and not issues and len(matches) >= 2 and unit["file"].endswith("View.lh")
                and tree["type"] == old["type"] == "Box"
                and all(props.get(k) == orig.get(k) and props.get(k) for k in ("width", "height"))):
            for name, node in matches:
                node["_export"] = True
                changes.append("公开字段 " + name)
            edges = ("left", "right", "top", "bottom")
            if (all(orig.get(k) == 0 for k in edges)
                    and not any(k in props for k in (*edges, "centerX", "centerY", "anchorX", "anchorY"))
                    and not any(props.get(k) for k in ("x","y"))):
                props.update(dict.fromkeys(edges, 0))
                changes.append("沿用原页面根节点四边约束")
    if props.get("height") == 1280 and props.get("width") == 720:
        issues.append("用不同逻辑高度复核顶栏、底栏、列表与弹窗定位")
    return dict(file=unit["file"], reference=ref[0] if ref else None,
                nodes=rows, review=issues, changes=changes)


def compact(reports):
    """Group identical checks without dropping node paths or findings."""
    lines = []
    common = []
    if len(reports) > 1:
        common = [msg for msg in dict.fromkeys(reports[0]["review"])
                  if all(msg in r["review"] for r in reports[1:])]
        lines.extend("! 全部画板 · " + msg for msg in common)
    for r in reports:
        lines.append(f"{r['file']} ← {r['reference'] or '无参照'}")
        groups = defaultdict(list)
        for path, role, confidence, reason in r["nodes"]:
            groups[role, confidence, reason].append(path.removeprefix("/Root/"))
        for (role, confidence, reason), names in groups.items():
            lines.append(f"{role}({confidence}) {' '.join(names)} · {reason}")
        lines.extend("+ " + x for x in r["changes"])
        lines.extend("! " + x for x in r["review"] if x not in common)
    return "\n".join(lines) + "\n"


def write_report(project, units, out, apply=False):
    reports = [inspect_unit(Path(project), u, apply) for u in units]
    base = Path(out)
    base.with_suffix(".dynamic.txt").write_text(compact(reports), "utf8")
    base.with_suffix(".dynamic.json").write_text(json.dumps(reports, ensure_ascii=False, indent=2), "utf8")
    lines = ["# UI 动态交付复核", "", "置信度仅针对节点特征。业务行为与运行效果需另行验证。"]
    for r in reports:
        lines.extend(["", "## " + r["file"], "", "工程参照 · " + (r["reference"] or "无唯一匹配，保留设计结构"),
                      "", "| 节点 | 特征 | 置信度 | 依据或检查项 |", "|---|---|---|---|"])
        for row in r["nodes"]:
            lines.append("| " + " | ".join(s.replace("|","／").replace("\n"," ") for s in row) + " |")
        lines.append("")
        lines.extend("- 已写入规格 · " + s for s in r["changes"])
        lines.extend("- 待复核 · " + s for s in r["review"])
    base.with_suffix(".dynamic.md").write_text("\n".join(lines) + "\n", "utf8")
    return reports


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, type=Path)
    ap.add_argument("--lh", nargs="+", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    units = [{"file": f.name, "tree": from_lh(json.loads(f.read_text("utf-8-sig")))} for f in args.lh]
    # Resolve only configured public prefab references, never modify source .lh.
    rules = (Path(__file__).resolve().parents[1] / "rules/prefab_rules.json").read_text("utf8")
    paths = {}
    for rel in set(re.findall(r'"prefab":\s*"([^"]+)"', rules)):
        meta = args.project / "assets" / (rel + ".meta")
        if meta.is_file():
            paths[json.loads(meta.read_text("utf-8-sig"))["uuid"]] = rel
    for unit in units:
        for _, node in walk(unit["tree"]):
            uid = node["props"].get("_$prefab")
            if uid in paths:
                node["prefab_path"] = paths[uid]
    write_report(args.project, units, args.out)
