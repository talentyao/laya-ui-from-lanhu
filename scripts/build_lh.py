# -*- coding: utf-8 -*-
"""specs.json -> 通过 LayaAir IDE MCP 把节点树落成 .lh 皮肤，并做落盘校正 + IDE 校验。

流程（每个画板/unit）:
  1) ExecutePluginScript: scene.createNode 建树 -> scene.createPrefab(rootId, outDir, fileName) 落盘 -> 删临时根
  2) fix: IDE 落盘时会把 Image 尺寸回退自然尺寸/useSourceSize 置 true、把 Box/List 宽高按场景重算、
          半像素取整、Root 改名 —— 这里按 spec 逐节点写回期望值（幂等）
  3) Laya_RefreshAssetDatabase + Laya_ValidateLayaAsset 校验

前提: LayaAir IDE 3.3+ 已打开目标项目并启用 AI/MCP 服务（127.0.0.1:18090）。

用法: python build_lh.py --specs <specs.json> --out-dir pages/activity/package/xxx [--only 1 2]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.stdout.reconfigure(encoding="utf-8")
from laya_mcp import LayaMcp, ping

import ts_config as C  # noqa: E402
from common import default_project as _default_project


DEFAULT_PROJECT = _default_project()
CH = "_$child"

EDITOR_CODE = r'''
export async function main(args) {
    const B = args;
    const scene = Editor.sceneManager.activeScene;
    const root = scene.rootNode2D;
    const sleep = (ms) => new Promise(r => setTimeout(r, ms));
    let owned, replacement;
    // In 3.3 the flattened hierarchy can retain rows after the scene is clean.
    // Repair only a stale projection of our own removed objects. Never edit scene data here.
    async function refreshOwnedRows() {
        const panel = Editor.panelManager?.getPanel?.("HierarchyPanel");
        const owns = row => row.node && (row.node === owned || row.node === replacement);
        if (!Array.isArray(panel?._listData1) || !panel._listData1.some(owns)) return;
        await sleep(100);
        const tree = panel._rootItem, rows = panel._listData1;
        if (!tree || !Array.isArray(rows) || !rows.some(owns) || panel._checkingChanges ||
            Editor.sceneManager.activeScene !== scene || tree.node !== scene.rootNode ||
            typeof panel.fillDescendants !== "function" || !Array.isArray(tree.children)) return;
        const visible = [];
        function collect(item) {
            for (const child of item.children) {
                visible.push(child);
                if (child.expanded) collect(child);
            }
        }
        collect(tree);
        if (visible.some(owns) || rows.some(row => owns(row) && row.node.parent)) return;
        const keep = rows.filter(row => !owns(row));
        if (keep.length !== visible.length || keep.some((row,i) => row !== visible[i])) return;
        tree.descendantCount = rows.length;
        panel.fillDescendants(tree);
    }
    async function make(spec, parent) {
        if (spec.prefab) {
            const p = spec.props || {};
            let n = await scene.instantiatePrefab(spec.prefab, {name: p.name || "Prefab"}, parent);
            if (!n) throw new Error("instantiatePrefab failed: " + (p.name || spec.prefab));
            if (spec === B.tree) owned = n;
            await scene.addNode(parent, n);
            if (p.x !== undefined) n.props.x = p.x;
            if (p.y !== undefined) n.props.y = p.y;
            if (p.width !== undefined) n.props.width = p.width;
            if (p.height !== undefined) n.props.height = p.height;
            for (const k of ["scaleX", "scaleY", "anchorX", "anchorY", "centerX", "centerY"]) {
                if (p[k] !== undefined) n.props[k] = p[k];
            }
            if (p.visible !== undefined) n.props.visible = p.visible;
            await scene.syncNode(n);
            return n;
        }
        let n = await scene.createNode(spec.type, spec.props, parent);
        if (!n) throw new Error("createNode failed: " + JSON.stringify(spec.props && spec.props.name));
        if (spec === B.tree) owned = n;
        await scene.addNode(parent, n);
        await scene.syncNode(n);
        if (spec.children) {
            for (const c of spec.children) await make(c, n);
        }
        return n;
    }
    try {
        const top = await make(B.tree, root);
        const saved = await scene.createPrefab(top.id, B.savePath, B.saveName);
        // LayaAir 3.3 detaches top, then inserts a new prefab instance in its place.
        replacement = saved && saved.newNode;
        if (!saved || !saved.asset) return {error: "createPrefab returned no asset"};
        return { ok: true, file: saved.asset.file };
    } catch (e) {
        return {error: String(e && e.stack || e)};
    } finally {
        // Use object identity, never a name, selection or scene-wide sweep.
        if (replacement && replacement !== owned && replacement.parent === root)
            await scene.deleteNode(replacement);
        if (owned && owned.parent === root) await scene.deleteNode(owned);
        try { await refreshOwnedRows(); }
        catch (e) { console.warn("Hierarchy refresh skipped", String(e)); }
    }
}
'''

SCENE_GUARD_CODE = r'''
export async function main(args) {
    const sm = Editor.sceneManager;
    const a = sm.activeScene;
    const asset = a && a._sceneAsset;
    const file = (asset && asset.file) || "";
    const prefabMode = !!(a && a._prefabRootNode);
    if (!prefabMode && !/\.lh$/i.test(file)) return { switched: false };
    if (prefabMode && a && a.sceneId) { try { await sm.closeScene(a.sceneId); } catch (e) {} }
    const ids = Object.keys(sm._scenes || {}).filter(k => k !== (a && a.sceneId));
    const blank = ids.find(k => !(sm._scenes[k]._sceneAsset && sm._scenes[k]._sceneAsset.file));
    if (blank) await sm.setActiveScene(blank);
    else await sm.createScene();
    return { switched: true, from: file, prefabMode };
}
'''


# ------------------------------------------------------------------ fix（按 spec 写回落盘偏差）
class Fixer:
    def __init__(self, assets):
        self.assets = assets
        self.n = 0

    def setk(self, d, k, v):
        if k not in d or d[k] != v:
            d[k] = v
            self.n += 1

    def fix(self, actual, spec, path=""):
        if spec.get("_export") is True:
            self.setk(actual, "_$var", True)
        if spec.get("prefab"):
            # prefab 实例节点：落盘只有 _$prefab + name/active/x/y/visible（+ 可选的宽高覆盖），子节点不在本文件里
            props = spec["props"]
            want = props.get("name")
            if want and actual.get("name") != want:
                self.setk(actual, "name", want)
            if path != "":
                self.setk(actual, "x", _num(props.get("x", 0)))
                self.setk(actual, "y", _num(props.get("y", 0)))
            for k in ("width", "height"):
                if k in props:
                    self.setk(actual, k, _num(props[k]))
            for k in ("scaleX", "scaleY", "anchorX", "anchorY", "centerX", "centerY"):
                if k in props:
                    self.setk(actual, k, _num(props[k]))
            # 隐藏态变体（v1.6.23：item 模板里并入的另一种状态控件，如「前往」按钮默认 visible:false）
            if props.get("visible") is not None:
                if bool(props["visible"]):
                    if actual.get("visible") is False:
                        actual.pop("visible", None)
                        self.n += 1
                else:
                    self.setk(actual, "visible", False)
            # prefab 实例的设计值覆盖（进度条 skin/宽度、占位文本、头像贴图…）：.lh 里是 _$child: [{"_$override": <子节点id>, ...}]
            ovs = spec.get("overrides")
            if ovs:
                self.setk(actual, "_$child", ovs)
            # prefab 实例也可挂脚本（人类写法：Button1 实例 btnAct/btnSummon 挂 Reddot.ts）
            if props.get("_comp") is not None:
                self.setk(actual, "_$comp", props.get("_comp"))
            return
        typ = spec["type"]
        props = spec["props"]
        want = props.get("name")
        if want and actual.get("name") != want:
            self.setk(actual, "name", want)
        if path != "":
            self.setk(actual, "x", _num(props.get("x", 0)))
            self.setk(actual, "y", _num(props.get("y", 0)))
        # 脚本组件（Button.ts / Reddot.ts / ItemListRenderHandler.ts …）
        if props.get("_comp") is not None:
            self.setk(actual, "_$comp", props.get("_comp"))
        # 隐藏态（v1.6.28：props.visible 对任意节点类型生效，此前只有 prefab 实例会写 visible；
        # 模板里并入的「另一种状态/可选角标」默认 visible:false，渲染与 IDE 都不显示，运行时按数据切换）
        if props.get("visible") is not None:
            if bool(props["visible"]):
                if actual.get("visible") is False:
                    actual.pop("visible", None)
                    self.n += 1
            else:
                self.setk(actual, "visible", False)
        if typ == "Image":
            self.setk(actual, "width", _num(props["width"]))
            self.setk(actual, "height", _num(props["height"]))
            self.setk(actual, "useSourceSize", bool(props.get("useSourceSize")))
            self.setk(actual, "skin", props["skin"])
            if props.get("sizeGrid"):
                self.setk(actual, "sizeGrid", props["sizeGrid"])
        elif typ == "Button":
            self.setk(actual, "width", _num(props["width"]))
            self.setk(actual, "height", _num(props["height"]))
            self.setk(actual, "skin", props["skin"])
            self.setk(actual, "stateNum", props["stateNum"])
            for k in ("labelColors", "labelSize", "label", "labelAlign", "labelVAlign"):
                if k in props:
                    self.setk(actual, k, props[k])
            if props.get("selected"):
                self.setk(actual, "selected", True)
            # Button 的普通子节点（子 Label）走通用 children 校验（见方法末尾）；_$child 里只有它们
        elif typ == "List":
            for k in ("width", "height", "repeatX", "repeatY", "spaceX", "spaceY", "scrollType"):
                if k in props:
                    self.setk(actual, k, _num(props[k]))
            ach = actual.get(CH) or []
            assert len(ach) == 1, ("List expects one itemRender child", path, len(ach))
            self.setk(actual, "itemTemplate", {"_$ref": ach[0]["_$id"], "_$tmpl": "itemRender"})
            if props.get("_comp") is not None:
                self.setk(actual, "_$comp", props["_comp"])
            self.fix(ach[0], spec["children"][0], path + "/" + props["name"] + "/itemRender")
            return
        elif typ == "Box":
            self.setk(actual, "width", _num(props["width"]))
            self.setk(actual, "height", _num(props["height"]))
        elif typ == "Label":
            self.setk(actual, "text", props.get("text", ""))
            tn = C.NAMING["text_node"]
            self.setk(actual, "fontSize", props.get("fontSize", tn["default_size"]))
            self.setk(actual, "color", props.get("color", tn["default_color"]))
            self.setk(actual, "fitContent", props.get("fitContent", "yes"))
            for k in ("bold", "stroke", "strokeColor", "leading", "wordWrap", "align", "valign"):
                if k in props:
                    self.setk(actual, k, props[k])
            if props.get("wordWrap"):
                self.setk(actual, "width", _num(props["width"]))
                self.setk(actual, "height", _num(props["height"]))
        # 根节点对齐属性（spec 里可选）
        if path == "":
            for k in ("bgColor", "mouseThrough", "left", "right", "top", "bottom"):
                if k in props:
                    self.setk(actual, k, props[k])
        ach = actual.get(CH) or []
        sch = spec.get("children") or []
        assert len(ach) == len(sch), ("child count mismatch", path, len(ach), len(sch))
        pending = []
        for a, s in zip(ach, sch):
            w = s.get("props", {}).get("name")
            if w and a.get("name") != w:
                pending.append((a, w))
        if pending:
            for i, (a, _) in enumerate(pending):
                a["name"] = "__rn%03d" % i
            for a, w in pending:
                a["name"] = w
            self.n += len(pending)
        for a, s in zip(ach, sch):
            self.fix(a, s, path + "/" + s["props"]["name"])


def _num(v):
    v = float(v)
    return int(v) if v.is_integer() else v


def _extract_item_units(specs, out_dir):
    """List 的内联 itemRender(Box) → 独立 item unit：<View 基名>Item.lh（同 view 多个 List 再编号 Item2/Item3…）。
    返回 (item units, links)：
      · 模板 Box 带 `_itemName`（v1.6.21 plan_item_reuse 起的名字，可跨屏唯一）→ 用该名落盘；否则按老规则自动命名；
      · 模板 Box 带 `_alias`（与先登记的同/跨屏模板结构一致）→ 不建新 .lh，记进 links，建完 item 后把该 List 的
        itemTemplate 直接指向被共用的那份 item 预制体。
    每个 item unit 带 parent unit / list node 引用，list.children[0] 待建后替换为 prefab 实例。"""
    units = []
    links = []
    used_names = set()
    for u in specs:
        ir = C.NAMING["item_reuse"]
        vsuf = ir["view_suffix"]
        stem = u["file"][:-3] if u["file"].endswith(".lh") else u["file"]
        if stem.endswith(vsuf):
            stem = stem[:-len(vsuf)]
        n_item = 0
        def walk(n):
            nonlocal n_item
            if not isinstance(n, dict):
                return
            if n.get("type") == "List":
                ch = n.get("children") or []
                it = ch[0] if len(ch) == 1 else None
                if it and it.get("type") == "Box" and it.get("props", {}).get("name") == C.NAMING["template_name"] and not it.get("prefab"):
                    iw = it["props"].get("width", 0)
                    ih = it["props"].get("height", 0)
                    al = it.get("_alias")
                    if al:
                        links.append({"parent": u, "list": n, "alias": al, "_iw": iw, "_ih": ih})
                        for c in n.get("children") or []:
                            walk(c)
                        return
                    n_item += 1
                    nm = it.get("_itemName") or (stem + (ir["item_suffix"] if n_item == 1 else ir["item_nth_fmt"] % n_item))
                    while nm in used_names:
                        nm += "_"
                    used_names.add(nm)
                    itree = {"type": "Box", "props": {"name": "Root", "x": 0, "y": 0, "width": iw, "height": ih},
                             "children": it.get("children") or []}
                    units.append({"file": nm + ".lh", "index": -1, "tree": itree, "_parent": u, "_list": n,
                                  "_item": it, "_iw": iw, "_ih": ih, "_ord": n_item - 1, "_nm": nm})
            for c in n.get("children") or []:
                walk(c)
        walk(u.get("tree"))
    return units, links


def _build_order(units):
    """Postorder for nested templates; preserve order for independent lists."""
    owners = {id(u["_list"]): u for u in units}
    ordered = []
    def visit(node):
        for child in node.get("children", []):
            visit(child)
        unit = owners.pop(id(node), None)
        if unit:
            ordered.append(unit)
    for unit in units:
        if id(unit["_list"]) in owners:
            visit(unit["_list"])
    return ordered


def _build_one(mcp, tree, out_dir, file, abs_dir):
    """建一个 .lh 并返回 (ok, node_count, msg)。"""
    r = mcp.tool("ExecutePluginScript", {"editorCode": EDITOR_CODE, "timeoutMs": 120000,
                                         "args": {"tree": tree, "savePath": out_dir, "saveName": file}})
    val = r.get("data", r).get("value", r) if isinstance(r, dict) else r
    if isinstance(val, dict) and val.get("error"):
        return False, 0, val["error"][:300]
    lh = os.path.join(abs_dir, file)
    if not os.path.exists(lh):
        return False, 0, "未找到落盘文件 %s" % lh
    return True, 0, ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--specs", required=True)
    ap.add_argument("--out-dir", required=True, help="相对 assets 的输出目录，如 pages/<模块>/<目录>/xxx")
    ap.add_argument("--project", default=DEFAULT_PROJECT)
    ap.add_argument("--only", nargs="*", type=int, default=None, help="只构建指定 unit index")
    ap.add_argument("--no-fix", action="store_true")
    ap.add_argument("--allow-placeholder", action="store_true",
                    help="允许 .lh 引用 --cover-missing 的 preview 裁切占位图（assets/**/_pv/）：只用于对照预览，不是交付版本")
    args = ap.parse_args()

    ph = _pv_refs(json.load(open(args.specs, encoding="utf-8")))
    if ph and not args.allow_placeholder:
        print("!! specs 里引用了 %d 处 preview 裁切占位图（--cover-missing 的视觉占位，不是切图，不能交付）：" % len(ph))
        for fn, nm, sk in ph[:8]:
            print("     %s  %s -> %s" % (fn, nm, sk))
        print("   只做对照预览：加 --allow-placeholder 重跑；交付版本：不带 --cover-missing 重跑 to_specs（会自动清掉 _pv/）再重建")
        sys.exit(4)

    ok, msg = ping()
    if not ok:
        print("!! LayaAir IDE MCP 不可用（%s）。请打开 LayaAir IDE 3.3+、打开项目 %s，并在 IDE 设置里启用 AI/MCP 服务（端口 18090）" % (msg, args.project))
        sys.exit(3)

    assets = os.path.join(args.project, "assets")
    out_dir = args.out_dir.strip("/").replace("\\", "/")
    abs_dir = os.path.join(assets, out_dir.replace("/", os.sep))
    os.makedirs(abs_dir, exist_ok=True)
    specs = json.load(open(args.specs, encoding="utf-8"))
    mcp = LayaMcp()
    fixer = Fixer(assets)

    # IDE 若停在某个 prefab 的编辑场景（如 Button1.lh），实例化同一 prefab 会报「不能将预制体加入自身」→ 先切回普通场景
    try:
        gr = mcp.tool("ExecutePluginScript", {"editorCode": SCENE_GUARD_CODE, "args": {}, "timeoutMs": 60000})
        gv = gr.get("data", gr).get("value", gr) if isinstance(gr, dict) else gr
        if isinstance(gv, dict) and gv.get("switched"):
            print("IDE 场景守卫：已从%s切回普通场景（%s）" % ("预制体编辑" if gv.get("prefabMode") else "皮肤场景", gv.get("from")))
    except Exception as e:
        print("scene guard warn:", str(e)[:120])
    # v1.6.7：itemRender 抽独立 .lh（工程惯例：List.itemTemplate 指向独立 <Xxx>Item.lh，不把 item 内联在 View 里）
    item_units, item_links = _extract_item_units(specs, out_dir)
    built_items = []
    # Inner templates must exist before saving the enclosing item.
    for iu in _build_order(item_units):
        t0 = time.time()
        ok, _nc, emsg = _build_one(mcp, iu["tree"], out_dir, iu["file"], abs_dir)
        if not ok:
            print("[item] %-24s BUILD FAIL %.1fs %s" % (iu["file"], time.time() - t0, emsg))
            continue
        lh = os.path.join(abs_dir, iu["file"])
        d = json.load(open(lh, encoding="utf-8"))
        nfix = 0
        if not args.no_fix:
            before = fixer.n
            fixer.fix(d, iu["tree"])
            nfix = fixer.n - before
            with open(lh, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(d, ensure_ascii=False, indent=2))
        mcp.tool("Laya_RefreshAssetDatabase", {})
        mpath = lh + ".meta"
        if not os.path.exists(mpath):
            mpath = os.path.splitext(lh)[0] + ".meta"
        uuid = ""
        try:
            uuid = (json.load(open(mpath, encoding="utf-8")) or {}).get("uuid", "")
        except Exception as e:
            print("  item meta read warn:", str(e)[:120])
        if not uuid:
            print("[item] %-24s BUILD FAIL: 未取到 uuid (%s)" % (iu["file"], mpath))
            continue
        rel = "assets/" + out_dir + "/" + iu["file"]
        nm = os.path.splitext(iu["file"])[0]
        iu["_info"] = (uuid, out_dir + "/" + iu["file"], nm)
        # 主树里该 List 的唯一孩子 → prefab 实例（itemTemplate 指向它）
        iu["_list"]["children"] = [{"prefab": uuid, "prefab_path": rel,
                                    "props": {"name": nm, "x": 0, "y": 0, "width": iu["_iw"], "height": iu["_ih"]}}]
        node_count = _count_lh(d)
        print("  [item] %-22s OK  nodes=%d fixed=%d uuid=%s  %.1fs  ← %s/%s" % (
            iu["file"], node_count, nfix, uuid[:8], time.time() - t0, iu["_parent"]["file"], iu["_list"]["props"].get("name")))
        built_items.append(iu)

    # v1.6.20/1.6.21：item 预制体建完 → 统一解析引用，同一份 <View>Item.lh 多处共用（同屏或跨屏）
    #  · List 模板带 `_alias`：本屏不重复建 item，List.itemTemplate 直接指向别处已建好的那份
    #  · 节点带 `itemRef`（v1.6.20 旧标记，同屏第几个模板）或 `_itemAlias`（v1.6.21，item 名）→ prefab 实例
    item_refs = {(id(iu["_parent"]), iu.get("_ord", 0)): iu.get("_info") for iu in built_items if iu.get("_info")}
    item_by_name = {iu["_nm"]: iu["_info"] for iu in built_items if iu.get("_info")}

    for lk in item_links:
        info = item_by_name.get(lk["alias"])
        if not info:
            print("!! item 模板别名找不到已构建的 item: %s / %s -> %s" % (
                lk["parent"]["file"], (lk["list"].get("props") or {}).get("name"), lk["alias"]))
            sys.exit(3)
        uuid, rel, nm = info
        lk["list"]["children"] = [{"prefab": uuid, "prefab_path": rel,
                                   "props": {"name": nm, "x": 0, "y": 0, "width": lk["_iw"], "height": lk["_ih"]}}]
        print("  [reuse] %s  %s -> %s（itemRender 结构一致，共用模板）" % (
            lk["parent"]["file"], (lk["list"].get("props") or {}).get("name"), nm))

    def _resolve_item_refs(n, parent_unit):
        if not isinstance(n, dict):
            return
        if "itemRef" in n or "_itemAlias" in n:
            p = n.get("props") or {}
            if "itemRef" in n:
                info = item_refs.get((id(parent_unit), int(n.get("itemRef") or 0)))
                how = "同屏 item 模板共用"
            else:
                info = item_by_name.get(n.get("_itemAlias"))
                how = "itemRender 结构一致，共用模板"
            if not info:
                print("!! item 引用找不到已构建的模板: %s / %s (%s)" % (
                    parent_unit["file"], p.get("name"), n.get("_itemAlias") or n.get("itemRef")))
                sys.exit(3)
            uuid, rel, nm = info
            n.clear()
            n.update({"type": "Prefab", "prefab": uuid, "prefab_path": rel,
                      "props": {"name": p.get("name") or nm, "x": p.get("x"), "y": p.get("y"),
                                "width": p.get("width"), "height": p.get("height")}})
            print("  [reuse] %s  %s -> %s（%s）" % (parent_unit["file"], p.get("name") or nm, nm, how))
        for c in n.get("children") or []:
            _resolve_item_refs(c, parent_unit)

    for u in specs:
        _resolve_item_refs(u["tree"], u)

    built = []
    for u in specs:
        if args.only and u["index"] not in args.only:
            continue
        t0 = time.time()
        def _try_build():
            rr = mcp.tool("ExecutePluginScript", {"editorCode": EDITOR_CODE, "timeoutMs": 120000,
                                                  "args": {"tree": u["tree"], "savePath": out_dir, "saveName": u["file"]}})
            vv = rr.get("data", rr).get("value", rr) if isinstance(rr, dict) else rr
            return vv
        val = _try_build()
        if isinstance(val, dict) and val.get("error"):
            # IDE 偶发把临时根挂到 3D 场景（不能插入2D节点到3D节点下）：清临时根后重试一次
            time.sleep(0.3)
            val = _try_build()
        if isinstance(val, dict) and val.get("error"):
            print("[%d] %-24s BUILD FAIL %.1fs %s" % (u["index"], u["file"], time.time() - t0, val["error"][:300]))
            continue
        lh = os.path.join(abs_dir, u["file"])
        if not os.path.exists(lh):
            print("[%d] %-24s BUILD FAIL: 未找到落盘文件 %s" % (u["index"], u["file"], lh))
            continue
        nfix = 0
        if not args.no_fix:
            d = json.load(open(lh, encoding="utf-8"))
            before = fixer.n
            fixer.fix(d, u["tree"])
            nfix = fixer.n - before
            with open(lh, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(d, ensure_ascii=False, indent=2))
        node_count = _count_lh(d if not args.no_fix else json.load(open(lh, encoding="utf-8")))
        print("[%d] %-24s OK  nodes=%d fixed=%d  %.1fs" % (u["index"], u["file"], node_count, nfix, time.time() - t0))
        built.append(u)


    # 校验
    mcp.tool("Laya_RefreshAssetDatabase", {})
    expected = sum(not args.only or u["index"] in args.only for u in specs)
    bad = len(item_units) - len(built_items) + expected - len(built)
    for u in built_items + built:
        rel = "assets/" + out_dir + "/" + u["file"]
        vr = mcp.tool("Laya_ValidateLayaAsset", {"file_path": rel})
        valid = bool(vr.get("success")) and bool((vr.get("data") or {}).get("valid", True))
        if not valid:
            bad += 1
        print("  validate %-24s %s %s" % (u["file"], "VALID" if valid else "INVALID", "" if valid else json.dumps(vr, ensure_ascii=False)[:220]))
    print("built=%d invalid=%d -> %s" % (len(built), bad, abs_dir))
    if ph:
        print("!! 注意：本次落盘的 .lh 引用了 %d 处 preview 占位图（_pv/），仅作对照预览，交付前必须不带 --cover-missing 重跑 to_specs 并重建" % len(ph))
    if bad:
        sys.exit(1)


def _pv_refs(specs):
    """specs 里引用了多少处 --cover-missing 的 preview 裁切占位图（skin 含 /_pv/）。返回 [(file, name, skin)]。"""
    hits = []

    def walk(n, fn):
        if isinstance(n, dict):
            p = n.get("props") or {}
            sk = p.get("skin") or ""
            if "/_pv/" in sk:
                hits.append((fn, p.get("name"), sk))
            for c in n.get("children") or []:
                walk(c, fn)

    for u in specs:
        for k in u.get("tree", {}).get("children") or []:
            walk(k, u.get("file"))
    return hits


def _count_lh(d):
    def c(ch):
        n = 0
        for x in ch or []:
            n += 1
            n += c(x.get("_$child"))
        return n
    return c(d.get("_$child"))


if __name__ == "__main__":
    main()
