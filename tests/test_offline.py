# -*- coding: utf-8 -*-
"""离线自测（不访问蓝湖、不需要 LayaAir IDE），CI 里跑这个。

覆盖：
  * 蓝湖链接参数解析（web 链接 / detailDetach 的 child 优先）
  * Sketch JSON -> raw-tree：三种坐标方言优先级、多画板、散件平铺画板识别
  * 切图名模糊归一化候选（不误配不同款式）
  * to_specs.py 端到端：假工程 assets/atlas + 合成 raw-tree -> specs.json（Image/Label/List/九宫格/缺失清单）
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
sys.path.insert(0, SCRIPTS)

import lanhu_api as LA  # noqa: E402
import to_specs  # noqa: E402
import user_config as UC  # noqa: E402


def _text(name, x, y, w, h, txt, size=24, color=None):
    layer = {"type": "textLayer", "name": name, "left": x, "top": y, "width": w, "height": h,
             "textInfo": {"text": txt, "size": size}}
    if color:
        layer["textInfo"]["color"] = color
    return layer


def _img(name, x, y, w, h):
    return {"type": "layer", "name": name, "left": x, "top": y, "width": w, "height": h}


def _index(node):
    """递归按 name 建索引（自动分组会给节点套 Box，节点不一定在顶层）。"""
    out = {}
    def walk(n):
        nm = (n.get("props") or {}).get("name")
        if nm and nm not in out:
            out[nm] = n
        for c in n.get("children") or []:
            walk(c)
    walk(node)
    return out


def _artboard(name, left, top, layers, w=720, h=1280):
    return {"type": "layerSection", "name": name, "bounds": {"left": left, "top": top, "right": left + w, "bottom": top + h},
            "layers": layers}


def _rnode(layer):
    """把合成 Sketch 图层转成 raw-tree 节点（to_specs 的输入格式）。"""
    if layer["type"] == "textLayer":
        ti = layer["textInfo"]
        ts = {"text": ti["text"], "size": ti.get("size")}
        c = ti.get("color")
        if c:
            ts["color"] = "#%02X%02X%02X" % (c["r"], c["g"], c["b"])
        return {"name": layer["name"], "type": "text", "x": layer["left"], "y": layer["top"],
                "width": layer["width"], "height": layer["height"], "visible": True, "textStyle": ts}
    return {"name": layer["name"], "type": "unknown", "x": layer["left"], "y": layer["top"],
            "width": layer["width"], "height": layer["height"], "visible": True}


class TestUrl(unittest.TestCase):
    def test_stage_url(self):
        p = LA.parse_lanhu_url("https://lanhuapp.com/web/#/item/project/stage?pid=P1&tid=T1&image_id=I1")
        self.assertEqual((p["project_id"], p["team_id"], p["image_id"], p["child_id"]), ("P1", "T1", "I1", None))
        self.assertEqual(LA.pick_image_id(p), ("I1", "url"))

    def test_detail_detach_child_first(self):
        p = LA.parse_lanhu_url("https://lanhuapp.com/web/#/item/project/detailDetach?pid=P1&tid=T1&image_id=PARENT&child=CHILD")
        self.assertEqual(LA.pick_image_id(p), ("CHILD", "child"))
        self.assertEqual(LA.pick_image_id(p, "EXPLICIT"), ("EXPLICIT", "explicit"))

    def test_docid_alias(self):
        p = LA.parse_lanhu_url("https://lanhuapp.com/web/#/item/project/stage?pid=P1&tid=T1&docId=D9")
        self.assertEqual(p["image_id"], "D9")

    def test_missing_pid(self):
        with self.assertRaises(LA.LanhuError):
            LA.parse_lanhu_url("https://lanhuapp.com/web/#/item/project/stage?tid=T1")


class TestRaw(unittest.TestCase):
    def test_bounds_priority_over_orgbounds(self):
        # 带 _orgBounds 的蒙版层：flat(left/top/w/h) 才是归一化坐标，绝不能被 _orgBounds 覆盖
        layer = {"left": 10, "top": 20, "width": 30, "height": 40,
                 "_orgBounds": {"left": 999, "top": 999, "right": 1999, "bottom": 1999}}
        b = LA.layer_box(layer)
        self.assertEqual((b["left"], b["top"], b["width"], b["height"]), (10, 20, 30, 40))

    def test_top_level_overlay_attributed_to_nearest_board(self):
        # 设计稿常把弹窗/按钮直接挂 board 顶层：要按位置归属到最近画板，并保持 z 序（列表靠前 = 更上层）
        a1 = _artboard("屏A", 0, 0, [_img("img_a_bg", 0, 0, 720, 1280)])
        a2 = _artboard("屏B", 720, 0, [_img("img_b_bg", 0, 0, 720, 1280)])
        overlay = _img("img_popup", 750, 300, 300, 200)           # 落在屏B范围内
        far = _img("img_far", 5000, 5000, 10, 10)                 # 离所有屏都远，丢弃
        raw = LA.to_raw_design({"board": {"name": "d", "width": 1440, "height": 1280,
                                          "visible": [overlay, a1, a2, far]}})
        names_b = [n["name"] for n in raw["nodes"]["屏B"]]
        self.assertEqual(names_b, ["img_popup", "img_b_bg"])      # overlay 在组之前 -> 排在 children 前面（更上层）
        self.assertEqual([n["name"] for n in raw["nodes"]["屏A"]], ["img_a_bg"])

    def test_nested_foreign_screen_group_dropped(self):
        # Sketch 跨屏残留：屏B 组里嵌了一份主界面 组7 的整组副本（bbox 与顶层 组7 相同、宽 2921>720）→ 从屏B 剔除；
        # 顶层 组7（2921x1607 被撑大但把已有屏整个包住）仍按自己的 left/top 建一屏
        g7_kids = [_img("img_k%d" % i, 10 * i, 0, 50, 50) for i in range(4)]
        g7 = _artboard("组 7", 0, 0, g7_kids, w=2921, h=1607)
        b2 = _artboard("屏B", 763, 0, [_img("img_b_bg", 763, 0, 720, 1280), {"type": "layerSection", "name": "组 7",
                                                                            "bounds": g7["bounds"], "layers": g7_kids}])
        b3 = _artboard("屏C", 1532, 0, [_img("img_c_bg", 1532, 0, 720, 1280)])
        raw = LA.to_raw_design({"board": {"name": "d", "width": 3020, "height": 2604, "visible": [g7, b2, b3]}})
        self.assertEqual([n["name"] for n in raw["nodes"]["屏B"]], ["img_b_bg"])
        self.assertIn("组 7", raw["nodes"])
        self.assertEqual(len(raw["nodes"]["组 7"]), 4)

    def test_negative_artboard_origin_clamped(self):
        # v1.6.25：「秘境排行」画板组 left=-12、宽 732（overshoot 整板左侧 12px）。整板预览/游戏屏幕都从 0 起：
        # 子节点坐标 = 整板绝对坐标（不再整体 +12），origin 记 0；越过左边界的负坐标保留（由屏幕裁掉）。
        a = _artboard("秘境排行", -12, 0, [_img("bg_x", 0, 0, 720, 1280), _img("img_a", 17, 588, 100, 100)], w=732)
        b = _artboard("特惠礼包", 760, 0, [_img("bg_y", 760, 0, 720, 1280)])
        raw = LA.to_raw_design({"board": {"name": "d", "width": 1480, "height": 1280, "visible": [a, b]}})
        m = {x["name"]: x for x in raw["artboards"]}
        self.assertEqual((m["秘境排行"]["left"], m["秘境排行"]["top"]), (0, 0))
        kids = {k["name"]: k for k in raw["nodes"]["秘境排行"]}
        self.assertEqual((kids["bg_x"]["x"], kids["bg_x"]["y"]), (0, 0))
        self.assertEqual(kids["img_a"]["x"], 17)
        # 正常画板（正坐标）照旧相对自身左上角
        self.assertEqual(raw["artboards"][1]["left"], 760)
        self.assertEqual(raw["nodes"]["特惠礼包"][0]["x"], 0)

    def test_wide_artboard_canonical_size(self):
        # 被溢出元素撑到 803 宽的画板组仍是一屏，建屏时规范到 720 宽
        a = _artboard("组 255", 736, 0, [_img("img_a", 0, 0, 100, 100)], w=803)
        b = _artboard("组 259", 0, 0, [_img("img_b", 0, 0, 100, 100)])
        raw = LA.to_raw_design({"board": {"name": "d", "width": 1539, "height": 1280, "visible": [a, b]}})
        m = {x["name"]: x for x in raw["artboards"]}
        self.assertEqual((m["组 255"]["width"], m["组 255"]["height"]), (720, 1280))
        self.assertEqual(m["组 255"]["left"], 736)

    def test_loose_full_screen_layer_is_extra_screen(self):
        # 多屏排版里某屏没有画板组而是散件（靠整屏位图定界）：要补成一屏，且位图标记 pixel
        a = _artboard("屏A", 0, 0, [_img("img_a", 0, 0, 100, 100)])
        b = _artboard("屏B", 720, 0, [_img("img_b", 0, 0, 100, 100)])
        loose = {"type": "layer", "name": "img_bj_ptm", "left": 2200, "top": 0, "width": 720, "height": 1280, "pixels": True}
        sub = _img("img_row", 40, 500, 500, 40)
        sub["left"], sub["top"] = 2240, 500
        raw = LA.to_raw_design({"board": {"name": "d", "width": 2920, "height": 1280, "visible": [a, b, loose, sub]}})
        self.assertEqual(len(raw["artboards"]), 3)
        extra = [x for x in raw["artboards"] if x["name"].startswith("散件屏")][0]
        self.assertEqual((extra["left"], extra["width"]), (2200, 720))
        kids = raw["nodes"][extra["name"]]
        self.assertEqual([k["name"] for k in kids], ["img_bj_ptm", "img_row"])
        self.assertTrue(kids[0].get("pixel"))

    def test_multi_artboard(self):
        a1 = _artboard("画板A", 0, 0, [_text("标题", 100, 100, 200, 30, "开始游戏", 28, {"r": 255, "g": 255, "b": 255})])
        a2 = _artboard("画板B", 720, 0, [_img("img_a", 10, 10, 100, 50)])
        bg = {"type": "backgroundLayer", "name": "背景", "left": 0, "top": 0, "width": 1440, "height": 1280}
        raw = LA.to_raw_design({"board": {"name": "demo", "width": 1440, "height": 1280, "visible": [a1, a2, bg]}})
        self.assertEqual([a["name"] for a in raw["artboards"]], ["画板A", "画板B"])
        node = raw["nodes"]["画板A"][0]
        self.assertEqual((node["type"], node["x"], node["y"]), ("text", 100, 100))
        self.assertEqual(node["textStyle"]["text"], "开始游戏")
        self.assertEqual(node["textStyle"]["size"], 28)
        self.assertEqual(node["textStyle"]["color"], "#FFFFFF")
        self.assertEqual(raw["nodes"]["画板B"][0]["name"], "img_a")

    def test_same_name_artboard_suffix(self):
        a1 = _artboard("组 1", 0, 0, [_img("x", 0, 0, 10, 10)])
        a2 = _artboard("组 1", 720, 0, [_img("y", 0, 0, 10, 10)])
        raw = LA.to_raw_design({"board": {"name": "d", "visible": [a1, a2]}})
        self.assertEqual([a["name"] for a in raw["artboards"]], ["组 1", "组 1#2"])

    def test_flat_board(self):
        # 散件平铺稿：图层直接挂 board.visible，另夹一个 720x1275 的页签栏组
        vis = [{"type": "layerSection", "name": "组 1", "bounds": {"left": 0, "top": 5, "right": 720, "bottom": 1280},
                "layers": [_img("btn_tab", 0, 1200, 100, 50)]}]
        vis += [_img("img_bg_part", i * 10, i * 10, 50, 50) for i in range(6)]
        vis += [_text("t%d" % i, i * 5, 0, 80, 20, "字%d" % i) for i in range(6)]
        vis += [{"type": "backgroundLayer", "name": "背景", "left": 0, "top": 0, "width": 720, "height": 1280}]
        raw = LA.to_raw_design({"board": {"name": "签到福利01", "width": 720, "height": 1280, "visible": vis}})
        self.assertEqual(len(raw["artboards"]), 1)
        a = raw["artboards"][0]
        self.assertEqual((a["name"], a["left"], a["top"], a["width"], a["height"]), ("签到福利01", 0, 0, 720, 1280))
        self.assertGreaterEqual(LA.count_nodes(raw["nodes"]["签到福利01"]), 13)

    def test_multi_artboard_with_few_stray_layers_stays_multi(self):
        # 画板组之外只有少量共享浮层（竞技场1 那种 7 层）：不能误判成平铺
        vis = [_artboard("屏%d" % i, i * 720, 0, [_img("img_%d" % i, 0, 0, 100, 100)]) for i in range(4)]
        vis += [_img("img_top", 0, 0, 720, 60), _text("次数", 0, 10, 80, 20, "次数:3/10")]
        raw = LA.to_raw_design({"board": {"name": "d", "visible": vis}})
        self.assertEqual(len(raw["artboards"]), 4)


class TestFuzzy(unittest.TestCase):
    def test_candidates(self):
        c = to_specs.Atlas.fuzzy_candidates
        self.assertIn("img_mp_huang", c("img_mp_huang1"))
        self.assertIn("img_mp_lan", c("img_mp_lan缩放80"))
        self.assertIn("img_com_djmb", c("img_com_djmb_透明度到80%"))
        self.assertIn("btn_zjm_zc", c("btn_zjm_zc选中"))
        # 全角/半角括号里的缩放描述（Photoshop/蓝湖常见）
        self.assertIn("btn_com_huangs", c("btn_com_huangs（缩放90）"))
        self.assertIn("btn_com_huangs", c("btn_com_huangs(缩放90%)"))
        self.assertIn("img_zjm_gzjj", c("img_zjm_gzjj（透明度到80%）"))
        self.assertIn("img_zjm_gzjj", c("img_zjm_gzjj（选中）"))
        # 不同款式（dz1 vs dz4）不能互为候选
        self.assertNotIn("img_llbk_dz4", c("img_llbk_dz1"))

    def test_clean_name_brackets(self):
        self.assertEqual(to_specs.clean_name("btn_com_huangs（缩放90）"), "btn_com_huangs")
        self.assertEqual(to_specs.clean_name("img_x 拷贝 2（缩放90%）"), "img_x")

    def test_classify_missing(self):
        cm = to_specs.classify_missing
        self.assertEqual(cm({"name": "图层_80", "w": 720, "h": 1280, "type": "unknown", "pixel": True}), "整屏拼合位图")
        self.assertEqual(cm({"name": "bg_com_mb", "w": 720, "h": 1280, "type": "unknown", "pixel": True}), "缺素材/位图")  # 带 bg_ 前缀不降级
        self.assertEqual(cm({"name": "未标题-2", "w": 496, "h": 428, "type": "unknown"}), "拼合截图位图")
        self.assertEqual(cm({"name": "组_29", "w": 102, "h": 103, "type": "unknown", "pixel": True}), "预制体占位")
        self.assertEqual(cm({"name": "全服奖励", "w": 100, "h": 107, "type": "unknown"}), "缺素材/位图")
        self.assertEqual(cm({"name": "img_not_exist", "w": 50, "h": 50, "type": "unknown"}), "疑似漏切图")
        self.assertEqual(cm({"name": "img_jbxt__xbt3", "w": 586, "h": 39, "type": "shape"}), "疑似漏切图")
        self.assertEqual(cm({"name": "椭圆", "w": 78, "h": 78, "type": "shape"}), "动态/非规范")
        self.assertEqual(cm({"name": "i340051", "w": 72, "h": 78, "type": "unknown"}), "动态/预制体")
        self.assertEqual(cm({"name": "head_i1000_1", "w": 92, "h": 92, "type": "unknown"}), "动态/预制体")
        self.assertEqual(cm({"name": "顶部", "w": 693, "h": 124, "type": "unknown", "pixel": True}), "预制体占位")
        self.assertEqual(cm({"name": "微信关闭", "w": 160, "h": 60, "type": "unknown", "parent": "顶部", "parent_w": 693, "parent_h": 124}), "预制体占位")
        self.assertEqual(cm({"name": "元宝资源", "w": 157, "h": 43, "type": "unknown", "pixel": True}), "预制体占位")  # 顶层散件
        self.assertEqual(cm({"name": "铜钱资源", "w": 157, "h": 45, "type": "unknown", "pixel": True}), "预制体占位")
        self.assertEqual(cm({"name": "微信关闭", "w": 160, "h": 60, "type": "unknown", "pixel": True}), "预制体占位")
        self.assertEqual(cm({"name": "图层_47", "w": 0, "h": 0, "type": "unknown", "pixel": True}), "空图层")
        self.assertEqual(cm({"name": "组", "type": "emptyContainer"}), "空容器")


class TestToSpecs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="laya_skill_test_")
        self.proj = os.path.join(self.tmp, "proj")
        atlas = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(atlas)
        from PIL import Image
        Image.new("RGBA", (100, 100), (10, 20, 30, 255)).save(os.path.join(atlas, "img_com_kls.png"))
        Image.new("RGBA", (10, 10), (200, 0, 0, 255)).save(os.path.join(atlas, "img_mp_huang.png"))
        self.raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 5}],
            "nodes": {"主界面": [_rnode(x) for x in [
                _img("img_com_kls 拷贝", 20, 100, 680, 500),         # 九宫格（拉伸） + 去「拷贝」
                _img("img_mp_huang1", 30, 30, 102, 103),              # 模糊命中 img_mp_huang
                _img("img_not_exist", 0, 0, 50, 50),                  # 缺失：疑似漏切图
                _text("标题", 200, 40, 200, 30, "排行榜", 30, {"r": 247, "g": 250, "b": 255}),
                _text("段落", 100, 700, 500, 90, "第一行\r第二行，很长的段落文本", 22, {"r": 51, "g": 51, "b": 55}),
                _img("bg_full", 0, 0, 720, 1280),                     # 缺失但名为 bg_
                _img("img_row_1", 50, 900, 600, 60), _img("img_row_2", 50, 970, 600, 60),
            ]]},
        }
        # 让 img_row_* 命中：补一张图
        from PIL import Image
        Image.new("RGBA", (600, 60), (1, 2, 3, 255)).save(os.path.join(atlas, "img_row.png"))
        self.work = os.path.join(self.tmp, "work")
        os.makedirs(self.work)
        json.dump(self.raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run(self, *extra):
        cmd = [sys.executable, os.path.join(SCRIPTS, "to_specs.py"), "--raw", self.work, "--project", self.proj,
               "--name", "DemoView"] + list(extra)
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def test_end_to_end_specs(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        self.assertEqual(len(specs), 1)
        u = specs[0]
        self.assertEqual(u["file"], "DemoView.lh")
        self.assertEqual(u["tree"]["props"]["width"], 720)
        kids = u["tree"]["children"]
        by = {k["props"]["name"]: k for k in kids}
        # 逆序：最后声明的在 children[0]
        self.assertIn("img_com_kls", by)
        self.assertEqual(by["img_com_kls"]["type"], "Image")
        self.assertIn("sizeGrid", by["img_com_kls"]["props"])            # grid_db: 100x100 切图拉到 680x500
        self.assertEqual(by["img_com_kls"]["props"]["skin"], "atlas/common/img_com_kls.png")
        self.assertEqual(by["img_mp_huang1"]["props"]["skin"], "atlas/common/img_mp_huang.png")  # 模糊命中
        # 中文文本名 -> ASCII 兜底占位名 txt / txt_2（text 属性保留原文）
        title = [k for k in kids if k.get("type") == "Label" and k["props"]["text"] == "排行榜"][0]
        self.assertRegex(title["props"]["name"], r"^txt(_\d+)?$")
        self.assertEqual(title["props"]["fontSize"], 30)
        self.assertEqual(title["props"]["color"], "#f7faff")
        seg = [k for k in kids if k.get("type") == "Label" and k["props"]["text"].startswith("第一行")][0]
        # 设计稿已给显式换行（\r）：硬换行不设 wordWrap（否则引擎按框宽二次折行 → 文本被拆行撑高溢出），
        # 与工程既有写法一致：fitContent=yes + align=center + anchor 0.5（如 lockLb「开服00天\n解锁」）
        self.assertNotIn("wordWrap", seg["props"])
        self.assertEqual(seg["props"]["fitContent"], "yes")
        self.assertEqual(seg["props"]["text"], "第一行\n第二行，很长的段落文本")
        # 简单 List 检测：两个等高同宽、等距的兄弟图片不是 container，所以仍是 Image —— 这里只验证不崩
        miss = json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))
        mnames = {m["name"] for m in miss}
        self.assertIn("img_not_exist", mnames)
        self.assertIn("bg_full", mnames)
        md = open(os.path.join(self.work, "specs.missing.md"), encoding="utf-8").read()
        self.assertIn("疑似漏切图", md)

    def test_asset_search_import_and_reminder(self):
        # 缺失图片搜索路径：素材目录里有的自动拷到 assets/atlas/<同名目录> 并生成 Image；两边都没有的要在清单里醒目提醒
        from PIL import Image
        art = os.path.join(self.tmp, "art")
        os.makedirs(os.path.join(art, "切片库"))
        Image.new("RGBA", (400, 200), (9, 9, 9, 255)).save(os.path.join(art, "切片库", "img_zjm_gzjj.png"))  # 节点 200x100 → @2x 等比切片
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 3}],
            "nodes": {"主界面": [
                _rnode(_img("img_zjm_gzjj", 10, 10, 200, 100)),                 # atlas 没有、素材目录有 -> 导入
                {"name": "图层 80", "type": "unknown", "x": 0, "y": 0, "width": 720, "height": 1280,
                 "visible": True, "pixel": True},                               # 两边都没有的整屏位图
                _rnode(_img("img_never", 0, 0, 50, 50)),                        # 两边都没有的规范名
            ]},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "to_specs.py"), "--raw", self.work, "--project", self.proj,
                            "--name", "DemoView", "--asset-search", art, "--found-dir", "atlas/Demo", "--copy-found"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        by = {k["props"]["name"]: k for k in specs[0]["tree"]["children"]}
        self.assertEqual(by["img_zjm_gzjj"]["type"], "Image")
        self.assertEqual(by["img_zjm_gzjj"]["props"]["skin"], "atlas/Demo/img_zjm_gzjj.png")
        self.assertTrue(os.path.exists(os.path.join(self.proj, "assets", "atlas", "Demo", "img_zjm_gzjj.png")))
        self.assertIn("found=1", out)
        miss = json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))
        m = {x["name"]: x for x in miss}
        self.assertTrue(m["图层_80"].get("pixel"))
        self.assertNotIn("img_zjm_gzjj", m)
        self.assertNotIn("found", m["图层_80"])
        self.assertIn("img_never", m)
        md = open(os.path.join(self.work, "specs.missing.md"), encoding="utf-8").read()
        self.assertIn("需向美术要图/确认", md)
        self.assertIn("要美术补切图", md)
        self.assertIn("拼合截图位图", md)
        self.assertIn("图层 80", md)
        self.assertIn("❌ 无", md)
        self.assertIn("img_never", out)                                        # 控制台提醒

    def test_alias_and_solid_color(self):
        # 设计稿乱名层：底/返回按钮/组 266 按「名字+尺寸」认到工程已有切图；纯色块生成为 Box bgColor（现有 RankView 就是 #e1eef5）
        from PIL import Image
        atlas = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(os.path.join(self.proj, "assets", "atlas", "rank"), exist_ok=True)
        Image.new("RGBA", (39, 107), (1, 2, 3, 255)).save(os.path.join(atlas, "img_com_yqqhd.png"))
        Image.new("RGBA", (78, 52), (1, 2, 3, 255)).save(os.path.join(atlas, "btn_com_fh.png"))
        Image.new("RGBA", (288, 89), (1, 2, 3, 255)).save(os.path.join(self.proj, "assets", "atlas", "rank", "img_phb_mq01b.png"))
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 4}],
            "nodes": {"主界面": [
                _rnode(_img("底", 0, 1173, 720, 107)),
                _rnode(_img("返回按钮 拷贝", 19, 1205, 78, 52)),
                _rnode(_img("组 266 拷贝", 232, 406, 288, 89)),
                {"name": "纯色：e1eef5", "type": "unknown", "x": 0, "y": 523, "width": 720, "height": 520,
                 "visible": True, "pixel": True},
                # 名对尺寸不对：不能套别名
                _rnode(_img("底", 10, 10, 200, 50)),
            ]},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        kids = specs[0]["tree"]["children"]
        by = _index(specs[0]["tree"])   # 自动分组可能把同在底栏的层收进 Box，递归找
        # 中文层名命中别名后节点名取切图的 ASCII 名（底->img_com_yqqhd）
        self.assertEqual(by["img_com_yqqhd"]["type"], "Image")
        self.assertIn(by["img_com_yqqhd"]["props"]["skin"], ("atlas/common/img_com_yqqhd.png",))
        self.assertEqual(by["btn_com_fh"]["props"]["skin"], "atlas/common/btn_com_fh.png")
        self.assertEqual(by["img_phb_mq01b"]["props"]["skin"], "atlas/rank/img_phb_mq01b.png")
        colbox = [k for k in kids if k["type"] == "Box" and k["props"].get("bgColor") == "#e1eef5"]
        self.assertEqual(len(colbox), 1)
        self.assertEqual((colbox[0]["props"]["width"], colbox[0]["props"]["height"]), (720, 520))
        # 尺寸不符的「底」仍按模糊/缺失处理，不能误配
        miss = json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))
        self.assertTrue(any(m["name"] == "底" and m.get("w") == 200 for m in miss))
        self.assertIn("alias=3", out)
        self.assertIn("color=1", out)

    def test_name_with_stray_space_and_alias_qfujl(self):
        # 设计稿手滑打空格：img_jbxt _xbt3 -> clean_name 成 img_jbxt__xbt3，规整后应命中 atlas 的 img_jbxt_xbt3
        from PIL import Image
        rk = os.path.join(self.proj, "assets", "atlas", "rank")
        os.makedirs(rk, exist_ok=True)
        Image.new("RGBA", (30, 30), (1, 2, 3, 255)).save(os.path.join(rk, "img_jbxt_xbt3.png"))
        Image.new("RGBA", (104, 114), (1, 2, 3, 255)).save(os.path.join(rk, "btn_phb_qfujl.png"))
        at = to_specs.Atlas(os.path.join(self.proj, "assets"))
        self.assertEqual(at.lookup("img_jbxt__xbt3"), ("atlas/rank/img_jbxt_xbt3.png", "exact-norm"))
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 2}],
            "nodes": {"主界面": [
                _rnode(_img("全服奖励", 597, 381, 100, 107)),                 # 中文名 -> 别名 btn_phb_qfujl
                _rnode(_img("img_jbxt _xbt3", 100, 586, 486, 39)),           # 名字带空格 -> 规整命中
            ]},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        by = {k["props"]["name"]: k for k in json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]}
        self.assertEqual(by["btn_phb_qfujl"]["props"]["skin"], "atlas/rank/btn_phb_qfujl.png")
        self.assertEqual(by["img_jbxt__xbt3"]["props"]["skin"], "atlas/rank/img_jbxt_xbt3.png")
        self.assertIn("alias=1", out)
        self.assertIn("fuzzy=1", out)

    def test_flat_rows_to_list_and_buttons(self):
        # 平铺散层等距行（3 张同尺寸行位图 + 按钮/文本散层）-> List r1x3 spaceY=7，按钮 btn_* -> Button(stateNum 按切图高度推断)
        from PIL import Image
        com = os.path.join(self.proj, "assets", "atlas", "common")
        Image.new("RGBA", (550, 153), (1, 2, 3, 255)).save(os.path.join(com, "img_row.png"))
        Image.new("RGBA", (200, 73), (1, 2, 3, 255)).save(os.path.join(com, "btn_com_huangs.png"))
        Image.new("RGBA", (190, 124), (1, 2, 3, 255)).save(os.path.join(com, "btn_two.png"))
        rows = []
        for i, y in enumerate((338, 498, 658)):
            rows.append({"name": "img_row 拷贝 %d" % (i + 1), "type": "unknown", "x": 152, "y": y,
                         "width": 550, "height": 153, "visible": True})
        rows.append({"name": "btn_com_huangs", "type": "unknown", "x": 531, "y": 413, "width": 160, "height": 57, "visible": True})
        rows.append({"name": "btn_two", "type": "unknown", "x": 100, "y": 900, "width": 176, "height": 62, "visible": True})
        rows.append(_rnode(_text("30元", 584, 440, 55, 24, "30元", 24, {"r": 255, "g": 255, "b": 255})))
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 6}],
            "nodes": {"主界面": rows},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        lists = [k for k in kids if k["type"] == "List"]
        self.assertEqual(len(lists), 1, out)
        lp = lists[0]["props"]
        self.assertEqual((lp["x"], lp["y"], lp["width"]), (152, 338, 550))
        self.assertEqual((lp["repeatX"], lp["repeatY"], lp["spaceY"]), (1, 3, 7))
        item = lists[0]["children"][0]
        self.assertEqual(item["props"]["name"], "itemRender")
        names = [c["props"]["name"] for c in item["children"]]
        self.assertIn("img_row", names)                 # 模板用第 1 行
        self.assertIn("btn_com_huangs", names)          # 同行按钮收进模板
        b1 = [c for c in item["children"] if c["props"]["name"] == "btn_com_huangs"][0]
        self.assertEqual((b1["type"], b1["props"]["stateNum"]), ("Button", 1))
        b2 = [k for k in kids if k["props"]["name"] == "btn_two"][0]
        self.assertEqual((b2["type"], b2["props"]["stateNum"]), ("Button", 2))   # 190x124 两态切图
        self.assertIn("button=2", out)

    def _mk_prefab(self, rel, uuid):
        """在假工程里造一个 prefab（.lh + .meta），返回相对 assets 的路径。"""
        p = os.path.join(self.proj, "assets", rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"_$ver": 1, "_$type": "Box", "name": "Root", "_$child": []}, f)
        with open(p + ".meta", "w", encoding="utf-8") as f:
            json.dump({"uuid": uuid}, f)
        return rel

    def test_prefab_bind_top_bar(self):
        # 公共 prefab 自动装配：顶部 693x124 -> HomeHeadResourceView；元宝资源+铜钱资源(+微信关闭) 散件 -> CommonTopResItem
        u_home = "89f7bd99-1111-4111-8111-111111111111"
        u_top = "23292c02-2222-4222-8222-222222222222"
        self._mk_prefab("pages/home/HomeHeadResourceView.lh", u_home)
        self._mk_prefab("pages/common/CommonTopResItem.lh", u_top)
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 4}],
            "nodes": {"主界面": [
                {"name": "顶部", "type": "unknown", "x": 0, "y": 0, "width": 693, "height": 124, "visible": True},
                {"name": "元宝资源", "type": "unknown", "x": 175, "y": 23, "width": 157, "height": 43, "visible": True},
                {"name": "铜钱资源", "type": "unknown", "x": 359, "y": 22, "width": 157, "height": 45, "visible": True},
                {"name": "微信关闭", "type": "unknown", "x": 542, "y": 15, "width": 160, "height": 60, "visible": True},
            ]},
        }
        with open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual([k["props"]["name"] for k in kids], ["CommonTopResItem", "HomeHeadResourceView"])   # 逆序
        home = kids[1]
        self.assertEqual((home["type"], home["prefab"], home["prefab_path"]),
                         ("Prefab", u_home, "pages/home/HomeHeadResourceView.lh"))
        self.assertEqual((home["props"]["x"], home["props"]["y"]), (0, 0))
        top = kids[0]
        self.assertEqual((top["type"], top["prefab"]), ("Prefab", u_top))
        self.assertEqual((top["props"]["x"], top["props"]["y"]), (176, 26))   # 元宝资源(175,23) + (1,3)
        self.assertIn("prefab=2", out)
        miss = json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))
        self.assertEqual([m["name"] for m in miss], [])

    def test_flat_rows_prefab_item(self):
        # 平铺等距行（550x153 的 组 1）命中 rules/prefab_rules.json list_items -> List.itemRender 直接用 LimitGiftItem 预制体
        u_item = "b08a99a2-7ae4-4dbd-9545-eb5be8e81c83"
        self._mk_prefab("pages/limitgift/LimitGiftItem.lh", u_item)
        rows = [{"name": "组 1", "type": "container", "x": 152, "y": 338, "width": 550, "height": 153,
                 "visible": True, "children": [{"name": "bg", "type": "unknown", "x": 152, "y": 338,
                                                "width": 550, "height": 153, "visible": True}]}]
        for i, y in enumerate((498, 658, 818)):
            rows.append({"name": "组 1 拷贝 %d" % (i + 9), "type": "unknown", "x": 152, "y": y,
                         "width": 550, "height": 153, "visible": True})
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 4}],
            "nodes": {"主界面": rows},
        }
        with open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        lp = kids[0]
        self.assertEqual(lp["type"], "List")
        self.assertEqual((lp["props"]["x"], lp["props"]["y"], lp["props"]["width"], lp["props"]["height"]), (152, 338, 550, 633))
        self.assertEqual((lp["props"]["repeatX"], lp["props"]["repeatY"], lp["props"]["spaceY"]), (1, 4, 7))
        item = lp["children"][0]
        self.assertEqual((item["type"], item["prefab"], item["props"]["name"]), ("Prefab", u_item, "LimitGiftItem"))
        self.assertEqual((item["props"]["width"], item["props"]["height"], item["props"]["x"], item["props"]["y"]), (550, 153, 0, 0))
        self.assertIn("prefab=1", out)

    def test_prefab_rule_skipped_without_meta(self):
        # prefab 的 .meta 不存在（工程里没这个预制体）时规则整条不生效，退回原处理（不生成悬空 prefab 引用）
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 1}],
            "nodes": {"主界面": [
                {"name": "元宝资源", "type": "unknown", "x": 175, "y": 23, "width": 157, "height": 43, "visible": True},
            ]},
        }
        with open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8") as f:
            json.dump(raw, f, ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertFalse(any(k["type"] == "Prefab" for k in kids))
        self.assertIn("prefab=0", out.split("TOTAL")[-1])

    # ---------------- v1.3.0：模型在环（项目事实 + 决策记录 + prefab overrides） ----------------
    def _mk_button_atlas(self, names):
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        for nm, sz in names:
            Image.new("RGBA", sz, (120, 160, 220, 255)).save(os.path.join(d, nm))

    def test_button_script_facts_and_reddot_opt_in(self):
        # Button.ts 组件定义取自项目事实（工程 .lh 里真实挂的）；Reddot.ts 不按名字猜，只有模型 --reddot 点名才挂
        self._mk_button_atlas([("btn_go.png", (100, 50)), ("btn_other.png", (100, 50))])
        bts = {"_$type": "6efc0bff-dcfd-4946-a4a3-4514bedd16e8", "scriptPath": "../src/script/Button.ts"}
        rd = {"_$type": "dab216fb-3ecf-492b-ad7c-6a08b016aec2", "scriptPath": "../src/script/prefab/Reddot.ts", "text": ""}
        old = {"_$ver": 1, "_$id": "r0", "_$type": "Box", "name": "Root", "_$child": [
            {"_$id": "b1", "_$type": "Button", "name": "btnGo", "x": 0, "y": 0, "width": 100, "height": 50,
             "skin": "atlas/common/btn_go.png", "stateNum": 1, "_$comp": [bts, rd]}]}
        os.makedirs(os.path.join(self.proj, "assets", "pages", "old"), exist_ok=True)
        json.dump(old, open(os.path.join(self.proj, "assets", "pages", "old", "OldView.lh"), "w", encoding="utf-8"), ensure_ascii=False)
        raw = {"boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
               "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 2}],
               "nodes": {"主界面": [
                   {"name": "btn_go", "type": "unknown", "x": 10, "y": 10, "width": 100, "height": 50, "visible": True},
                   {"name": "btn_other", "type": "unknown", "x": 200, "y": 10, "width": 100, "height": 50, "visible": True}]}}
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run("--refresh-facts")
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        by = {k["props"]["name"]: k for k in json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]}
        self.assertEqual(by["btn_go"]["type"], "Button")
        self.assertEqual([c["_$type"] for c in by["btn_go"]["props"]["_comp"]], [bts["_$type"]])   # 默认只挂 Button.ts
        self.assertEqual([c["_$type"] for c in by["btn_other"]["props"]["_comp"]], [bts["_$type"]])
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("btn_go", dec)
        self.assertIn("先例", dec)  # 工程同皮肤按钮有 Reddot 先例 → 写进决策记录提醒模型，但不擅自挂
        # 模型复核后点名挂红点
        r = self._run("--reddot", "btn_go")
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        by = {k["props"]["name"]: k for k in json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]}
        self.assertEqual([c["_$type"] for c in by["btn_go"]["props"]["_comp"]], [bts["_$type"], rd["_$type"]])
        self.assertEqual([c["_$type"] for c in by["btn_other"]["props"]["_comp"]], [bts["_$type"]])
        self.assertIn("--reddot", open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read())

    def _mk_progress_prefab(self):
        from PIL import Image
        u = "a23ca623-5e10-4b5f-8094-0dd26e15fd92"
        rel = "pages/common/PanelProgressBar.lh"
        p = os.path.join(self.proj, "assets", rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        pf = {"_$ver": 1, "_$id": "mz", "_$type": "Box", "name": "Box", "width": 352, "height": 28, "_$child": [
            {"_$id": "6t23zwld", "_$type": "Image", "name": "bgImg", "width": 352, "height": 28, "useSourceSize": True},
            {"_$id": "erelban9", "_$type": "Panel", "name": "pbPl", "width": 352, "height": 28, "_$child": [
                {"_$id": "ttqq6c00", "_$type": "Image", "name": "pbImg", "width": 352, "height": 28, "useSourceSize": True}]},
            {"_$id": "i3f92ljl", "_$type": "Label", "name": "pbLb", "x": 153, "y": 4, "width": 46, "height": 21, "text": "", "fontSize": 20, "color": "#FFFFFF"}]}
        json.dump(pf, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"uuid": u}, open(p + ".meta", "w", encoding="utf-8"))
        d = os.path.join(self.proj, "assets", "atlas", "common")
        Image.new("RGBA", (20, 18), (30, 30, 34, 255)).save(os.path.join(d, "progress_demo.png"))
        Image.new("RGBA", (20, 18), (220, 170, 40, 255)).save(os.path.join(d, "progress_demo$bar.png"))
        # v1.6.18：切图 .meta 自带九宫格（grid_db 没有时的兜底）→ pbImg 拉伸时 overrides 必须带 sizeGrid
        for nm in ("progress_demo.png", "progress_demo$bar.png"):
            json.dump({"importer": {"sizeGrid": [6, 10, 6, 6, 0]}},
                      open(os.path.join(d, nm + ".meta"), "w", encoding="utf-8"))
        return u

    def test_progress_pair_to_panel_progress_bar(self):
        # 同级 <底图> + <底图>$bar + 覆盖其上的 15/20 文本 → PanelProgressBar 实例，设计值经 overrides 填进 prefab 子节点
        u = self._mk_progress_prefab()
        raw = {"boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
               "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 3}],
               "nodes": {"主界面": [
                   {"name": "progress_demo", "type": "unknown", "x": 45, "y": 377, "width": 100, "height": 18, "visible": True},
                   {"name": "progress_demo$bar", "type": "unknown", "x": 46, "y": 378, "width": 84, "height": 16, "visible": True},
                   {"name": "进度文本", "type": "text", "x": 72, "y": 378, "width": 45, "height": 15, "visible": True,
                    "textStyle": {"text": "15/20", "size": 16, "color": "#ffffff"}}]}}
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        pf = kids[0]
        self.assertEqual((pf["type"], pf["prefab"], pf["props"]["name"]), ("Prefab", u, "bar"))
        self.assertEqual((pf["props"]["x"], pf["props"]["y"], pf["props"]["width"], pf["props"]["height"]), (45, 377, 100, 18))
        ovs = {o["_$override"]: o for o in pf["overrides"]}
        self.assertEqual(ovs["6t23zwld"]["skin"], "atlas/common/progress_demo.png")
        self.assertEqual((ovs["6t23zwld"]["width"], ovs["6t23zwld"]["height"], ovs["6t23zwld"]["useSourceSize"]), (100, 18, False))
        self.assertEqual(ovs["6t23zwld"]["sizeGrid"], "6,10,6,6,0")        # 20x18 拉到 100x18 → 九宫格（不被硬拉伸）
        # pbPl：内缩边 + 设计稿已完成宽度 84；pbImg：内槽满宽 98（运行时只改 pbPl.width）；文本居中
        self.assertEqual((ovs["erelban9"]["x"], ovs["erelban9"]["y"], ovs["erelban9"]["width"], ovs["erelban9"]["height"]), (1, 1, 84, 16))
        self.assertEqual((ovs["ttqq6c00"]["skin"], ovs["ttqq6c00"]["width"], ovs["ttqq6c00"]["height"]), ("atlas/common/progress_demo$bar.png", 98, 16))
        self.assertEqual(ovs["ttqq6c00"]["sizeGrid"], "6,10,6,6,0")        # pbImg 同样要带九宫格（用户报「拉伸形变」处）
        self.assertEqual(ovs["i3f92ljl"]["text"], "15/20")
        self.assertEqual(ovs["i3f92ljl"]["stroke"], 1)
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("PanelProgressBar.lh", dec)
        self.assertIn("pbPl", dec)

    def test_render_label_engine_layout_and_overflow(self):
        # 离线渲染按引擎语义排文本：leading=额外行间距、wordWrap=true 才按框宽折行、align/valign 默认 left/top；
        # 折后放不下（超框）要报 label_overflow，别再出现"引擎里已溢出、离线图还显示正常"的假阳性
        import render_check as RC
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "a", "_$type": "Label", "name": "ok", "x": 50, "y": 50, "width": 70, "height": 80,
             "anchorX": 0.5, "anchorY": 0.5, "text": "20-10\n解锁", "fontSize": 26, "color": "#436797",
             "fitContent": "yes", "align": "center", "valign": "middle", "leading": 2},
            {"_$id": "b", "_$type": "Label", "name": "bad", "x": 200, "y": 50, "width": 41, "height": 52,
             "text": "20-10解锁", "fontSize": 26, "color": "#ffffff", "wordWrap": True,
             "fitContent": "none", "align": "center", "valign": "middle", "leading": 2},
        ]}
        im, stat, missing = RC.render_lh(lh, os.path.join(self.proj, "assets"))
        self.assertFalse(missing)
        self.assertEqual(stat["label"], 2)
        self.assertEqual(stat["label_overflow"], 1)   # 只有 bad：41 宽折不下 3 个字宽的内容

    def test_render_prefab_overrides_and_panel_clip(self):
        # 离线渲染：prefab 实例展开时 overrides 要传到 Panel 的子节点（pbImg）并按 pbPl 宽度裁剪
        import render_check as RC
        u = self._mk_progress_prefab()
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "p1", "_$type": "Prefab", "_$prefab": u, "name": "bar", "x": 11, "y": 115, "width": 100, "height": 18,
             "_$child": [
                 {"_$override": "6t23zwld", "skin": "atlas/common/progress_demo.png", "width": 100, "height": 18, "useSourceSize": False},
                 {"_$override": "erelban9", "x": 1, "y": 1, "width": 84, "height": 16},
                 {"_$override": "ttqq6c00", "skin": "atlas/common/progress_demo$bar.png", "width": 98, "height": 16, "useSourceSize": False},
                 {"_$override": "i3f92ljl", "text": "15/20", "x": 40, "y": 1, "width": 45, "height": 15, "fontSize": 16, "stroke": 1}]}]}
        im, stat, missing = RC.render_lh(lh, os.path.join(self.proj, "assets"))
        self.assertEqual(stat["prefab"], 1)
        self.assertFalse(missing)
        # 填充区（0<dx<84）：金色 bar 压过深色底；裁剪区外（dx>84）：露出的仍是深色底图
        # 取填充区左侧未被文字覆盖的点（文本 x=40 默认左对齐，旧版渲染把它当居中画会盖住 dx=40）
        r1, g1, b1 = im.getpixel((11 + 20, 115 + 8))
        self.assertGreater(g1, 120, (r1, g1, b1))      # 金 220,170,40
        r2, g2, b2 = im.getpixel((11 + 95, 115 + 8))
        self.assertLess(g2, 80, (r2, g2, b2))          # 底 30,30,34

    # ---------------- v1.3.1：官方 Button 规范（两态单态尺寸 + 吸收按钮文本） ----------------
    def test_two_state_button_absorbs_label(self):
        # 两态按钮按官方 up/over/down 承载设计稿文本，设计稿文本层被吸收（不再另起 Label）
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        for nm in ("btn_com_qh01.png", "btn_com_qh03.png"):
            im = Image.new("RGBA", (140, 120), (80, 80, 80, 255))
            im.paste(Image.new("RGBA", (140, 60), (40, 60, 90, 255)), (0, 60))
            im.save(os.path.join(d, nm))
        prev = Image.new("RGB", (720, 1280), (255, 255, 255))
        sk = Image.open(os.path.join(d, "btn_com_qh01.png")).convert("RGB")
        prev.paste(sk.crop((0, 60, 140, 120)).resize((162, 57)), (196, 1095))   # 选中态
        prev.paste(sk.crop((0, 0, 140, 60)).resize((162, 57)), (362, 1095))     # 未选态
        prev.save(os.path.join(self.work, "preview.png"))
        raw = {"boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
               "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 4}],
               "nodes": {"主界面": [
                   {"name": "btn_com_qh01", "type": "unknown", "x": 196, "y": 1095, "width": 162, "height": 57, "visible": True},
                   {"name": "btn_com_qh03", "type": "unknown", "x": 362, "y": 1095, "width": 162, "height": 57, "visible": True},
                   {"name": "装备", "type": "text", "x": 251, "y": 1110, "width": 51, "height": 25, "visible": True,
                    "textStyle": {"text": "装备", "size": 26, "color": "#FFFFFF"}},
                   {"name": "专武", "type": "text", "x": 418, "y": 1110, "width": 51, "height": 25, "visible": True,
                    "textStyle": {"text": "专武", "size": 26, "color": "#676989"}}]}}
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertFalse(any(k["type"] == "Label" for k in kids), out)  # 文本已吸收，不重复画
        by = _index(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        self.assertEqual((by["btn_com_qh01"]["props"]["label"], by["btn_com_qh01"]["props"]["selected"]), ("装备", True))
        self.assertEqual(by["btn_com_qh01"]["props"]["labelColors"], "#676989,#676989,#ffffff")
        self.assertEqual(by["btn_com_qh01"]["props"]["labelSize"], 26)
        self.assertFalse(by["btn_com_qh03"]["props"].get("selected"))
        self.assertEqual(by["btn_com_qh03"]["props"]["label"], "专武")
        self.assertEqual(by["btn_com_qh03"]["props"]["labelColors"], "#676989,#676989,#fffdfa")
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("吸收设计稿文本", dec)

    def test_render_button_selected_label_color(self):
        # 离线渲染：两态按钮 selected 时 labelColors 取下标 2（down/选中），未选取下标 0（up）
        import render_check as RC
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "b1", "_$type": "Button", "name": "sel", "x": 20, "y": 20, "width": 160, "height": 50,
             "stateNum": 2, "selected": True, "label": "装备", "labelSize": 26,
             "labelColors": "#101010,#101010,#ffffff"},
            {"_$id": "b2", "_$type": "Button", "name": "unsel", "x": 20, "y": 100, "width": 160, "height": 50,
             "stateNum": 2, "label": "专武", "labelSize": 26,
             "labelColors": "#202020,#202020,#ffffff"}]}
        im, _, _ = RC.render_lh(lh, os.path.join(self.proj, "assets"))
        # 选中按钮有白色文字像素；未选按钮没有（它是深灰字）
        sel = im.crop((60, 25, 140, 65))
        unsel = im.crop((60, 105, 140, 145))
        self.assertGreater(sum(1 for px in sel.getdata() if px[0] > 235 and px[1] > 235 and px[2] > 235), 20)
        self.assertEqual(sum(1 for px in unsel.getdata() if px[0] > 235 and px[1] > 235 and px[2] > 235), 0)

    def test_render_prefab_scale_and_leaf_list_template(self):
        # HeroStarListItem 类写法：prefab 实例带 scale/anchor/width，内部 List 模板本身是 Image
        from PIL import Image
        import render_check as RC
        assets = os.path.join(self.proj, "assets")
        d = os.path.join(assets, "atlas", "common")
        os.makedirs(d, exist_ok=True)
        Image.new("RGBA", (48, 48), (255, 40, 40, 255)).save(os.path.join(d, "img_test_star.png"))
        uuid = "12345678-1111-2222-3333-444444444444"
        pf = {"_$ver": 1, "_$id": "pfr", "_$type": "Box", "name": "Root", "width": 220, "height": 48, "_$child": [
            {"_$id": "lst1", "_$type": "List", "name": "listStar", "width": 220, "height": 48,
             "repeatX": 5, "repeatY": 1, "spaceX": -5,
             "_$child": [{"_$id": "tmpl", "_$type": "Image", "name": "img_com_star",
                          "width": 48, "height": 48, "skin": "atlas/common/img_test_star.png",
                          "useSourceSize": True, "color": "#ffffff"}]}]}
        pdir = os.path.join(assets, "pages", "common")
        os.makedirs(pdir, exist_ok=True)
        json.dump(pf, open(os.path.join(pdir, "TestStarList.lh"), "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"uuid": uuid}, open(os.path.join(pdir, "TestStarList.lh.meta"), "w", encoding="utf-8"))
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "ins", "_$prefab": uuid, "name": "starList", "x": 100, "y": 100,
             "width": 134, "height": 48, "anchorX": 0.5, "anchorY": 0.5,
             "scaleX": 0.5, "scaleY": 0.5, "visible": True,
             "_$child": [{"_$override": "lst1", "repeatX": 3, "spaceX": -5, "width": 134}]}]}
        im, stat, missing = RC.render_lh(lh, assets)
        self.assertEqual(stat["prefab"], 1, stat)
        self.assertEqual(stat["list"], 1, stat)
        self.assertEqual(missing, [])
        # 实例 anchor(0.5) + scale(0.5)：左上角 = 100 - 134*0.5/2 = 66.5，纵坐标 = 100 - 48*0.5/2 = 88
        # 3 颗星中心 x ≈ 66.5+12, +33.5, +55 → 第 3 颗在 x≈122, y≈100
        self.assertGreater(sum(1 for px in im.crop((110, 90, 135, 112)).getdata() if px[0] > 200 and px[1] < 80), 20)
        self.assertEqual(sum(1 for px in im.crop((160, 90, 190, 112)).getdata() if px[0] > 200 and px[1] < 80), 0)

    def test_view_names_trailing_space(self):
        # 画板名带尾空格（蓝湖常见）：--names 映射仍能命中
        arts = [{"name": "每月限购 "}, {"name": "每周限购"}]
        m = to_specs.parse_names("每月限购=LimitActivityMonthlyView,每周限购=LimitActivityWeeklyView")
        self.assertEqual(to_specs.resolve_view_names(arts, None, m, None),
                         ["LimitActivityMonthlyView", "LimitActivityWeeklyView"])

    def test_ascii_ident_names(self):
        # 组件名只允许 ASCII 标识符：中文名按类型兜底/保留 ASCII 片段，同级重名自动 _2，原 ASCII 名不动
        ai = to_specs.ascii_ident
        self.assertEqual(ai("starList", "Box"), "starList")
        self.assertEqual(ai("txt_皮肤加成(7星)", "Label"), "txt_7")
        self.assertEqual(ai("txt_攻击：5%", "Label"), "txt_5")
        self.assertEqual(ai("txt_时装名字", "Label"), "txt")
        self.assertEqual(ai("卡牌01", "Box"), "box_01")
        self.assertEqual(ai("卡牌_左", "Box"), "box")
        self.assertEqual(ai("激活", "Box"), "box")
        self.assertEqual(ai("组 225", "Box"), "box_225")
        self.assertEqual(ai("按钮", "Button"), "btn")
        self.assertEqual(ai("图片", "Image"), "img")
        kids = [{"type": "Label", "props": {"name": "txt_默认"}},
                {"type": "Label", "props": {"name": "txt_时装名字"}},
                {"type": "Box", "props": {"name": "卡牌01"}, "children": [
                    {"type": "Label", "props": {"name": "txt_时装名字"}}, {"type": "Label", "props": {"name": "txt_名字"}}]}]
        renames = []
        to_specs.sanitize_names(kids, renames)
        self.assertEqual([k["props"]["name"] for k in kids], ["txt", "txt_2", "box_01"])
        self.assertEqual([c["props"]["name"] for c in kids[2]["children"]], ["txt", "txt_2"])
        self.assertEqual(len(renames), 5)  # 每个改名节点一条映射（旧名->最终名）
        # 端到端：specs.json 里不再有中文节点名，且 decisions.md 列出改名
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        import re as _re
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        bad = []

        def walk(n):
            if _re.search(r"[^\x00-\x7f]", n["props"]["name"]):
                bad.append(n["props"]["name"])
            for c in n.get("children", []) or []:
                walk(c)

        for k in specs[0]["tree"]["children"]:
            walk(k)
        self.assertEqual(bad, [])
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("节点名 ASCII 化", dec)

    # ---------------- v1.4.0：通用组件（assets/pages/common）装配 ----------------
    def _write_raw(self, nodes, extra_art=None):
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": len(nodes)}],
            "nodes": {"主界面": nodes},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)

    def _mk_lh(self, rel, uuid, lh):
        p = os.path.join(self.proj, "assets", rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        json.dump(lh, open(p, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"uuid": uuid}, open(p + ".meta", "w", encoding="utf-8"))

    def _atlas_img(self, name, size, color=(120, 160, 220, 255)):
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        Image.new("RGBA", size, color).save(os.path.join(d, name))

    def test_button_skin_to_button1_prefab(self):
        # 通用按钮皮肤（btn_com_huangs / btn_com_lans）→ Button1/Button2 预制体实例：
        # x,y 取按钮中心 + anchor 0.5，设计稿文字写进内部 btn.label/labelSize/labelColors；--reddot 点名时挂到实例 _$comp
        u1 = "00b0bb56-1111-4111-8111-111111111111"
        pf = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Box", "width": 200, "height": 73, "_$child": [
            {"_$id": "5wbpev2p", "_$type": "Button", "name": "btn", "x": 100, "y": 37, "width": 200, "height": 73,
             "anchorX": 0.5, "anchorY": 0.5, "stateNum": 1, "label": "", "labelSize": 28,
             "labelColors": "#a25e1b,#a25e1b,#a25e1b"}]}
        self._mk_lh("pages/common/Button1.lh", u1, pf)
        self._atlas_img("btn_com_huangs.png", (200, 73))
        self._write_raw([
            {"name": "btn_com_huangs", "type": "unknown", "x": 260, "y": 1024, "width": 200, "height": 73, "visible": True},
            {"name": "返回玩法", "type": "text", "x": 305, "y": 1048, "width": 110, "height": 26, "visible": True,
             "textStyle": {"text": "返回玩法", "size": 28, "color": "#a25e1b"}},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)              # 文字被按钮吸收
        b = kids[0]
        self.assertEqual((b["type"], b["prefab"], b["prefab_path"]), ("Prefab", u1, "pages/common/Button1.lh"))
        p = b["props"]
        self.assertEqual((p["name"], p["x"], p["y"], p["anchorX"], p["anchorY"]), ("btn_com_huangs", 360, 1060.5, 0.5, 0.5))
        self.assertNotIn("width", p)                      # 与 prefab 根同尺寸时不覆盖宽高（人类写法）
        self.assertEqual(b["overrides"], [{"_$override": "5wbpev2p", "label": "返回玩法", "labelSize": 28,
                                           "labelColors": "#a25e1b,#a25e1b,#a25e1b"}])
        self.assertNotIn("_comp", p)
        self.assertIn("button_prefab:btn_com_huangs", open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read())
        r = self._run("--reddot", "btn_com_huangs")
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        b = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"][0]
        self.assertEqual([c["scriptPath"] for c in b["props"]["_comp"]], ["../src/script/prefab/Reddot.ts"])

    def test_star_row_to_hero_star_list_item(self):
        # 横排等距同尺寸 img_com_star → HeroStarListItem 实例：anchor 0.5、scale=单星÷48、override listStar 的 repeatX/spaceX/width
        us = "d33b4a3f-1111-4111-8111-111111111111"
        pf = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 220, "height": 48, "_$child": [
            {"_$id": "dcze8sc4", "_$type": "List", "name": "listStar", "width": 220, "height": 48,
             "repeatX": 5, "repeatY": 1, "spaceX": -5}]}
        self._mk_lh("pages/hero/item/HeroStarListItem.lh", us, pf)
        self._atlas_img("img_com_star.png", (48, 48))
        self._write_raw([
            {"name": "img_com_star *40%", "type": "unknown", "x": x, "y": 102, "width": 16, "height": 16, "visible": True}
            for x in (32, 45, 58, 71)])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        s = kids[0]
        self.assertEqual((s["type"], s["prefab"], s["props"]["name"]), ("Prefab", us, "starList"))
        p = s["props"]
        self.assertEqual((p["x"], p["y"], p["anchorX"], p["anchorY"]), (59.5, 110, 0.5, 0.5))
        self.assertEqual((p["scaleX"], p["scaleY"], p["width"], p["height"]), (0.3333, 0.3333, 165, 48))
        self.assertEqual(s["overrides"], [{"_$override": "dcze8sc4", "repeatX": 4, "spaceX": -9.0, "width": 165.0}])

    def test_icon_grid_to_icon_item_prefab(self):
        # 102×102 左右的奖励格（格内 = 道具图 + 数量）→ List listAward，itemRender 直接用公共 IconItem 预制体
        ui = "b81c5e01-1111-4111-8111-111111111111"
        self._mk_lh("pages/common/IconItem.lh", ui, {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Box",
                                                     "width": 102, "height": 102, "_$child": []})
        nodes = []
        for i, x in enumerate((129, 249, 369)):
            nodes.append({"name": "道具0%d" % (i + 1), "type": "container", "x": x, "y": 872, "width": 102, "height": 103,
                          "visible": True, "children": [
                              {"name": "i104%d" % i, "type": "unknown", "x": x + 10, "y": 879, "width": 83, "height": 86, "visible": True},
                              {"name": "99", "type": "text", "x": x + 72, "y": 951, "width": 23, "height": 15, "visible": True,
                               "textStyle": {"text": "99", "size": 20, "color": "#ffffff"}}]})
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        lp = kids[0]
        self.assertEqual(lp["type"], "List")
        self.assertEqual((lp["props"]["name"], lp["props"]["repeatX"], lp["props"]["spaceX"]), ("listAward", 3, 18))
        self.assertEqual((lp["props"]["x"], lp["props"]["y"], lp["props"]["width"], lp["props"]["height"]), (129, 872, 342, 103))
        item = lp["children"][0]
        self.assertEqual((item["type"], item["prefab"], item["props"]["name"]), ("Prefab", ui, "IconItem"))
        self.assertIn("prefab=1", out)

    def test_icon_cell_semantic_to_icon_item_prefab(self):
        # v1.6.19：独立单格「img_mp_huang 底框 + 右下角纯数字数量文本」恰好两层 → 直接换 public IconItem 实例（不必在 List 里）；
        # 反例：框 + 具体道具图 + 概率% (概率公示 item) 不算；只有底框没数量的（时装自选格）不算
        ui = "b81c5e01-2222-4222-8222-222222222222"
        self._mk_lh("pages/common/IconItem.lh", ui, {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Box",
                                                     "width": 102, "height": 102, "_$child": []})
        self._atlas_img("img_mp_huang.png", (102, 103))
        self._atlas_img("i120441.png", (76, 92))
        nodes = [
            # ① 命中：框 + 右下角 99（等价 恭喜获得 rewardBox）
            {"name": "道具", "type": "container", "x": 309, "y": 589, "width": 102, "height": 103, "visible": True, "children": [
                {"name": "img_mp_huang", "type": "unknown", "x": 309, "y": 589, "width": 102, "height": 103, "visible": True},
                {"name": "99", "type": "text", "x": 381, "y": 668, "width": 23, "height": 15, "visible": True,
                 "textStyle": {"text": "99", "size": 20, "color": "#ffffff"}}]},
            # ② 反例：框 + 道具图 + 概率 "25%"（等价概率公示 item）→ 不换
            {"name": "道具01", "type": "container", "x": 120, "y": 300, "width": 102, "height": 103, "visible": True, "children": [
                {"name": "img_mp_huang", "type": "unknown", "x": 120, "y": 300, "width": 102, "height": 103, "visible": True},
                {"name": "i120441", "type": "unknown", "x": 126, "y": 304, "width": 76, "height": 92, "visible": True},
                {"name": "25%", "type": "text", "x": 150, "y": 408, "width": 40, "height": 17, "visible": True,
                 "textStyle": {"text": "25%", "size": 22, "color": "#464b57"}}]},
            # ③ 反例：只有底框没有数量文本（等价时装自选格）→ 不换
            {"name": "自选格", "type": "container", "x": 120, "y": 560, "width": 102, "height": 103, "visible": True, "children": [
                {"name": "img_mp_huang", "type": "unknown", "x": 120, "y": 560, "width": 102, "height": 103, "visible": True}]},
        ]
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        hits = [k for k in kids if k.get("type") == "Prefab" and k.get("prefab") == ui]
        self.assertEqual(len(hits), 1, out)
        p = hits[0]["props"]
        self.assertEqual((hits[0]["prefab_path"], p["name"], p["x"], p["y"]), ("pages/common/IconItem.lh", "IconItem", 309, 589))
        self.assertNotIn("width", p)
        self.assertNotIn("height", p)
        # 反例仍是普通节点（不是 IconItem）；25% 那个格子还在（可能被 auto_group 收进 Box，递归找）
        found = []

        def _walk(n):
            if n.get("type") == "Label" and n["props"].get("text") == "25%":
                found.append(n)
            for c in n.get("children") or []:
                _walk(c)
        for k in kids:
            _walk(k)
        self.assertEqual(len(found), 1, out)
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("icon_item(语义格)", dec)
        self.assertIn("img_mp_huang、99", dec)

    def test_reuse_item_template_same_structure(self):
        # v1.6.20：同屏散放的静态 Box 与本屏某 List 的 itemRender 结构完全一致（同尺寸、同层、同相对位置、同文案/皮肤）
        # → 不重复铺一份，打 itemRef 由 build_lh 解析成该 item 预制体实例（概率公示 topAwardBox = FashionGalaProbItem）；
        # 结构差一点的（文案不同 / 少一层 / 尺寸不同）不共用
        import ts_build

        def cell(name, x, y, rate="25%", extra=None):
            kids = [
                {"type": "Image", "props": {"name": "img_mp_huang", "x": 0, "y": 0, "width": 102, "height": 103, "skin": "atlas/common/img_mp_huang.png"}},
                {"type": "Image", "props": {"name": "imgIcon", "x": 5, "y": 0, "width": 102, "height": 103, "skin": "atlas/common/i120441.png"}},
                {"type": "Label", "props": {"name": "txtRate", "x": 50, "y": 116.5, "width": 40, "height": 17, "text": rate, "fontSize": 22, "color": "#464b57"}},
            ]
            if extra:
                kids.append(extra)
            return {"type": "Box", "props": {"name": name, "x": x, "y": y, "width": 102, "height": 125}, "children": kids}

        tpl = cell("itemRender", 0, 0)
        nodes = [
            {"type": "Image", "props": {"name": "img_bg", "x": 0, "y": 0, "width": 720, "height": 1280}},
            {"type": "List", "props": {"name": "normalRewardList", "x": 114, "y": 503, "width": 492, "height": 269,
                                       "repeatX": 4, "repeatY": 2, "spaceX": 28, "spaceY": 19, "scrollType": 2},
             "children": [tpl]},
            # ① 命中：与 itemRender 完全一致（只是名字叫 topAwardBox、位置不同）
            cell("topAwardBox", 309, 306),
            # ② 反例：概率文案不同（"30%"）→ 不共用
            cell("otherRateBox", 100, 306, rate="30%"),
            # ③ 反例：多一层角标 → 不共用
            cell("badgeBox", 200, 306, extra={"type": "Image", "props": {"name": "imgTag", "x": 70, "y": -6, "width": 40, "height": 40, "skin": "atlas/common/img_tag.png"}}),
            # ④ 反例：尺寸不同 → 不共用
            {"type": "Box", "props": {"name": "bigBox", "x": 300, "y": 700, "width": 120, "height": 125}, "children": [
                {"type": "Image", "props": {"name": "img_mp_huang", "x": 0, "y": 0, "width": 120, "height": 125, "skin": "atlas/common/img_mp_huang.png"}}]},
            # ⑤ 嵌套在容器里的同构 Box 也命中
            {"type": "Box", "props": {"name": "wrapBox", "x": 50, "y": 800, "width": 300, "height": 200}, "children": [cell("innerAwardBox", 20, 30)]},
        ]
        stats = {"prefab": [], "decisions": []}
        out = ts_build.reuse_item_templates(nodes, stats, None)
        by = {n["props"]["name"]: n for n in out}
        # 模板自身 / 它的 List 没被动过：模板 Box 被起名 UnitItem（v1.6.21：由 _itemName 交给 build_lh 落盘命名）
        tpl_out = by["normalRewardList"]["children"][0]
        self.assertEqual((tpl_out["type"], tpl_out["props"]["name"], tpl_out.get("_itemName")), ("Box", "itemRender", "UnitItem"))
        h = by["topAwardBox"]
        self.assertEqual((h["type"], h["_itemAlias"]), ("Prefab", "UnitItem"))
        self.assertEqual(h["props"], {"name": "topAwardBox", "x": 309, "y": 306, "width": 102, "height": 125})
        self.assertEqual([c["props"]["name"] for c in by["wrapBox"]["children"]], ["innerAwardBox"])
        inner = by["wrapBox"]["children"][0]
        self.assertEqual((inner["type"], inner["_itemAlias"], inner["props"]["x"], inner["props"]["y"]), ("Prefab", "UnitItem", 20, 30))  # 相对容器坐标原样保留
        self.assertEqual((by["otherRateBox"]["type"], len(by["otherRateBox"]["children"])), ("Box", 3))
        self.assertEqual((by["badgeBox"]["type"], len(by["badgeBox"]["children"])), ("Box", 4))
        self.assertEqual((by["bigBox"]["type"], len(by["bigBox"]["children"])), ("Box", 1))
        self.assertEqual(sum(1 for s in stats["prefab"] if "共用 item 预制体" in s), 2, stats["prefab"])
        self.assertTrue(any(d["rule"] == "item_reuse(结构一致)" and d["node"] == "topAwardBox" and d["prefab"] == "UnitItem.lh"
                            for d in stats["decisions"]))

    def test_reuse_item_template_across_screens(self):
        # v1.6.21：同结构的 item 模板跨屏也可共用——先登记者为准（A 屏建 XxxItem.lh），
        # B 屏同构的 List 模板标 _alias（不建重复 .lh，itemTemplate 指向 A 屏那份）、B 屏同构的散放 Box 标 _itemAlias；
        # 同屏两个同构 List 也只留第一份；结构不同的模板照常自己命名（Item2 / 别的名字）
        import ts_build

        def cell(name, x=0, y=0, rate="25%"):
            return {"type": "Box", "props": {"name": name, "x": x, "y": y, "width": 102, "height": 125}, "children": [
                {"type": "Image", "props": {"name": "img_mp_huang", "x": 0, "y": 0, "width": 102, "height": 103, "skin": "atlas/common/img_mp_huang.png"}},
                {"type": "Image", "props": {"name": "imgIcon", "x": 5, "y": 0, "width": 102, "height": 103, "skin": "atlas/common/i120441.png"}},
                {"type": "Label", "props": {"name": "txtRate", "x": 50, "y": 116.5, "width": 40, "height": 17, "text": rate, "fontSize": 22, "color": "#464b57"}},
            ]}

        def lst(name, tpl):
            return {"type": "List", "props": {"name": name, "x": 100, "y": 400, "width": 492, "height": 269,
                                              "repeatX": 4, "repeatY": 2, "spaceX": 28, "spaceY": 19},
                    "children": [tpl]}

        def unit(fn, kids):
            return {"file": fn, "tree": {"type": "Box", "props": {"name": "Root", "x": 0, "y": 0, "width": 720, "height": 1280}, "children": kids}}

        a = unit("FashionGalaProbView.lh", [lst("normalRewardList", cell("itemRender")),
                                            lst("normalRewardList2", cell("itemRender"))])         # 同屏第二个同构 List
        b = unit("FashionGalaGiftView.lh", [lst("giftList", cell("itemRender")),                    # 跨屏同构 List
                                            cell("topBox", 300, 200),                               # 跨屏同构散放 Box
                                            {"type": "Box", "props": {"name": "otherBox", "x": 10, "y": 900, "width": 90, "height": 90}, "children": [
                                                {"type": "Image", "props": {"name": "img", "x": 0, "y": 0, "width": 90, "height": 90, "skin": "atlas/common/x.png"}}]}])
        c = unit("FashionGalaAwardView.lh", [lst("awardList", cell("itemRender", rate="30%")),    # 文案不同 → 另起模板
                                             lst("awardList2", {"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0, "width": 200, "height": 80}, "children": [
                                                 {"type": "Label", "props": {"name": "txt", "x": 100, "y": 40, "width": 180, "height": 30, "text": "行", "fontSize": 24}}]})])
        units = [a, b, c]
        sts = [{"prefab": [], "decisions": []} for _ in units]
        ts_build.plan_item_reuse(units, sts)

        ta = a["tree"]["children"][0]["children"][0]
        ta2 = a["tree"]["children"][1]["children"][0]
        tb = b["tree"]["children"][0]["children"][0]
        tc = c["tree"]["children"][0]["children"][0]
        tc2 = c["tree"]["children"][1]["children"][0]
        # A 屏：第一份模板登记命名 FashionGalaProbItem；同屏第二个同构 List 直接 _alias，不再起 Item2
        self.assertEqual((ta.get("_itemName"), ta.get("_alias")), ("FashionGalaProbItem", None))
        self.assertEqual((ta2.get("_itemName"), ta2.get("_alias")), (None, "FashionGalaProbItem"))
        # B 屏：同构 List 模板 _alias（不建重复 lh）；同构散放 Box → _itemAlias；不同结构的 Box 原样保留
        self.assertEqual((tb.get("_itemName"), tb.get("_alias")), (None, "FashionGalaProbItem"))
        top = b["tree"]["children"][1]
        self.assertEqual((top["type"], top["_itemAlias"], top["props"]["width"], top["props"]["height"]), ("Prefab", "FashionGalaProbItem", 102, 125))
        self.assertEqual(b["tree"]["children"][2]["type"], "Box")
        self.assertNotIn("_itemAlias", b["tree"]["children"][2])
        # C 屏：文案不同 → 自己的第一份模板；另一个形状不同的 List → 第二份 Item2
        self.assertEqual((tc.get("_itemName"), tc.get("_alias")), ("FashionGalaAwardItem", None))
        self.assertEqual((tc2.get("_itemName"), tc2.get("_alias")), ("FashionGalaAwardItem2", None))
        # 记账：A 一条（同屏第二个 List 共用模板）；B 两条（模板共用 + 散放 Box 共用）；C 无
        self.assertEqual(len(sts[0]["prefab"]), 1, sts[0]["prefab"])
        self.assertEqual([d["rule"] for d in sts[0]["decisions"]], ["item_alias(共用 item 模板)"])
        self.assertEqual(len(sts[1]["prefab"]), 2, sts[1]["prefab"])
        rules_b = [d["rule"] for d in sts[1]["decisions"]]
        self.assertEqual(rules_b.count("item_alias(共用 item 模板)"), 1, rules_b)
        self.assertEqual(rules_b.count("item_reuse(结构一致)"), 1, rules_b)
        self.assertEqual(sts[2]["prefab"], [])
        self.assertTrue(any(d["node"] == "giftList" and d["prefab"] == "FashionGalaProbItem.lh" for d in sts[1]["decisions"]))

    def test_list_item_render_no_default_reddot(self):
        # 列表模板默认不挂 Reddot.ts（项目事实：Reddot 挂在具体按钮/图标上，不在 itemRender 模板根上）
        self._atlas_img("img_rowitem.png", (300, 80))
        nodes = [{"name": "行%d" % i, "type": "container", "x": 50, "y": 100 + i * 90, "width": 300, "height": 80,
                  "visible": True, "children": [{"name": "img_rowitem", "type": "unknown", "x": 50, "y": 100 + i * 90,
                                                 "width": 300, "height": 80, "visible": True}]} for i in (1, 2, 3)]
        self._write_raw(nodes)
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace"))
        lp = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"][0]
        self.assertEqual(lp["type"], "List")
        self.assertNotIn("_comp", lp["children"][0]["props"])

    def test_cost_icon_text_prefab(self):
        # 小图标 + 紧挨着的数量文本 → CostIconText 预制体（icon + decLb，文本填进 decLb override）
        uc = "c3e3c0e2-1111-4111-8111-111111111111"
        pf = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Box", "width": 120, "height": 40, "_$child": [
            {"_$id": "g4av71p4", "_$type": "Image", "name": "icon", "width": 102, "height": 102, "scaleX": 0.4, "scaleY": 0.4},
            {"_$id": "xs9cwqka", "_$type": "Label", "name": "decLb", "x": 40, "y": 8, "width": 56, "height": 28,
             "text": "Label", "fontSize": 24, "color": "#FFFFFF"}]}
        self._mk_lh("pages/common/CostIconText.lh", uc, pf)
        self._write_raw([
            {"name": "金币 拷贝", "type": "unknown", "x": 289, "y": 1039, "width": 42, "height": 43, "visible": True},
            {"name": "10万/54万", "type": "text", "x": 333, "y": 1051, "width": 98, "height": 19, "visible": True,
             "textStyle": {"text": "10万/54万", "size": 22, "color": "#069549"}},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        c = kids[0]
        self.assertEqual((c["type"], c["prefab"], c["props"]["name"], c["props"]["x"], c["props"]["y"]),
                         ("Prefab", uc, "costItem", 289, 1040.5))
        self.assertEqual(c["overrides"], [{"_$override": "xs9cwqka", "text": "10万/54万", "fontSize": 22, "color": "#069549"}])

    def test_container_bounds_from_children_and_off_artboard_dropped(self):
        # ① Sketch 编组 bounds 被写成整块画板（5198x2584）时，容器尺寸/原点取子节点包围盒，不生成巨 Box；
        # ② 与画板矩形完全无交集的顶层编组（其它屏的弹窗被塞进本画板图层树）直接丢弃
        self._atlas_img("img_com_kls.png", (100, 100))
        self._write_raw([
            {"name": "bigGroup", "type": "container", "x": -2206, "y": -1304, "width": 5198, "height": 2584, "visible": True, "children": [
                {"name": "img_com_kls", "type": "unknown", "x": 100, "y": 200, "width": 300, "height": 100, "visible": True},
                {"name": "img_com_kls", "type": "unknown", "x": 120, "y": 360, "width": 300, "height": 100, "visible": True}]},
            {"name": "别屏弹窗", "type": "container", "x": -2206, "y": -1304, "width": 720, "height": 1280, "visible": True, "children": [
                {"name": "img_com_kls", "type": "unknown", "x": -1500, "y": -1200, "width": 300, "height": 100, "visible": True}]},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        # v1.6.13：bigGroup 变成贴在 (100,200) 320x260 的纯 Box 外壳（无底色/皮肤）→ Root 唯一子 Box 拆壳，两个孩子提级到 Root
        self.assertEqual(sorted((k["props"]["name"], k["props"]["x"], k["props"]["y"]) for k in kids),
                         [("img_com_kls", 120, 360), ("img_com_kls_2", 100, 200)])
        self.assertEqual([(k["props"]["width"], k["props"]["height"]) for k in kids], [(300, 100), (300, 100)])
        self.assertIn("画板外残留", out)
        self.assertIn("外壳拆掉", open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read())

    def test_tidy_collapse_single_child_pure_box(self):
        # v1.6.13 层级整理（只动结构、不改名）：纯 Box 组只有一个孩子 → 不单独成组（孩子提级、保持绝对位置）；
        # decisions.md 记账「单孩子组塌缩」
        self._atlas_img("img_com_kls.png", (100, 100))
        self._write_raw([
            {"name": "外壳", "type": "container", "x": 50, "y": 60, "width": 200, "height": 150, "visible": True, "children": [
                {"name": "img_com_kls", "type": "unknown", "x": 10, "y": 20, "width": 100, "height": 100, "visible": True}]},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        k = kids[0]
        self.assertEqual((k["type"], k["props"]["name"]), ("Image", "img_com_kls"))   # 组 `box` 不再单独成层
        self.assertEqual((k["props"]["x"], k["props"]["y"]), (10, 20))                # 塌缩后绝对位置不变
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("单孩子组塌缩", dec)
        self.assertIn("层级整理", dec)

    def test_junk_names_flagged_not_guessed(self):
        # v1.6.13：脚本不再按文案/皮肤猜语义名（txt_rank/txt_attrValue/box_color 那种满屏同构的「假可读」）；
        # 占位名原样保留，只在 decisions.md「待语义命名」登记（路径 + 类型 + 文案/切图线索），由模型写 regroup_plan.json 改语义名
        self._atlas_img("img_com_kls.png", (300, 200))
        self._write_raw([
            {"name": "img_com_kls", "type": "unknown", "x": 100, "y": 100, "width": 300, "height": 200, "visible": True},
            {"name": "txt", "type": "text", "x": 160, "y": 120, "width": 80, "height": 24, "visible": True,
             "textStyle": {"text": "排名", "size": 22, "color": "#333333"}},
            {"name": "grp_273", "type": "container", "x": 100, "y": 400, "width": 300, "height": 120, "visible": True, "children": [
                {"name": "txt", "type": "text", "x": 120, "y": 430, "width": 200, "height": 24, "visible": True,
                 "textStyle": {"text": "剩余可选总次数：123次", "size": 22, "color": "#333333"}},
                {"name": "img_com_kls", "type": "unknown", "x": 300, "y": 430, "width": 60, "height": 60, "visible": True}]},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        got = []

        def walk(n):
            got.append(n["props"]["name"])
            for c in n.get("children") or []:
                walk(c)

        for k in specs[0]["tree"]["children"]:
            walk(k)
        self.assertIn("grp_273", got)                    # 占位名不再被脚本「猜」成 box_xxx
        self.assertIn("txt", got)                        # 也不再按文案变成 txt_rank / txt_remainCount 之类
        for guessed in ("txt_rank", "txt_remainCount", "txt_count", "txt_tip", "box_color", "box_cnt", "box_num"):
            self.assertNotIn(guessed, got)
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("待语义命名", dec)
        self.assertIn("grp_273", dec)
        self.assertIn("排名", dec)                        # 登记占位名时附带文案线索，便于模型命名
        self.assertNotIn("命名可读化", dec)

    def test_render_prefab_anchor_uses_root_size_when_instance_has_no_width(self):
        # 人类 Button1 写法：实例只有 x/y/anchor 0.5、不写 width/height；渲染按 prefab 根尺寸算锚点偏移
        import render_check as RC
        assets = os.path.join(self.proj, "assets")
        self._atlas_img("img_red.png", (40, 40), (255, 0, 0, 255))
        u = "77777777-1111-2222-3333-444444444444"
        pf = {"_$ver": 1, "_$id": "pfr", "_$type": "Box", "name": "Box", "width": 200, "height": 73, "_$child": [
            {"_$id": "c1", "_$type": "Image", "name": "sq", "x": 100, "y": 36.5, "width": 40, "height": 40,
             "anchorX": 0.5, "anchorY": 0.5, "skin": "atlas/common/img_red.png", "useSourceSize": True, "color": "#ffffff"}]}
        self._mk_lh("pages/common/TestBtn.lh", u, pf)
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "ins", "_$prefab": u, "name": "btn", "x": 360, "y": 100, "anchorX": 1, "anchorY": 0, "visible": True}]}
        im, _, _ = RC.render_lh(lh, assets)
        # 左上角 = 360 - 200 = 160；子节点中心 = (160+100, 100+36.5) → 红色方块中心 ≈ (260, 136)
        red_at_expected = sum(1 for px in im.crop((250, 126, 270, 146)).getdata() if px[0] > 200 and px[1] < 60)
        red_shifted = sum(1 for px in im.crop((450, 126, 470, 146)).getdata() if px[0] > 200 and px[1] < 60)
        self.assertGreater(red_at_expected, 50)
        self.assertEqual(red_shifted, 0)

    def test_same_name_mixed_size_containers_not_grouped(self):
        # 同名归并（组 288 单格 104x107 vs 组 11 整块双格 233x103）尺寸不一致不能并成 gridList（否则灰槽被吞）
        self._atlas_img("img_com_kls.png", (200, 200))
        nodes = []
        for i, (nm, x, y, w, h) in enumerate((("组 288", 253, 383, 104, 107), ("组 11", 384, 387, 233, 103),
                                              ("组 11 拷贝", 384, 507, 233, 103), ("组 11 拷贝 2", 122, 507, 233, 103))):
            # 子层铺满容器四角（贴近真实 raw：container 子层是绝坐标、包围盒≈容器自身矩形）
            kids = [{"name": "img_com_kls", "type": "unknown", "x": x + (w - 20) * (k % 2), "y": y + (h - 20) * (k // 2),
                     "width": 20, "height": 20, "visible": True} for k in range(4)]
            nodes.append({"name": nm, "type": "container", "x": x, "y": y, "width": w, "height": h, "visible": True, "children": kids})
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual([k["type"] for k in kids], ["Box"] * 4, out + json.dumps(kids, ensure_ascii=False)[:600])
        self.assertIn("list=0", out)

    def test_multi_artboard_name_rejected(self):
        raw = dict(self.raw)
        raw["artboards"] = [self.raw["artboards"][0], dict(self.raw["artboards"][0], name="第二屏")]
        raw["nodes"] = {"主界面": self.raw["nodes"]["主界面"], "第二屏": self.raw["nodes"]["主界面"]}
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = self._run()
        self.assertEqual(r.returncode, 2)
        self.assertIn("--names", r.stdout.decode("utf-8", "replace"))
        self.assertFalse(os.path.exists(os.path.join(self.work, "specs.json")))


    def test_pixel_layer_stretches_to_design_size(self):
        # v1.6.5 定案：图片优先拉伸到设计稿尺寸（pixel:true 的 raw bbox 也不再被 preview 像素裁决改成自然尺寸）；
        # 拉伸会变形时才按九宫格（grid_db / .meta sizeGrid）处理。这里 160x200 设计盒 + 160x100 切图 → 保持 160x200。
        from PIL import Image, ImageDraw
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        tex = Image.new("RGBA", (160, 100), (20, 40, 90, 255))
        dr = ImageDraw.Draw(tex)
        for i in range(0, 160, 20):
            dr.rectangle([i, 0, i + 9, 99], fill=(250, 120 + i // 4, 30, 255))
        tex.save(os.path.join(d, "px_tex.png"))
        prev = Image.new("RGB", (720, 1280), (255, 255, 255))
        prev.paste(Image.open(os.path.join(d, "px_tex.png")).convert("RGB"), (100, 1180))
        prev.save(os.path.join(self.work, "preview.png"))
        self._write_raw([{"name": "px_tex", "type": "unknown", "x": 100, "y": 1080, "width": 160, "height": 200,
                          "visible": True, "pixel": True}])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertNotIn("pxfit=1", out)
        idx = _index(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        p = idx["px_tex"]["props"]
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (100, 1080, 160, 200))

    def test_label_linebreak_and_leading(self):
        # 文本两条规则：① 设计稿显式换行 → 硬换行（不 wordWrap）+ fitContent=yes；② 无换行但框高 > 字号×1.75 → wordWrap + fitContent=height
        # leading 引擎语义 = 额外行间距（行推进 = 字号 + leading），设计稿 leading 是行距 → 换算 leading-round(fs)，≤0 不写
        def lab(nm, w, h, txt, size, leading=None, align=None):
            ts = {"text": txt, "size": size, "color": "#436797"}
            if leading is not None:
                ts["leading"] = leading
            if align:
                ts["align"] = align
            return {"name": nm, "type": "text", "x": 100, "y": 100, "width": w, "height": h, "visible": True, "textStyle": ts}
        self._write_raw([
            lab("a", 69, 51, "20-10\r解锁", 26, leading=28, align="center"),
            lab("b", 400, 90, "一段没有换行符但文本框很高的说明文字", 22, leading=30, align="left"),
            lab("c", 20, 79, "首\n通\n奖\n励", 20, leading=20, align="left"),
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)

        def labels(n, acc):
            if isinstance(n, dict):
                if n.get("type") == "Label":
                    acc.append(n["props"])
                for c in n.get("children") or []:
                    labels(c, acc)
            return acc
        ps = {p["text"]: p for p in labels(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"], [])}
        a = ps["20-10\n解锁"]
        self.assertNotIn("wordWrap", a)
        self.assertEqual(a["fitContent"], "yes")
        self.assertEqual(a["leading"], 2)                  # 28 - 26
        self.assertEqual(a["align"], "center")
        b = [p for t, p in ps.items() if t.startswith("一段没有")][0]
        self.assertTrue(b.get("wordWrap"))
        self.assertEqual(b["fitContent"], "height")
        self.assertEqual(b["leading"], 8)                  # 30 - 22
        c = ps["首\n通\n奖\n励"]
        self.assertNotIn("wordWrap", c)
        self.assertEqual(c["fitContent"], "yes")
        self.assertNotIn("leading", c)                     # 20 - 20 = 0 不写
        self.assertEqual(c["align"], "left")

    def test_auto_group_cells_and_tray_split(self):
        # 视觉上在一起的层自动收进 Box：散层格（槽底图+文字+角标）→ 一个组；相邻两格被设计稿编成一个托盘容器(组 11 233x103)
        # → 拆成 2 个独立格组（每格 = 槽底图+文字），顶层只剩自动分组的 Box
        self._atlas_img("img_slot.png", (102, 103))
        self._atlas_img("img_lock.png", (102, 103))
        self._atlas_img("img_badge.png", (24, 24))
        # raw 是「上层在前」：角标在上、槽底图在最下
        nodes = [
            _rnode(_text("3", 208, 387, 10, 16, "3", 18, {"r": 255, "g": 255, "b": 255})),
            {"name": "img_badge", "type": "unknown", "x": 201, "y": 383, "width": 24, "height": 24, "visible": True},
            _rnode(_text("暴击率", 134, 425, 77, 26, "暴击率", 24, {"r": 255, "g": 255, "b": 255})),
            {"name": "img_slot", "type": "unknown", "x": 122, "y": 387, "width": 102, "height": 103, "visible": True},
        ]
        for gx, gy, nm in ((384, 387, "组 11"), (122, 507, "组 11 拷贝")):
            nodes.append({"name": nm, "type": "container", "x": gx, "y": gy, "width": 233, "height": 103, "visible": True, "children": [
                _rnode(_text("20-10 解锁 拷贝", gx + 147, gy + 26, 69, 51, "20-10\n解锁", 22, {"r": 43, "g": 85, "b": 151})),
                {"name": "img_lock", "type": "unknown", "x": gx + 131, "y": gy, "width": 102, "height": 103, "visible": True},
                _rnode(_text("20-10 解锁", gx + 16, gy + 26, 69, 51, "20-10\n解锁", 22, {"r": 43, "g": 85, "b": 151})),
                {"name": "img_lock", "type": "unknown", "x": gx, "y": gy, "width": 102, "height": 103, "visible": True},
            ]})
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 5, out + json.dumps([k["props"]["name"] for k in kids]))
        self.assertTrue(all(k["type"] == "Box" and k["props"]["name"].startswith("grp_") for k in kids), [k["props"]["name"] for k in kids])
        self.assertFalse(any(k["props"]["name"] in ("box_11", "box_11_2") for k in kids))
        cell = [k for k in kids if any(c["props"]["name"] == "img_slot" for c in k["children"])][0]
        # 槽底图 + 文字 + 角标组（角标组 = img_badge + 数字 3）
        self.assertIn("img_slot", [c["props"]["name"] for c in cell["children"]])
        self.assertTrue(any(c["type"] == "Label" for c in cell["children"]))
        badge = [c for c in cell["children"] if c["type"] == "Box"][0]
        self.assertEqual([c["props"]["name"] for c in badge["children"]], ["img_badge", "txt_3"])
        # 实际成形的自动组 = 5 个格组 + 1 个嵌套角标组；stdout 的 group= 是统计口径（含被拆解/塌缩的中间壳）
        ngrp = 0
        stack = list(kids)
        while stack:
            n = stack.pop()
            if n["type"] == "Box" and n["props"]["name"].startswith("grp_"):
                ngrp += 1
            stack.extend(n.get("children") or [])
        self.assertEqual(ngrp, 6)
        self.assertRegex(out, r"group=\d+")

    def test_regroup_apply_plan(self):
        # 模型按视觉重新分组：group(合并松散兄弟成 Box) / rename / ungroup / to_list(同规格规则排列 → List + itemRender)
        specs = [{"index": 1, "file": "DemoView.lh", "tree": {"type": "Box", "props": {"name": "Root", "x": 0, "y": 0, "width": 720, "height": 1280}, "children": [
            {"type": "Image", "props": {"name": "slotA", "x": 10, "y": 10, "width": 100, "height": 100, "skin": "atlas/common/a.png"}},
            {"type": "Label", "props": {"name": "txtA", "x": 60, "y": 60, "width": 40, "height": 20, "anchorX": 0.5, "anchorY": 0.5, "text": "A"}},
            {"type": "Box", "props": {"name": "wrap", "x": 200, "y": 100, "width": 100, "height": 100},
             "children": [{"type": "Image", "props": {"name": "k", "x": 0, "y": 0, "width": 100, "height": 100}}]},
            {"type": "Box", "props": {"name": "c1", "x": 10, "y": 300, "width": 102, "height": 103}, "children": [{"type": "Label", "props": {"name": "t1", "x": 50, "y": 50, "width": 20, "height": 20}}]},
            {"type": "Box", "props": {"name": "c2", "x": 120, "y": 300, "width": 102, "height": 103}, "children": [{"type": "Label", "props": {"name": "t2", "x": 50, "y": 50, "width": 20, "height": 20}}]},
        ]}}]
        sp = os.path.join(self.work, "regroup_specs.json")
        pl = os.path.join(self.work, "plan.json")
        json.dump(specs, open(sp, "w", encoding="utf-8"), ensure_ascii=False)
        json.dump({"views": [{"file": "DemoView.lh", "ops": [
            {"op": "group", "name": "grpA", "members": ["slotA", "txtA"]},
            {"op": "rename", "target": "grpA", "name": "cellA"},
            {"op": "ungroup", "target": "wrap"},
            {"op": "to_list", "name": "rowList", "members": ["c1", "c2"]},
        ]}]}, open(pl, "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "regroup.py"), "apply", "--specs", sp, "--plan", pl],
                           capture_output=True)
        out = (r.stdout + r.stderr).decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(sp, encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual([k["props"]["name"] for k in kids], ["cellA", "k", "rowList"], out)
        cell = kids[0]
        self.assertEqual((cell["type"], cell["props"]["x"], cell["props"]["y"], cell["props"]["width"], cell["props"]["height"]), ("Box", 10, 10, 100, 100))
        self.assertEqual([c["props"]["name"] for c in cell["children"]], ["slotA", "txtA"])
        self.assertEqual(kids[1]["props"]["x"], 200)           # ungroup: wrap 的孩子提级并叠上 wrap 坐标
        lp = kids[2]
        self.assertEqual((lp["type"], lp["props"]["repeatX"], lp["props"]["repeatY"], lp["props"]["spaceX"], lp["props"]["width"]), ("List", 2, 1, 8, 212))
        self.assertEqual(lp["children"][0]["props"]["name"], "itemRender")
        self.assertEqual(lp["props"]["_comp"][0]["_$type"], "8880cee8-37d5-453a-97d6-63294b3faec4")

    # ---------------- v1.5.2：preview 裁切兜底(--cover-missing) / 溢出告警口径 / 画板名映射 ----------------
    def test_cover_missing_crops_preview_placeholder(self):
        # --cover-missing：atlas 和素材目录都没有的位图（整屏拼合图 / PSD 像素层）从整板 preview 裁出当占位图，
        # 记入 missing.json(covered) 与 decisions.md；不给开关时行为不变（仍跳过）
        from PIL import Image
        prev = Image.new("RGB", (720, 1280), (10, 200, 30))
        prev.paste((250, 0, 0), (0, 100, 720, 300))
        prev.save(os.path.join(self.work, "preview.png"))
        self._write_raw([{"name": "激活战令", "type": "unknown", "x": 0, "y": 0, "width": 720, "height": 1280,
                          "visible": True, "pixel": True}])
        r = self._run("--cover-missing", "--found-dir", "atlas/demo")
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("cover=1", out)
        tree = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]
        imgs = []

        def walk(n):
            if isinstance(n, dict):
                if n.get("type") == "Image":
                    imgs.append(n["props"])
                for c in n.get("children") or []:
                    walk(c)
        walk(tree)
        self.assertEqual(len(imgs), 1, out)
        p = imgs[0]
        self.assertRegex(p["skin"], r"^atlas/demo/_pv/_pv_.*_720x1280_[0-9a-f]{8}\.png$")
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (0, 0, 720, 1280))
        im = Image.open(os.path.join(self.proj, "assets", p["skin"].replace("/", os.sep))).convert("RGB")
        self.assertEqual(im.size, (720, 1280))
        self.assertEqual(im.getpixel((360, 50)), (10, 200, 30))
        self.assertEqual(im.getpixel((360, 200)), (250, 0, 0))
        miss = json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))
        self.assertEqual([m.get("covered") for m in miss], [p["skin"]])
        md = open(os.path.join(self.work, "specs.missing.md"), encoding="utf-8").read()
        self.assertIn("已用 preview 裁切兜底", md)
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("preview 裁切占位", dec)
        # 不给 --cover-missing（同一个 found-dir）：照旧跳过、不生成 Image，并把上次的占位图清掉
        r2 = self._run("--found-dir", "atlas/demo")
        out2 = r2.stdout.decode("utf-8", "replace")
        self.assertEqual(r2.returncode, 0, out2)
        self.assertIn("cover=0", out2)
        self.assertIn("清理上次 --cover-missing", out2)
        png = os.path.join(self.proj, "assets", p["skin"].replace("/", os.sep))
        self.assertFalse(os.path.exists(png))                       # 不带开关重跑：占位图自动清掉，不留进工程 atlas
        self.assertFalse(os.path.exists(os.path.dirname(png)))
        imgs2 = []

        def walk2(n):
            if isinstance(n, dict):
                if n.get("type") == "Image":
                    imgs2.append(n["props"])
                for c in n.get("children") or []:
                    walk2(c)
        walk2(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        self.assertEqual(imgs2, [])

    def test_parse_names_exact_key_and_duplicate_view_names(self):
        # 画板名带尾空格、且与另一个画板去空格后同名：两个映射都要生效（先原名精确命中）
        arts = [{"name": "官职晋升 "}, {"name": "官职晋升"}]
        m = to_specs.parse_names("官职晋升 =OfficesPromoteLockView,官职晋升=OfficesPromoteView")
        self.assertEqual(to_specs.resolve_view_names(arts, None, m, None),
                         ["OfficesPromoteLockView", "OfficesPromoteView"])
        # 同一 View 名映射给两个画板 → 后者自动 _2，不互相覆盖
        m2 = to_specs.parse_names("甲=SameView,乙=SameView")
        self.assertEqual(to_specs.resolve_view_names([{"name": "甲"}, {"name": "乙"}], None, m2, None),
                         ["SameView", "SameView_2"])

    def test_render_overflow_ignores_fitcontent_and_prefab_defaults(self):
        # label_overflow 只统计设计稿里固定尺寸的文本：fitContent=yes 引擎自适应宽高出不了框；
        # prefab 内部默认占位文案（运行时由代码填）不算设计稿的溢出
        import render_check as RC
        u = "abc12345-1111-4111-8111-111111111111"
        self._mk_lh("pages/common/TinyPrefab.lh", u, {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "TinyPrefab",
            "width": 100, "height": 40, "_$child": [
                {"_$id": "lb", "_$type": "Label", "name": "titleLb", "x": 5, "y": 5, "width": 30, "height": 20,
                 "text": "很长很长的占位文案", "fontSize": 20, "color": "#ffffff", "fitContent": "none"}]})
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "a", "_$type": "Label", "name": "auto", "x": 50, "y": 50, "width": 40, "height": 24,
             "text": "自适应宽度的长文本", "fontSize": 24, "color": "#ffffff", "fitContent": "yes"},
            {"_$id": "b", "_$type": "Label", "name": "fixed", "x": 50, "y": 80, "width": 40, "height": 24,
             "text": "固定框放不下的长文本", "fontSize": 24, "color": "#ffffff"},
            {"_$id": "p", "_$type": "Prefab", "_$prefab": u, "name": "p", "x": 10, "y": 100, "width": 100, "height": 40}]}
        im, stat, missing = RC.render_lh(lh, os.path.join(self.proj, "assets"))
        self.assertEqual(stat["prefab"], 1)
        self.assertEqual(stat["label_overflow"], 1)   # 只有 fixed

    # ---------------- v1.5.3：单行 List 合成网格 List ----------------
    def _cell(self, x, y, i=1, y_of=None):
        yy = y if y_of is None else y_of
        return {"name": "道具%02d" % i, "type": "container", "x": x, "y": yy, "width": 102, "height": 103, "visible": True,
                "children": [{"name": "i10%d" % i, "type": "unknown", "x": x + 10, "y": yy + 7, "width": 83, "height": 86, "visible": True},
                             {"name": "99", "type": "text", "x": x + 72, "y": yy + 79, "width": 23, "height": 15, "visible": True,
                              "textStyle": {"text": "99", "size": 20, "color": "#ffffff"}}]}

    def test_single_row_lists_merge_into_grid(self):
        # 激活战令：一个奖励面板(432×213)里两行 4 格——第一行 4 格散在面板里，第二行 4 格被设计稿编在「组 11217」(432×71) 里。
        # 逐层识别会拆成 listAward(4×1) + 嵌套的 listAward_2(4×1)；auto_group 应把同规格单行 List 合成一个 4×2 网格：
        # repeatX=4、repeatY=2、spaceY=行距-格高(110-103=7)、height=213
        ui = "b81c5e01-1111-4111-8111-111111111111"
        self._mk_lh("pages/common/IconItem.lh", ui, {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Box", "width": 102, "height": 102, "_$child": []})
        xs = (156, 266, 376, 486)
        row2 = [self._cell(x, 0, i, y_of=513) for i, x in enumerate(xs)]
        panel = {"name": "jl", "type": "container", "x": 156, "y": 403, "width": 432, "height": 213, "visible": True,
                 "children": [self._cell(x, 0, i, y_of=403) for i, x in enumerate(xs)] + [
                     {"name": "组 11217", "type": "container", "x": 156, "y": 513, "width": 432, "height": 71, "visible": True, "children": row2}]}
        self._write_raw([panel])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        tree = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]
        lists = []

        def walk(n):
            if isinstance(n, dict):
                if n.get("type") == "List":
                    lists.append(n["props"])
                for c in n.get("children") or []:
                    walk(c)
        walk(tree)
        self.assertEqual(len(lists), 1, out + json.dumps(lists, ensure_ascii=False))
        p = lists[0]
        self.assertEqual((p["name"], p["repeatX"], p["repeatY"], p["spaceX"], p["spaceY"]), ("listAward", 4,2, 8, 7))
        self.assertEqual((p["width"], p["height"]), (432, 213))
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("单行 List 合成网格", dec)
        # 行间夹着别的兄弟（标题文字）时不合并：第二行下移到 y=550（行距 147），中间放一行字
        panel2 = {"name": "jl", "type": "container", "x": 156, "y": 403, "width": 432, "height": 250, "visible": True, "children": [
            {"name": "标题", "type": "text", "x": 170, "y": 510, "width": 90, "height": 26, "visible": True,
             "textStyle": {"text": "每周", "size": 24, "color": "#ffffff"}}] + [
            self._cell(x, 0, i, y_of=403) for i, x in enumerate(xs)] + [
            {"name": "组 11217", "type": "container", "x": 156, "y": 550, "width": 432, "height": 71, "visible": True,
             "children": [self._cell(x, 0, i, y_of=550) for i, x in enumerate(xs)]}]}
        self._write_raw([panel2])
        r2 = self._run()
        self.assertEqual(r2.returncode, 0, r2.stdout.decode("utf-8", "replace"))
        lists2 = []

        def walk2(n):
            if isinstance(n, dict):
                if n.get("type") == "List":
                    lists2.append(n["props"])
                for c in n.get("children") or []:
                    walk2(c)
        walk2(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        self.assertEqual(len(lists2), 2, json.dumps(lists2, ensure_ascii=False))
        self.assertTrue(all(p["repeatY"] == 1 for p in lists2))

    # ---------------- v1.5.4：占位图（_pv/）拦截 ----------------
    def test_placeholder_skins_flagged_by_render_and_build(self):
        # --cover-missing 的 preview 裁切占位图（assets/**/_pv/）不能混进交付：
        # render_check 统计 placeholder（交付验收应为 0）；build_lh 默认拒绝引用占位图的 specs（只做对照要显式 --allow-placeholder）
        import render_check as RC
        import build_lh as BL
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "demo", "_pv")
        os.makedirs(d, exist_ok=True)
        sk = "atlas/demo/_pv/_pv_x_40x30_00000000.png"
        Image.new("RGBA", (40, 30), (200, 10, 10, 255)).save(os.path.join(self.proj, "assets", sk.replace("/", os.sep)))
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280, "_$child": [
            {"_$id": "a", "_$type": "Image", "name": "img", "x": 10, "y": 10, "width": 40, "height": 30, "skin": sk}]}
        im, stat, missing = RC.render_lh(lh, os.path.join(self.proj, "assets"))
        self.assertEqual(stat["placeholder"], 1)
        specs = [{"file": "DemoView.lh", "tree": {"children": [{"type": "Image", "props": {"name": "img", "skin": sk}}]}},
                 {"file": "Ok.lh", "tree": {"children": [{"type": "Image", "props": {"name": "img2", "skin": "atlas/common/img_com_kls.png"}}]}}]
        self.assertEqual(BL._pv_refs(specs), [("DemoView.lh", "img", sk)])
        self.assertEqual(BL._pv_refs(specs[1:]), [])

    # ---------------- v1.5.5：素材搜索同名但尺寸/比例悬殊 → 拒绝（防误配） ----------------
    def test_asset_search_rejects_mismatched_size(self):
        # 真实案例：720×1279 背景层「聊天」→ 素材库同名 聊天.jpg 实为 4568×2591 聊天界面拼图，比例 1.76 vs 0.56
        # 守卫：同尺寸 ±20% / 等比放大 1.4~4.5 / btn_ 宽≈节点宽且高=2/3/4 倍 才导入；否则记 rejected
        import to_specs as TS
        from PIL import Image
        art = os.path.join(self.tmp, "art2")
        os.makedirs(os.path.join(art, "效果图", "L_聊天"))
        os.makedirs(os.path.join(art, "切片库"))
        Image.new("RGB", (1600, 900), (20, 30, 40)).save(os.path.join(art, "效果图", "L_聊天", "聊天.jpg"))
        Image.new("RGBA", (120, 204), (9, 9, 9, 255)).save(os.path.join(art, "切片库", "btn_junx.png"))   # 宽=节点宽，高=2× → 竖排两态
        Image.new("RGBA", (400, 200), (1, 2, 3, 255)).save(os.path.join(art, "切片库", "img_2x.png"))     # @2x 等比
        Image.new("RGBA", (130, 47), (5, 5, 5, 255)).save(os.path.join(art, "切片库", "img_gz_js.png"))   # 同尺寸
        Image.new("RGBA", (260, 60), (5, 5, 5, 255)).save(os.path.join(art, "切片库", "btn_half.png"))    # 宽 2× → 拒绝
        raw = {
            "boardName": "demo", "boardWidth": 720, "boardHeight": 1280, "sliceScale": 2,
            "artboards": [{"name": "主界面", "left": 0, "top": 0, "width": 720, "height": 1280, "children": 5}],
            "nodes": {"主界面": [
                _rnode(_img("聊天", 0, 0, 720, 1279)),        # 同名但比例悬殊 -> 拒绝
                _rnode(_img("btn_junx", 10, 10, 120, 102)),   # btn_ 两态竖排 -> 通过
                _rnode(_img("img_2x", 10, 200, 200, 100)),    # 400x200 @2x -> 通过
                _rnode(_img("img_gz_js", 10, 400, 130, 47)),  # 同尺寸 -> 通过
                _rnode(_img("btn_half", 200, 10, 130, 60)),   # btn_ 但宽对不上 -> 拒绝
            ]},
        }
        json.dump(raw, open(os.path.join(self.work, "raw-tree.json"), "w", encoding="utf-8"), ensure_ascii=False)
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "to_specs.py"), "--raw", self.work, "--project", self.proj,
                            "--name", "DemoView", "--asset-search", art, "--found-dir", "atlas/Demo2", "--copy-found"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        by = {k["props"]["name"]: k for k in specs[0]["tree"]["children"]}
        for ok in ("img_2x", "img_gz_js"):
            self.assertEqual(by[ok]["type"], "Image", ok)
        self.assertEqual(by["btn_junx"]["type"], "Button")                    # btn_ 前缀 -> Button（skin=竖排两态图）
        for ok in ("btn_junx", "img_2x", "img_gz_js"):
            sk = by[ok]["props"].get("skin") or ""
            self.assertIn("atlas/Demo2/", sk, ok)
            self.assertTrue(os.path.exists(os.path.join(self.proj, "assets", sk.replace("/", os.sep))), ok)
        self.assertNotIn("聊天", by)
        self.assertNotIn("btn_half", by)
        self.assertFalse(os.path.exists(os.path.join(self.proj, "assets", "atlas", "Demo2", "聊天.jpg")))  # 拒绝的不拷贝
        miss = {x["name"]: x for x in json.load(open(os.path.join(self.work, "specs.missing.json"), encoding="utf-8"))}
        self.assertEqual(len(miss["聊天"]["rejected"]), 1)
        self.assertIn("聊天.jpg 1600x900", miss["聊天"]["rejected"][0])
        self.assertIn("btn_half.png 260x60", miss["btn_half"]["rejected"][0])
        md = open(os.path.join(self.work, "specs.missing.md"), encoding="utf-8").read()
        self.assertIn("已拒绝（疑似误配", md)
        self.assertIn("聊天.jpg 1600x900", md)
        self.assertIn("已拒绝", out)                                           # 控制台醒目提醒
        # 守卫函数单测：边界值
        ix = TS.SearchIndex([art])
        self.assertTrue(ix.fits(os.path.join(art, "切片库", "img_gz_js.png"), 130, 47))
        self.assertFalse(ix.fits(os.path.join(art, "效果图", "L_聊天", "聊天.jpg"), 720, 1279))
        self.assertTrue(ix.fits(os.path.join(art, "切片库", "btn_junx.png"), 120, 102, is_btn=True))
        self.assertFalse(ix.fits(os.path.join(art, "切片库", "btn_junx.png"), 120, 102, is_btn=False))
        self.assertFalse(ix.fits(os.path.join(art, "切片库", "btn_half.png"), 130, 60, is_btn=True))
        self.assertTrue(ix.fits(os.path.join(art, "切片库", "img_2x.png"), 200, 100))
        self.assertFalse(ix.fits(os.path.join(art, "切片库", "img_2x.png"), 40, 20))    # 放大 10 倍不认（只认 1.4~4.5 的 @2x/@3x/@4x 切片）

    # ---------------- v1.5.7：非 pixel 层 raw bbox 与素材宽高比不符 → 同样用 preview 实测校正 ----------------
    def test_ratio_mismatch_button_keeps_design_bbox(self):
        # v1.6.5 定案：宽高比与切图自然尺寸不符（如 btn_jdwg raw 154x131 / 素材 158x108）也按设计稿 bbox 出；
        # 会变形 → 交给九宫格（grid_db / .meta sizeGrid）。_size_mismatch/_is_multistate 仍保留给九宫格/多态判定用。
        import to_specs as TS
        from PIL import Image, ImageDraw
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        tex = Image.new("RGBA", (158, 108), (40, 60, 160, 255))
        dr = ImageDraw.Draw(tex)
        for i in range(0, 158, 20):
            dr.rectangle([i, 0, i + 9, 107], fill=(250, 150 + i // 4, 40, 255))
        dr.rectangle([0, 86, 157, 107], fill=(255, 255, 255, 255))
        tex.save(os.path.join(d, "btn_tabx.png"))
        prev = Image.new("RGB", (720, 1280), (255, 255, 255))
        prev.paste(Image.open(os.path.join(d, "btn_tabx.png")).convert("RGB"), (558, 1156))
        prev.save(os.path.join(self.work, "preview.png"))
        self._write_raw([{"name": "btn_tabx", "type": "unknown", "x": 558, "y": 1133, "width": 154, "height": 131, "visible": True}])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertNotIn("pxfit=1", out)
        idx = _index(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        p = idx["btn_tabx"]["props"]
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (558, 1133, 154, 131))
        self.assertEqual(idx["btn_tabx"]["type"], "Button")                   # btn_ 前缀 -> Button
        self.assertTrue(TS._size_mismatch((158, 108), 154, 131))
        self.assertFalse(TS._size_mismatch((158, 108), 154, 105))
        self.assertFalse(TS._size_mismatch((400, 200), 200, 100))
        self.assertFalse(TS._size_mismatch((120, 204), 120, 102))


    # ---------------- v1.5.9：时装设计稿暴露的三处 ----------------
    def test_multistate_tab_short_row_normalized(self):
        # 两态竖排页签切图 120x204，设计稿只露出 120x94~95（高被裁）→ 按官方规范成单态 120x102 底对齐；
        # 两条路径都覆盖（v1.6.17 合并原 test_vertical_tab_short_row_normalized + test_pixel_multistate_tab_not_natural_fitted）：
        #   ① 普通图片层 btn_djtub：露出上半暗态（未选），120x94；
        #   ② pixel:true 层 btn_wujsz（v1.6.10 时装「底部」页签）：露出下半亮态（选中），120x95。
        # 整图自然高 204 不是显示尺寸——不能被当成 120x204 的整图拉伸（页签会被顶出屏外）。
        from PIL import Image, ImageDraw
        d = os.path.join(self.proj, "assets", "atlas", "common")
        os.makedirs(d, exist_ok=True)
        im = Image.new("RGBA", (120, 204), (35, 45, 75, 255))               # 上半：暗态
        im.paste(Image.new("RGBA", (120, 102), (120, 150, 230, 255)), (0, 102))  # 下半：亮态
        ImageDraw.Draw(im).rectangle([0, 100, 119, 103], fill=(255, 255, 255, 255))  # 明暗分界（对位敏感）
        for nm, y, h, pixel, selected in (("btn_djtub", 1186, 94, False, False),
                                          ("btn_wujsz", 1185, 95, True, True)):
            im.save(os.path.join(d, nm + ".png"))
            prev = Image.new("RGB", (720, 1280), (255, 255, 255))
            crop = im.convert("RGB").crop((0, 102 if selected else 0, 120, 102 if selected else 102))
            prev.paste(crop if selected else crop.resize((120, h)), (600, y))   # 设计稿只露出当前态那一半
            prev.save(os.path.join(self.work, "preview.png"))
            node = {"name": nm, "type": "unknown", "x": 600, "y": y, "width": 120, "height": h, "visible": True}
            if pixel:
                node["pixel"] = True
            self._write_raw([node])
            r = self._run()   # 竖排多态页签按单态 120x102 归一（不受拉伸/拟合影响）
            out = r.stdout.decode("utf-8", "replace")
            self.assertEqual(r.returncode, 0, out)
            kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
            self.assertEqual(len(kids), 1, out)
            self.assertEqual(kids[0]["type"], "Button")
            p = kids[0]["props"]
            self.assertEqual((p["x"], p["y"], p["width"], p["height"], p["stateNum"]), (600, 1178, 120, 102, 2))
            self.assertEqual(bool(p.get("selected")), selected, nm)
            if pixel:
                dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
                self.assertNotIn("切图自然尺寸 120x204", dec)               # 没被当自然尺寸整图
                self.assertIn("竖排两态页签", dec)
        # 纯函数：宽≈节点宽、整图高=节点高×2/3/4 视为竖排多态 → 不算宽高比不符、不拟合
        import to_specs as TS
        self.assertTrue(TS._is_multistate((120, 204), 120, 95))
        self.assertFalse(TS._is_multistate((120, 204), 120, 60))            # 3.4 倍不是整数倍 → 不算多态
        self.assertFalse(TS._size_mismatch((120, 204), 120, 95))
        # 反例：非多态的大图仍会拟合（120x204 用到 180x90 上，宽对不上）
        self.assertTrue(TS._size_mismatch((120, 204), 180, 90))

    def test_atlas_name_with_trailing_space(self):
        # 切图库/工程 atlas 文件名里多打了空格：atlas/mountsecret/img_zqmj_kpxz .png（194x278，卡牌外发光框），
        # 设计稿图层名也带尾空格 "img_zqmj_kpxz " → 规整名(去尾空格)索引命中，skin 保留真实文件名
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "mountsecret")
        os.makedirs(d, exist_ok=True)
        Image.new("RGBA", (194, 278), (250, 200, 80, 255)).save(os.path.join(d, "img_zqmj_kpxz .png"))
        self._write_raw([{"name": "img_zqmj_kpxz ", "type": "unknown", "x": 162, "y": 833, "width": 194, "height": 384,
                          "visible": True, "pixel": True}])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        kids = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]["children"]
        self.assertEqual(len(kids), 1, out)
        p = kids[0]["props"]
        self.assertEqual(p["skin"], "atlas/mountsecret/img_zqmj_kpxz .png")
        import to_specs as TS
        # 无 preview 时不做摆法拟合，保持 raw bbox（194x384，设计稿拉伸后的发光框范围）
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (162, 833, 194, 384))
        # SearchIndex 同样按去空格键建索引
        ix1 = TS.Atlas(os.path.join(self.proj, "assets"))
        self.assertEqual(ix1.lookup("img_zqmj_kpxz")[0], "atlas/mountsecret/img_zqmj_kpxz .png")

    def test_transparent_padding_asset_bbox_fit(self):
        # 卡牌名字底 img_wjsz_szkpmzd.png：整张 162x245，只有底部 160x60 有像素（上面全透明）；设计稿图层是裁出来的 160x60@179,1087。
        # 素材库同名图先被尺寸守卫 bbox_fit 放行；摆法 = 整张按自然尺寸放，内容区左上对齐节点 → 162x245@178,906。
        from PIL import Image
        art = os.path.join(self.tmp, "ui_lib")
        os.makedirs(os.path.join(art, "切片库"))
        im = Image.new("RGBA", (162, 245), (0, 0, 0, 0))
        im.paste(Image.new("RGBA", (160, 60), (255, 255, 255, 255)), (1, 181))
        src = os.path.join(art, "切片库", "img_wjsz_szkpmzd.png")
        im.save(src)
        self._write_raw([{"name": "img_wjsz_szkpmzd", "type": "unknown", "x": 179, "y": 1087, "width": 160, "height": 60,
                          "visible": True}])
        r = self._run("--asset-search", art, "--found-dir", "atlas/Demo4", "--copy-found")
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        idx = _index(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        p = idx["img_wjsz_szkpmzd"]["props"]
        self.assertEqual(p["skin"], "atlas/Demo4/img_wjsz_szkpmzd.png")
        self.assertEqual((p["x"], p["y"], p["width"], p["height"]), (178, 906, 162, 245))
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("整张素材 162x245@178,906", dec)
        # 纯函数/守卫：
        import to_specs as TS
        ix = TS.SearchIndex([art])
        self.assertTrue(ix.fits(src, 160, 60))                               # 内容区 160x60 对得上 → 放行
        self.assertFalse(ix.fits(src, 160, 30))                              # 内容区高度差 2 倍 → 仍拒绝
        self.assertEqual(ix.bbox_fit(src, 160, 60), (1, 181, 160, 60))
        self.assertIsNone(ix.bbox_fit(src, 160, 30))
        # 没有透明留白的普通不透明图不触发（不然会抢掉九宫格拉伸）
        solid = os.path.join(art, "切片库", "img_solid.png")
        Image.new("RGBA", (200, 100), (9, 9, 9, 255)).save(solid)
        self.assertIsNone(ix.bbox_fit(solid, 180, 90))
        # 有留白但与节点宽高比一致（都在 ±10% 内）也不触发：照旧拉伸到节点框
        pad = os.path.join(art, "切片库", "img_pad.png")
        im2 = Image.new("RGBA", (164, 245), (0, 0, 0, 0))
        im2.paste(Image.new("RGBA", (154, 234), (1, 2, 3, 255)), (5, 5))
        im2.save(pad)
        self.assertIsNone(ix.bbox_fit(pad, 154, 234))
        # 幂等：已拷进工程 atlas 后再跑（atlas 命中路径）同样按内容区对齐
        self._write_raw([{"name": "img_wjsz_szkpmzd", "type": "unknown", "x": 179, "y": 1087, "width": 160, "height": 60,
                          "visible": True}])
        r2 = self._run()
        self.assertEqual(r2.returncode, 0, r2.stdout.decode("utf-8", "replace"))
        idx2 = _index(json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"])
        p2 = idx2["img_wjsz_szkpmzd"]["props"]
        self.assertEqual((p2["x"], p2["y"], p2["width"], p2["height"]), (178, 906, 162, 245))

    def test_list_rejected_when_sibling_overlaps_area(self):
        # 两个同规格卡牌容器并排（find_groups 会想做成 gridList），但中间压着兄弟层箭头（不在 item 里）
        # → 滚动时箭头不联动，禁止成 List，退回普通 Box
        self._atlas_img("img_card.png", (162, 245))
        self._atlas_img("img_arrow.png", (34, 34))
        nodes = []
        for nm, x in (("卡牌04", 107), ("卡牌04 拷贝", 427)):
            nodes.append({"name": nm, "type": "container", "x": x, "y": 514, "width": 162, "height": 245, "visible": True, "children": [
                {"name": "img_card", "type": "unknown", "x": x, "y": 514, "width": 162, "height": 245, "visible": True},
            ]})
        nodes.append({"name": "img_arrow", "type": "unknown", "x": 344, "y": 618, "width": 34, "height": 34, "visible": True})
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("拒绝成 List", out)
        tree = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]
        types = []
        stack = [tree]
        while stack:
            n = stack.pop()
            types.append(n.get("type"))
            stack.extend(n.get("children") or [])
        self.assertNotIn("List", types)

    def test_variable_height_vertical_list(self):
        # 纵向连续排布的多个 container：同宽同左、间隔一致、主图同一张（整宽底图），但高度不同 → 一个垂直 List
        self._atlas_img("img_rowbg.png", (576, 85))
        nodes = []
        y = 257
        for nm, h in (("01", 85), ("02", 137), ("03", 85)):
            nodes.append({"name": nm, "type": "container", "x": 73, "y": y, "width": 576, "height": h, "visible": True, "children": [
                {"name": "img_rowbg", "type": "unknown", "x": 73, "y": y, "width": 576, "height": h, "visible": True},
                _rnode(_text("说明文字", 225, y + 20, 200, 22, "增伤+20%", 22, {"r": 51, "g": 51, "b": 55})),
            ]})
            y += h + 7
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("变高[85,137,85]", out)
        tree = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]
        lists = [c for c in tree["children"] if c["type"] == "List"]
        self.assertEqual(len(lists), 1, out)
        p = lists[0]["props"]
        self.assertEqual((p["repeatX"], p["repeatY"], p["spaceY"]), (1, 3, 7))
        self.assertEqual((p["width"], p["height"]), (576, 85 + 7 + 137 + 7 + 85))
        item = lists[0]["children"][0]
        self.assertEqual((item["props"]["name"], item["props"]["width"], item["props"]["height"]), ("itemRender", 576, 85))


    def test_button_text_follows_button(self):
        # 按钮上的设计稿文本必须跟着按钮走（v1.6.10）：不能留成按钮外的独立 txt（被按钮切图盖住/不随按钮走）
        # 1) 单态按钮切图带透明留白（172x120 只有底部 60 可见，节点 raw 是 172x60）→ 文字不在按钮矩形正中
        #    → 吸成 Button 的子 Label（按设计稿坐标贴准可见药丸，随按钮移动）
        from PIL import Image
        d = os.path.join(self.proj, "assets", "atlas", "common")
        im = Image.new("RGBA", (172, 120), (0, 0, 0, 0))
        im.paste(Image.new("RGBA", (172, 60), (250, 220, 90, 255)), (0, 60))
        im.save(os.path.join(d, "btn_tab_demo.png"))
        Image.new("RGBA", (100, 50), (30, 120, 220, 255)).save(os.path.join(d, "btn_ok_demo.png"))
        self._write_raw([
            {"name": "积分排名", "type": "text", "x": 221, "y": 1040, "width": 102, "height": 25, "visible": True,
             "textStyle": {"text": "积分排名", "size": 26, "color": "#A25E1B"}},
            {"name": "btn_tab_demo", "type": "unknown", "x": 186, "y": 1023, "width": 172, "height": 60, "visible": True,
             "pixel": True},
            {"name": "确定", "type": "text", "x": 130, "y": 115, "width": 40, "height": 20, "visible": True,
             "textStyle": {"text": "确定", "size": 22, "color": "#ffffff"}},
            {"name": "btn_ok_demo", "type": "unknown", "x": 100, "y": 100, "width": 100, "height": 50, "visible": True},
        ])
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        tree = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))[0]["tree"]
        btns = {}

        def walk(n):
            if n.get("type") == "Button":
                btns[n["props"]["name"]] = n
            for c in n.get("children") or []:
                walk(c)
        walk(tree)
        # ① 透明留白按钮：文字 → Button 子 Label（坐标相对按钮：文字中心 (272,1052.5) - 按钮左上 (186,963) = (86,89.5)）
        b1 = btns["btn_tab_demo"]
        self.assertEqual((b1["props"]["x"], b1["props"]["y"], b1["props"]["width"], b1["props"]["height"]), (186, 963, 172, 120))
        self.assertEqual(b1["props"]["label"], "")
        kids = b1.get("children") or []
        self.assertEqual(len(kids), 1)
        lb = kids[0]
        self.assertEqual((lb["type"], lb["props"]["text"], lb["props"]["x"], lb["props"]["y"]), ("Label", "积分排名", 86, 89.5))
        self.assertEqual((lb["props"]["fontSize"], lb["props"]["color"], lb["props"]["anchorX"], lb["props"]["anchorY"]),
                         (26, "#a25e1b", 0.5, 0.5))
        # ② 文字正居中于单态按钮 → 直接 Button.label + labelColors
        b2 = btns["btn_ok_demo"]
        self.assertEqual((b2["props"]["label"], b2["props"]["labelSize"], b2["props"]["labelColors"]), ("确定", 22, "#ffffff,#ffffff,#ffffff"))
        self.assertEqual((b2["props"]["x"], b2["props"]["y"], b2["props"]["width"], b2["props"]["height"]), (100, 100, 100, 50))
        self.assertFalse(b2.get("children"))
        # 两者都不再留同级独立文本
        names = []

        def names_of(n, inside_btn=False):
            nm = (n.get("props") or {}).get("name")
            if not inside_btn:
                names.append((nm, n.get("type")))
            for c in n.get("children") or []:
                names_of(c, inside_btn or n.get("type") == "Button")
        for c in tree["children"]:
            names_of(c)
        self.assertNotIn("txt_积分排名", [x[0] for x in names])
        self.assertEqual([x for x in names if x[1] == "Label"], [])
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("Button 子 Label", dec)
        self.assertIn("→ Button.label/labelColors", dec)


    def test_row_scoped_badges_absorbed_into_item(self):
        # 嵌套行（外层 组 253 + 内层 组 284）合并成 1 个滚动 List 后，整层落在某行 bbox 内的根层小层
        # （名次徽章 img_phb_mq01/mq02、名次数字 4）是「行内动态内容」→ 吸进该行成为 item 的一部分（v1.6.9）
        self._atlas_img("img_jbxt_klsdi.png", (594, 116))
        self._atlas_img("img_zjm_txk.png", (94, 94))
        self._atlas_img("img_phb_mq01.png", (78, 75))
        self._atlas_img("img_phb_mq02.png", (68, 65))
        nodes = [
            {"name": "img_phb_mq01缩放70%", "type": "unknown", "x": 83, "y": 315, "width": 78, "height": 75, "visible": True},
            {"name": "img_phb_mq02缩放80%", "type": "unknown", "x": 88, "y": 444, "width": 68, "height": 65, "visible": True},
            {"name": "4", "type": "text", "x": 112, "y": 585, "width": 20, "height": 26, "visible": True,
             "textStyle": {"text": "4", "size": 26, "color": "#333333"}},
        ]
        for i, y in enumerate((296, 418, 540)):
            sfx = "" if i == 0 else (" 拷贝" if i == 1 else " 拷贝 2")
            # Sketch 导出的行两层都是绝对坐标的顶层兄弟 container（外层行底 组 253 + 内层信息 组 284）
            nodes.append({"name": "组 253" + sfx, "type": "container", "x": 61, "y": y, "width": 594, "height": 116,
                          "visible": True, "children": [
                              {"name": "img_jbxt_klsdi" + ("" if i == 0 else sfx), "type": "unknown", "x": 61, "y": y,
                               "width": 594, "height": 116, "visible": True}]})
            nodes.append({"name": "组 284" + sfx, "type": "container", "x": 203, "y": y + 11, "width": 411, "height": 94,
                          "visible": True, "children": [
                              {"name": "img_zjm_txk" + ("" if i == 0 else sfx), "type": "unknown", "x": 203, "y": y + 11,
                               "width": 94, "height": 94, "visible": True},
                              {"name": "898985", "type": "text", "x": 534, "y": y + 37, "width": 80, "height": 18,
                               "visible": True, "textStyle": {"text": "898985", "size": 18, "color": "#ff6600"}}]})
        self._write_raw(nodes)
        r = self._run()
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 0, out)
        self.assertIn("行内动态层吸进 item", out)
        specs = json.load(open(os.path.join(self.work, "specs.json"), encoding="utf-8"))
        tree = specs[0]["tree"]
        lists = [c for c in tree["children"] if c["type"] == "List"]
        self.assertEqual(len(lists), 1, out)
        self.assertEqual(lists[0]["props"]["repeatY"], 3)
        item = lists[0]["children"][0]
        names = []

        def _acc(n):
            names.append((n.get("props") or {}).get("name"))
            for c in n.get("children") or []:
                _acc(c)
        _acc(item)
        self.assertIn("img_phb_mq01", names)                    # 首行徽章成为模板里的行内动态槽位
        # v1.6.11：名次数字 4 是首行模板没有的独有状态元素（徽章图 vs 名次数字 = 同一槽位的不同状态）→ 并入模板
        self.assertIn("txt_4", names)
        outside = []

        def walk(n, inside_list=False):
            if not inside_list:
                outside.append((n.get("props") or {}).get("name"))
            for c in n.get("children") or []:
                walk(c, inside_list or n.get("type") == "List")
        for c in tree["children"]:
            walk(c)
        self.assertNotIn("img_phb_mq02", outside)               # 其它行徽章是同槽位数据变体，不留在根层
        self.assertNotIn("txt_4", outside)                      # 名次数字只在 item 模板里，不留在根层（不随 List 滚动=露馅）
        dec = open(os.path.join(self.work, "specs.decisions.md"), encoding="utf-8").read()
        self.assertIn("List 区域（1）", dec)
        self.assertIn("行内动态层吸进 item", dec)
        self.assertIn("合并 3 个 item 的状态特性", dec)

    def test_list_check_unlinked_overlay_and_sim(self):
        # list_check：模拟 1 个 / N 个静态 item 的输入采集 + 「画在 List 之上且压在区域里」的嫌疑层扫描
        sys.path.insert(0, SCRIPTS)
        import list_check as LC
        lh = {"_$child": [{"_$type": "Box", "name": "Root", "x": 0, "y": 0, "width": 720, "height": 1280, "_$child": [
            {"_$type": "Image", "name": "bg", "x": 0, "y": 0, "width": 720, "height": 1280},
            {"_$type": "List", "name": "rowList", "x": 61, "y": 296, "width": 594, "height": 300,
             "repeatX": 1, "repeatY": 1, "spaceX": 0, "spaceY": 6, "_$child": [
                 {"_$type": "Box", "name": "itemRender", "x": 0, "y": 0, "width": 594, "height": 94}]}]}]}
        ls = LC.collect_lists(lh)
        self.assertEqual(len(ls), 1)
        self.assertEqual((ls[0]["name"], ls[0]["x"], ls[0]["y"], ls[0]["rx"], ls[0]["ry"], ls[0]["iw"], ls[0]["ih"]),
                         ("rowList", 61, 296, 1, 1, 594, 94))
        old = lh["_$child"][0]["_$child"][1]
        old["repeatY"] = 3
        node = LC._find_list_node(lh, "rowList")
        self.assertIs(node, old)
        lst = {"type": "List", "props": {"name": "rowList", "x": 61, "y": 296, "width": 594, "height": 300,
                                         "repeatX": 1, "repeatY": 3, "spaceX": 0, "spaceY": 6},
               "children": [{"type": "Box", "props": {"name": "itemRender", "x": 0, "y": 0, "width": 594, "height": 94}}]}
        ghost = {"type": "Image", "props": {"name": "img_mq02", "x": 80, "y": 430, "width": 50, "height": 50, "skin": "x"}}
        bg = {"type": "Image", "props": {"name": "bg", "x": 0, "y": 0, "width": 720, "height": 1280, "skin": "x"}}
        root = lambda kids: {"type": "Box", "props": {"name": "Root", "x": 0, "y": 0, "width": 720, "height": 1280}, "children": kids}
        # 徽章画在 List 之后（上层）且落在区域内 → 嫌疑「不联动」
        above, below = LC.scan_unlinked(root([bg, lst, ghost]), "rowList")
        self.assertEqual([a["name"] for a in above], ["img_mq02"])
        self.assertEqual(below, 1)
        # 只是背景画在 List 之前（下层）→ 不算嫌疑
        above2, below2 = LC.scan_unlinked(root([bg, ghost, lst]), "rowList")
        self.assertEqual(above2, [])
        self.assertEqual(below2, 2)
        # 区域外（未与 List 矩形相交）→ 不算
        far = {"type": "Image", "props": {"name": "img_far", "x": 80, "y": 1100, "width": 50, "height": 50, "skin": "x"}}
        above3, _ = LC.scan_unlinked(root([bg, lst, far]), "rowList")
        self.assertEqual(above3, [])


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="laya_skill_cfg_")
        self.proj = os.path.join(self.tmp, "proj").replace("\\", "/")
        os.makedirs(os.path.join(self.proj, "assets", "atlas", "common"))
        os.makedirs(os.path.join(self.proj, "assets", "pages"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_out_dir_norm(self):
        self.assertEqual(UC.norm_out_dir(self.proj, "skilltest"), "skilltest")
        self.assertEqual(UC.norm_out_dir(self.proj, "pages/skilltest"), "skilltest")
        self.assertEqual(UC.norm_out_dir(self.proj, "skilltest\\sub"), "skilltest/sub")
        self.assertEqual(UC.norm_out_dir(self.proj, "pages/activity/package/ui"), "activity/package/ui")
        absin = os.path.join(self.proj, "assets", "pages", "abc")
        self.assertEqual(UC.norm_out_dir(self.proj, absin), "abc")
        with self.assertRaises(ValueError):
            UC.norm_out_dir(self.proj, os.path.join(self.tmp, "elsewhere"))
        with self.assertRaises(ValueError):
            UC.norm_out_dir(self.proj, "../escape")

    def test_paths_same_named_dirs(self):
        p = UC.paths(self.proj, "skilltest")
        self.assertEqual(p["lh_dir"], self.proj + "/assets/pages/skilltest")
        self.assertEqual(p["atlas_rel"], "atlas/skilltest")
        self.assertEqual(p["atlas_dir"], self.proj + "/assets/atlas/skilltest")
        p2 = UC.paths(self.proj, "activity/ui", "act_demo_ui")
        self.assertEqual(p2["atlas_rel"], "atlas/act_demo_ui")
        self.assertEqual(p2["assets_rel"], "pages/activity/ui")

    def test_problems_when_missing(self):
        pr = dict(UC.problems({"project": "", "out_dir": "", "asset_search": []}))
        self.assertIn("project", pr)
        self.assertIn("out_dir", pr)
        self.assertIn("asset_search", pr)
        ok = UC.problems({"project": self.proj, "out_dir": "x", "asset_search": [self.proj]})
        self.assertEqual(ok, [])


if __name__ == "__main__":
    unittest.main()


class TestItemStateMergeAndTileGrid(unittest.TestCase):
    """v1.6.11：List 的单个 item 模板要合并设计稿多个 item 的状态特性；规则网格（4x2 / 3x1）优先成 gridList。"""

    def test_merge_row_variants_merges_states(self):
        # 模板首行：行底图 + 徽章 img_phb_mq01缩放70%；其它行：徽章 02/03（同槽位皮肤变体）、名次文字 4/5（独有状态元素）
        bg = {"name": "img_jbxt_klsdi", "type": "unknown", "x": 61, "y": 296, "width": 594, "height": 116, "visible": True}
        mq01 = {"name": "img_phb_mq01缩放70%", "type": "unknown", "x": 83, "y": 315, "width": 78, "height": 75, "visible": True}
        tpl = {"name": "组 253", "type": "container", "x": 61, "y": 296, "width": 594, "height": 116, "children": [bg, mq01]}

        def row(y, kids):
            return {"name": "行%d" % y, "type": "container", "x": 61, "y": y, "width": 594, "height": 116, "children": kids}

        def numtxt(t, x, y, w, h):
            return {"name": t, "type": "text", "x": x, "y": y, "width": w, "height": h, "visible": True,
                    "textStyle": {"text": t, "size": 36, "color": "#333337"}}
        others = [
            row(418, [dict(bg, y=418), {"name": "img_phb_mq02缩放80%", "type": "unknown", "x": 88, "y": 444, "width": 68, "height": 65, "visible": True}]),
            row(662, [dict(bg, y=662), numtxt("4", 112, 707, 20, 26)]),
            row(784, [dict(bg, y=784), numtxt("5", 113, 829, 18, 27)]),
        ]
        stats = {}
        extras, notes = to_specs.merge_row_variants(tpl["children"], others, (61, 296, 655, 412), stats, "r1x4")
        self.assertEqual([e["name"] for e in extras], ["4"])          # 名次数字是模板没有的独有状态元素 → 并入模板
        self.assertEqual((extras[0]["x"], extras[0]["y"]), (112, 707 - (662 - 296)))  # 换算到模板坐标系
        self.assertTrue(any("img_phb_mq01缩放70%→img_phb_mq02缩放80" in x for x in notes), notes)
        self.assertTrue(any("文本 '4'→'5'" in x for x in notes), notes)
        ln = stats["list_notes"][-1]
        self.assertIn("合并 4 个 item 的状态特性", ln)
        self.assertIn("并入 1 个独有状态元素（4）", ln)
        self.assertIn("同槽位变体", ln)

    def test_variable_height_rows_do_not_duplicate_template_nodes(self):
        # v1.6.17：变高行里「星条/底图/文案」只是随行高上下挪了位置（文案还可能首行高亮色 vs 后续行灰色），
        # 属于同一槽位数据的变体，不能当成独有状态元素重复并进模板（否则 item 里出现重叠文案与 _2/_3 重复组）
        def row(nm, y, h, desc, color, sy):
            def img(n2, yy, w, hh):
                return {"name": n2, "type": "unknown", "x": 73, "y": yy, "width": w, "height": hh, "visible": True}
            return {"name": nm, "type": "container", "x": 73, "y": y, "width": 576, "height": h, "children": [
                {"name": desc, "type": "text", "x": 225, "y": y + 31, "width": 113 if len(desc) < 6 else 327,
                 "height": 22, "visible": True, "textStyle": {"text": desc, "size": 22, "color": color, "align": "left"}},
                {"name": "星", "type": "container", "x": 91, "y": sy, "width": 108, "height": 46, "children": [
                    {"name": "5星", "type": "text", "x": 128, "y": sy, "width": 34, "height": 20, "visible": True,
                     "textStyle": {"text": "5星", "size": 20, "color": "#ffffff"}}]},
                img("img_wj_tfyshw", y + 6, 138, 70),
                img("img_wj_tfysd", y + 1, 140, h),
                img("img_com_ejklsctd", y, 576, h)]}
        tpl = row("01", 257, 85, "基础怒气+2", "#069549", 281)
        others = [
            row("02", 349, 85, "增伤+20%", "#069549", 373),          # 同高、文案变体（同色）
            row("03", 441, 85, "攻击敌方纵排，对其造成58%物理", "#62626C", 465),  # 同高、文案更长且换灰色
            row("04", 533, 137, "攻击敌方纵排，对其造成58%物理", "#62626C", 583),  # 变高行：星条/文案整体下移
            row("06", 769, 165, "攻击敌方纵排，对其造成58%物理", "#62626C", 833),  # 更高
        ]
        stats = {}
        extras, notes = to_specs.merge_row_variants(tpl["children"], others, (73, 257, 649, 342), stats, "r1x5")
        self.assertEqual([e["name"] for e in extras], [])             # 不应重复并入同名层
        self.assertTrue(any("基础怒气+2" in x and "攻击敌方纵排" in x for x in notes), notes)
        self.assertIn("并入 0 个独有状态元素", stats["list_notes"][-1])

    def test_promote_grids_4x2_and_3x1(self):
        # ---- 4x2：8 个加成格（两个已镶嵌「图标+文字+角标」，六个空槽「20-10 解锁」）+ 压在上面的提示气泡
        cells = []
        xs = (24, 155, 286, 417)
        for ri in (0, 1):
            for ci, x in enumerate(xs):
                occ = (ri == 0 and ci < 2)
                if occ:
                    y, w, h = 0, 103, 107
                    kids = [
                        {"type": "Image", "props": {"name": "img_mp_zi", "x": 0, "y": 4, "width": 102, "height": 103, "skin": "atlas/a/img_mp_zi.png"}},
                        {"type": "Label", "props": {"name": "txt_br", "x": 51.5, "y": 55, "width": 77, "height": 26, "anchorX": 0.5, "anchorY": 0.5, "text": "暴击率", "fontSize": 22, "color": "#d94fd0"}},
                        {"type": "Box", "props": {"name": "grp_sd_ptm", "x": 79, "y": 0, "width": 24, "height": 24}, "children": [
                            {"type": "Image", "props": {"name": "img_sd_ptm", "x": 0, "y": 0, "width": 24, "height": 24, "skin": "atlas/a/img_sd_ptm.png"}},
                            {"type": "Label", "props": {"name": "txt_3", "x": 12, "y": 12, "width": 10, "height": 16, "anchorX": 0.5, "anchorY": 0.5, "text": "3", "fontSize": 16, "color": "#ffffff"}}]}]
                else:
                    y, w, h = (4 if ri == 0 else 124), 102, 103
                    kids = [
                        {"type": "Image", "props": {"name": "img_ggzj_kd02", "x": 0, "y": 0, "width": 102, "height": 103, "skin": "atlas/a/img_ggzj_kd02.png"}},
                        {"type": "Label", "props": {"name": "txt_20_10", "x": 50.5, "y": 51.5, "width": 69, "height": 51, "anchorX": 0.5, "anchorY": 0.5, "text": "20-10\n解锁", "fontSize": 22, "color": "#3f6ab8"}}]
                cells.append({"type": "Box", "props": {"name": "grp_kd%d%d" % (ri, ci), "x": x, "y": y, "width": w, "height": h}, "children": kids})
        tip = {"type": "Box", "props": {"name": "grp_tips", "x": 0, "y": 71, "width": 170, "height": 73}, "children": [
            {"type": "Label", "props": {"name": "txt_tip", "x": 80, "y": 30, "width": 120, "height": 22, "text": "暴击率+15%", "fontSize": 20, "color": "#ffffff"}}]}
        stats = {"lists": [], "list_notes": []}
        out = to_specs.promote_grids(cells + [tip], stats)
        lists = [n for n in out if n.get("type") == "List"]
        self.assertEqual(len(lists), 1, stats)
        p = lists[0]["props"]
        self.assertEqual((p["name"], p["repeatX"], p["repeatY"], p["x"], p["y"]), ("gridList", 4, 2, 24, 0))
        self.assertEqual((p["width"], p["height"]), (494.5, 223))
        self.assertAlmostEqual(p["spaceX"], 28.83, places=1)
        self.assertEqual(p["spaceY"], 17)
        item = lists[0]["children"][0]
        self.assertEqual((item["props"]["width"], item["props"]["height"]), (102, 103))     # 中位尺寸格当模板
        inames = [c["props"]["name"] for c in item["children"]]
        self.assertEqual(inames[0], "img_ggzj_kd02")
        self.assertIn("grp_sd_ptm", inames)                    # 已镶嵌格的角标并入模板
        self.assertIn("txt_br", inames)                        # 已镶嵌格的文字状态并入模板
        self.assertNotIn("img_mp_zi", inames)                  # 同槽位皮肤变体只记账不重复加节点
        self.assertEqual([n["props"]["name"] for n in out][-1], "grp_tips")   # 气泡留作上层叠加层且排在 List 之后
        self.assertTrue(any("叠加层" in x for x in stats["lists"]), stats)

        # ---- 3x1：三张选择卡，第一张外套高亮框（v1.6.12：高亮框是 item 选中态特性 → 外壳移除、边框平移并进模板最上层）
        def card(nm, x, y, txt="暴击率"):
            return {"type": "Box", "props": {"name": nm, "x": x, "y": y, "width": 141, "height": 165}, "children": [
                {"type": "Image", "props": {"name": "img_card", "x": 0, "y": 0, "width": 141, "height": 165, "skin": "atlas/a/img_card.png"}},
                {"type": "Box", "props": {"name": "box_in", "x": 17, "y": 9, "width": 107, "height": 141}, "children": [
                    {"type": "Label", "props": {"name": "txt", "x": 53, "y": 20, "width": 77, "height": 26, "text": txt, "fontSize": 22, "color": "#ffffff"}}]}]}
        wrap = {"type": "Box", "props": {"name": "grp_hl", "x": 0, "y": 41, "width": 169, "height": 188}, "children": [
            {"type": "Image", "props": {"name": "img_hl", "x": 0, "y": 0, "width": 169, "height": 188, "skin": "atlas/a/img_hl.png"}},
            card("card", 14, 13)]}
        kids = [wrap, card("card_2", 204, 54), card("card_3", 394, 54),
                {"type": "Label", "props": {"name": "txt_title", "x": 273.5, "y": 11.5, "width": 95, "height": 23, "anchorX": 0.5, "text": "选择加成", "fontSize": 22, "color": "#333333"}}]
        st2 = {"lists": [], "list_notes": []}
        out2 = to_specs.promote_grids(kids, st2)
        ls2 = [n for n in out2 if n.get("type") == "List"]
        self.assertEqual(len(ls2), 1, st2)
        p2 = ls2[0]["props"]
        self.assertEqual((p2["repeatX"], p2["repeatY"], p2["x"], p2["y"], p2["width"], p2["height"], p2["spaceX"], p2["spaceY"]),
                         (3, 1, 14, 54, 521, 165, 49, 0))
        # v1.6.12：高亮选中框是 item 内部的状态特性（不是压在 List 上的叠加层）——
        # 外壳整块从兄弟移除，边框 img_hl 并进 item 模板（相对格子左上 (-14,-13)，叠在内容之上，运行时按选中态显隐）
        self.assertEqual([n["props"]["name"] for n in out2], ["gridList", "txt_title"])
        it2 = ls2[0]["children"][0]
        self.assertEqual([c["props"]["name"] for c in it2["children"]], ["img_card", "box_in", "img_hl"])
        hl = it2["children"][-1]
        self.assertEqual((hl["type"], hl["props"]["x"], hl["props"]["y"], hl["props"]["width"], hl["props"]["height"]),
                         ("Image", -14, -13, 169, 188))
        self.assertTrue(any("选中态高亮框并进模板" in x for x in st2["list_notes"]), st2)
        self.assertTrue(any("选中态高亮框并入 item" in x for x in st2["lists"]), st2)
        # 单行 2 格不成网格（太像普通两按钮并排）
        two = [card("c", 0, 0), card("c_2", 190, 0)]
        self.assertEqual(len(to_specs.promote_grids(two, {"lists": [], "list_notes": []})), 2)


class TestNamingContract(unittest.TestCase):
    """v1.6.13 命名契约（防回退）：语义名只由模型给（.lh 名走 --names、节点名走 regroup_plan.json），
    脚本不猜语义名、共用 Button1/Button2 prefab 保留（外层实例语义命名，避免与内部固有 `btn` 重名）。"""

    def test_common_button_rules_keep_shared_prefab(self):
        # v1.6.14：共用 Button1/Button2 prefab 必须保留（主人定案）；prefab 内部固有子节点 `btn` 只允许一处，
        # 外层实例名由模型语义命名（btnCancel/btnConfirm…），不再另造 btn_* 包装层
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        rules = json.load(open(os.path.join(root, "rules", "prefab_rules.json"), encoding="utf-8"))
        bs = {b["skin"]: b for b in rules["buttons"]}
        self.assertEqual(bs["btn_com_huangs"]["prefab"], "pages/common/Button1.lh")
        self.assertEqual(bs["btn_com_lans"]["prefab"], "pages/common/Button2.lh")
        for sk in ("btn_com_huangs", "btn_com_lans"):
            self.assertEqual(bs[sk]["label_child"], "btn")
            self.assertNotIn("plain", bs[sk])

    def test_to_specs_has_no_semantic_role_guessing(self):
        # 脚本不再按文案/皮肤把占位名改写成 txt_rank/txt_attrValue/box_color 这类「假可读」名；
        # 占位名只登记进 decisions.md「待语义命名」，由模型写 regroup_plan.json 改成语义名。
        # v1.6.17：to_specs 已拆成 ts_* 模块 —— 静态守卫改为扫整个 scripts/（防旧函数从子模块回潮）
        for fn in ("_label_role", "_box_new_name"):
            self.assertFalse(hasattr(to_specs, fn), fn)
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sdir = os.path.join(root, "scripts")
        srcs = {}
        for fn in sorted(os.listdir(sdir)):
            if fn.endswith(".py"):
                srcs[fn] = io.open(os.path.join(sdir, fn), encoding="utf-8").read()
        for fn, src in srcs.items():
            for name in ("_label_role", "_box_new_name"):
                self.assertNotRegex(src, r"(?m)^\s*def %s\b" % name, "%s 重新定义了 %s" % (fn, name))
        allsrc = "\n".join(srcs.values())
        self.assertIn("待语义命名", allsrc)
        self.assertIn("def polish_tree", allsrc)


class TestConfigDriven(unittest.TestCase):
    """v1.6.15：项目专属参数走 rules 配置，脚本不留业务名 fallback，公共函数不重复实现。"""

    def test_asset_rules_override(self):
        import shutil
        d = tempfile.mkdtemp()
        try:
            json.dump({"atlas_order": ["zzz", "common"], "missing_prefix": "^zz_",
                       "icon_exclude_prefix": ["zz_"], "surface_max_frac": 0.2,
                       "asset_search_pref": ["自定义"]},
                      open(os.path.join(d, "asset_rules.json"), "w", encoding="utf-8"))
            r = to_specs.load_asset_rules(d)
            self.assertEqual(r["atlas_order"], ["zzz", "common"])
            self.assertEqual(r["icon_exclude_prefix"], ["zz_"])
            self.assertAlmostEqual(r["surface_max_frac"], 0.2)
            self.assertEqual(r["asset_search_pref"], ["自定义"])
        finally:
            shutil.rmtree(d)

    def test_no_hardcoded_business_fallbacks(self):
        # v1.6.16：to_specs 已拆成 ts_* 模块，扫描整个 scripts/ 防止旧业务名从子模块溜回来
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sdir = os.path.join(root, "scripts")
        for f in sorted(os.listdir(sdir)):
            if not f.endswith(".py"):
                continue
            src = io.open(os.path.join(sdir, f), encoding="utf-8").read()
            for token in ('"img_zjm_txk2"', '"img_wj_head', '"img_com_star"', 'nm.startswith("img_wj_")'):
                self.assertNotIn(token, src, "%s 含写死的业务名 %s" % (f, token))

    def test_default_project_single_source(self):
        import common
        old = os.environ.get("LAYA_PROJECT")
        os.environ["LAYA_PROJECT"] = "X:/fake/proj"
        try:
            self.assertEqual(common.default_project(), "X:/fake/proj")
        finally:
            if old is None:
                os.environ.pop("LAYA_PROJECT", None)
            else:
                os.environ["LAYA_PROJECT"] = old
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in ("to_specs.py", "render_check.py", "build_lh.py", "pipeline.py"):
            src = io.open(os.path.join(root, "scripts", f), encoding="utf-8").read()
            self.assertIn("from common import default_project", src)
            self.assertNotIn("def _default_project():", src)

    def test_build_lh_has_scene_guard(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = io.open(os.path.join(root, "scripts", "build_lh.py"), encoding="utf-8").read()
        self.assertIn("sm.openScene(key, null)", src)
        self.assertIn("closeScene", src)
        self.assertNotIn("closeScene(original.sceneId)", src)


class TestModuleSplit(unittest.TestCase):
    """v1.6.16：to_specs.py 按职责拆成 ts_* 模块，入口保持兼容；长函数拆成阶段函数。"""

    MODS = ("ts_config", "ts_names", "ts_assets", "ts_geom", "ts_layout", "ts_lists", "ts_build")

    def test_modules_exist_and_reexport(self):
        import ts_config
        import ts_names
        import ts_assets
        import ts_geom
        import ts_layout
        import ts_lists
        import ts_build
        mods = {"ts_config": ts_config, "ts_names": ts_names, "ts_assets": ts_assets,
                "ts_geom": ts_geom, "ts_layout": ts_layout, "ts_lists": ts_lists, "ts_build": ts_build}
        for m in self.MODS:
            self.assertIn(m, mods)
        # 对外契约：老调用方仍能 to_specs.<symbol> 拿到同一个对象
        owners = {
            "Atlas": ts_assets, "load_asset_rules": ts_config, "clean_name": ts_names,
            "_size_mismatch": ts_geom, "promote_grids": ts_layout, "auto_group": ts_layout,
            "make_node": ts_build, "convert_children": ts_build,
        }
        for sym, owner in owners.items():
            self.assertTrue(hasattr(to_specs, sym), sym)
            self.assertIs(getattr(to_specs, sym), getattr(owner, sym), sym)

    def test_mutable_config_single_source(self):
        # 可变配置只在 ts_config 一处定义，其余模块通过 C.X 读写（不能再各自复制一份全局）
        import ts_config
        for name in ("ALIAS_CFG", "ASSET_RULES", "ATLAS_ORDER", "AUTO_GROUP",
                     "AUTO_NODE_IDS", "MISSING_PREFIX", "PREFAB_CFG", "SURFACE_MAX_FRAC"):
            self.assertTrue(hasattr(ts_config, name), name)
        for m in self.MODS:
            if m == "ts_config":
                continue
            src = io.open(os.path.join(SCRIPTS, m + ".py"), encoding="utf-8").read()
            for name in ("AUTO_NODE_IDS", "ALIAS_CFG", "PREFAB_CFG"):
                self.assertNotRegex(src, r"(?m)^%s\s*=" % name, "%s 自行定义了 %s" % (m, name))

    def test_entry_and_long_functions_stay_short(self):
        import inspect
        lines = io.open(os.path.join(SCRIPTS, "to_specs.py"), encoding="utf-8").read().splitlines()
        self.assertLess(len(lines), 700, "to_specs.py 又变胖了，逻辑应放进 ts_* 模块")
        limits = {"main": 120, "auto_group": 80, "promote_grids": 80, "make_node": 80, "convert_children": 80}
        for fn, lim in limits.items():
            n = len(inspect.getsource(getattr(to_specs, fn)).splitlines())
            self.assertLess(n, lim, "%s 有 %d 行（上限 %d）" % (fn, n, lim))

    def test_auto_node_ids_reset_per_artboard(self):
        # AUTO_NODE_IDS 存 id(node)，跨画板不清理会被上一画板释放对象的复用地址误伤 -> 输出不确定
        src = io.open(os.path.join(SCRIPTS, "to_specs.py"), encoding="utf-8").read()
        self.assertIn("C.AUTO_NODE_IDS.clear()", src)


class TestV1623RuntimeSupport(unittest.TestCase):
    """v1.6.23：FontClip 位图数字条、prefab 实例隐藏态（visible:false）、root bgColor 的落盘/渲染支持。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="laya_skill_1623_")
        self.assets = os.path.join(self.tmp, "assets")
        os.makedirs(os.path.join(self.assets, "atlas", "rank"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fixer_prefab_visible_variant(self):
        import build_lh as BL
        self.assertIn("if (p.visible !== undefined) n.props.visible = p.visible;", BL.EDITOR_CODE)
        fx = BL.Fixer(self.assets)
        # visible:false → 落盘节点写 visible:false（item 模板里并入的另一种状态按钮，如「前往」）
        actual = {"_$prefab": "u-btn2", "name": "btnGo", "active": True, "x": 90, "y": 48.5}
        spec = {"type": "Prefab", "prefab": "u-btn2", "props": {"name": "btnGo", "x": 90, "y": 48.5, "visible": False}}
        fx.fix(actual, spec, "/card/actionArea/btnGo")
        self.assertIs(actual.get("visible"), False)
        # visible:true / 未写 → 不落 visible:false（缺省即可见）
        spec2 = {"type": "Prefab", "prefab": "u-btn2", "props": {"name": "btnGo", "x": 90, "y": 48.5, "visible": True}}
        fx.fix(actual, spec2, "/card/actionArea/btnGo")
        self.assertNotIn("visible", actual)

    def test_render_bgcolor_and_fontclip(self):
        from PIL import Image
        import render_check as RC
        # 位图数字条：320×36 = 10 个字形格；第 i 格涂成 (i*20+10, 0, 0)
        strip = Image.new("RGBA", (320, 36), (0, 0, 0, 255))
        for i in range(10):
            for xx in range(i * 32, i * 32 + 32):
                for yy in range(36):
                    strip.putpixel((xx, yy), (i * 20 + 10, 0, 0, 255))
        strip.save(os.path.join(self.assets, "atlas", "rank", "img_phb_sz01.png"))
        lh = {"_$ver": 1, "_$id": "r", "_$type": "Box", "name": "Root", "width": 720, "height": 1280,
              "bgColor": "#102030", "_$child": [
                  {"_$id": "fc", "_$type": "FontClip", "name": "fcRank", "x": 10, "y": 10, "width": 63, "height": 36,
                   "interval": 50, "skin": "atlas/rank/img_phb_sz01.png", "sheet": "0123456789",
                   "spaceX": 0, "spaceY": 0, "align": "center", "value": "3"},
                  {"_$id": "hid", "_$type": "FontClip", "name": "fcHide", "x": 10, "y": 60, "width": 63, "height": 36,
                   "visible": False, "skin": "atlas/rank/img_phb_sz01.png", "sheet": "0123456789", "value": "9"}]}
        im, stat, missing = RC.render_lh(lh, self.assets)
        self.assertEqual(missing, [])
        self.assertEqual(stat.get("fontclip"), 1)                     # 隐藏态不画
        self.assertEqual(im.getpixel((0, 0)), (16, 32, 48))          # root bgColor 先铺底色
        # value="3" → 第 3 格 (70,0,0)，63 宽内居中：x=10+(63-32)/2=25.5 → 字形落在 26..57
        self.assertEqual(im.getpixel((30, 20)), (70, 0, 0))
        self.assertEqual(im.getpixel((5, 20)), (16, 32, 48))         # 字形外仍是底色


class TestVersionAndUpdateContract(unittest.TestCase):
    """v1.6.22：自动更新交给模型按 SKILL.md 执行，脚本不写死更新逻辑；VERSION 是本地版本事实源。"""

    ROOT = os.path.dirname(SCRIPTS)

    def _read(self, name):
        path = os.path.join(self.ROOT, name)
        self.assertTrue(os.path.exists(path), name)
        return io.open(path, encoding="utf-8").read()

    def test_version_is_single_source_of_truth(self):
        import re
        ver = self._read("VERSION").strip()
        self.assertRegex(ver, r"^\d+\.\d+\.\d+$")
        self.assertIn("当前版本 **v%s**" % ver, self._read("README.md"))
        m = re.search(r"^## \[([0-9]+\.[0-9]+\.[0-9]+)\]", self._read("CHANGELOG.md"), re.M)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), ver, "CHANGELOG 最新一段应与 VERSION 一致")
        skill = self._read("SKILL.md")
        self.assertIn("## 完整流程（v%s：" % ver, skill)

    def test_skill_routes_update_to_model(self):
        skill = self._read("SKILL.md")
        block = skill[skill.index("## 自动更新"):skill.index("## 完整流程")]
        for kw in ("releases/latest", "git ls-remote --tags", "merge --ff-only origin/main",
                   "archive/refs/tags", "status --porcelain", "compileall"):
            self.assertIn(kw, block, kw)
        self.assertIn("脚本不写死", block)
        # 入口脚本不联网自更新：scripts/ 下没有更新脚本、也没有脚本 import 更新模块
        names = os.listdir(SCRIPTS)
        for bad in ("self_update.py", "auto_update.py", "updater.py"):
            self.assertNotIn(bad, names)
        for fn in names:
            if not fn.endswith(".py"):
                continue
            src = io.open(os.path.join(SCRIPTS, fn), encoding="utf-8").read()
            self.assertNotRegex(src, r"(?m)^\s*(?:import|from)\s+(?:self_update|auto_update|updater)\b", fn)


class TestRulesExternalized(unittest.TestCase):
    """v1.6.24：确定性/项目规则集中在 rules/*.json，脚本只读规则（--rules 目录顶层键覆盖内置）。"""

    ROOT = os.path.dirname(SCRIPTS)

    def tearDown(self):
        import ts_config as C
        C.apply_rules(C.DEFAULT_RULES_DIR)

    def test_all_rule_files_exist_with_keys(self):
        need = {
            "asset_rules.json": ["atlas_order", "missing_prefix", "asset_search_pref", "default_raw",
                                 "default_found_dir", "facts_cache_dir", "default_work_dir"],
            "classify.json": ["patterns", "categories", "thresholds", "notes"],
            "naming.json": ["button_prefix", "clean_name", "junk_patterns", "reserved_names",
                            "template_name", "item_reuse", "placeholder_texts", "text_node"],
            "geometry.json": ["canvas", "canvas_match", "layout", "grid", "lists", "build", "regroup"],
            "styles.json": ["button", "label"],
            "render.json": ["font_candidates", "prefab_names", "paint_types", "canvas_bg",
                            "fontclip_default_sheet"],
            "scripts.json": ["item_list_comp", "button_script", "reddot_script", "scan_patterns"],
            "prefab_rules.json": ["bind", "buttons", "progress", "star_row", "cost", "icon_item"],
            "lanhu.json": ["base_url", "cookie_file", "detect", "naming"],
            "bootstrap.json": ["laya_url", "mcp_json", "python_deps"],
        }
        for fn, keys in need.items():
            p = os.path.join(self.ROOT, "rules", fn)
            self.assertTrue(os.path.exists(p), fn)
            d = json.load(io.open(p, encoding="utf-8"))
            for k in keys:
                self.assertIn(k, d, "%s 缺 %s" % (fn, k))

    def test_scripts_do_not_hardcode_rules(self):
        # 项目业务规则/uuid/字体/平台地址只应在 rules/ 里
        bad_tokens = ("8880cee8-37d5-453a-97d6-63294b3faec4", "C:\\Windows\\Fonts",
                      r"Reddot(\.ts)?$", "lanhuapp.com")
        for fn in sorted(os.listdir(SCRIPTS)):
            if not fn.endswith(".py"):
                continue
            src = io.open(os.path.join(SCRIPTS, fn), encoding="utf-8").read()
            for tok in bad_tokens:
                self.assertNotIn(tok, src, "%s 仍写死 %s" % (fn, tok))
        # regroup 不再自带组件副本；render_check 不再写死画板/占位表/字体/深度
        rg = io.open(os.path.join(SCRIPTS, "regroup.py"), encoding="utf-8").read()
        self.assertIn("ITEM_LIST_COMP = C.ITEM_LIST_COMP", rg)
        rc = io.open(os.path.join(SCRIPTS, "render_check.py"), encoding="utf-8").read()
        for lit in ("W, H = 720, 1280", "PF_NAMES = {", "pdepth < 6",
                    'sheet") or "0123456789"', 'fontSize", 20', "_FONT_CANDIDATES = ("):
            self.assertNotIn(lit, rc, lit)

    def test_rules_dir_override_applies(self):
        import ts_config as C
        d = tempfile.mkdtemp()
        try:
            def dump(name, obj):
                with io.open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    json.dump(obj, f, ensure_ascii=False)
            dump("geometry.json", {"canvas": {"w": 1080, "h": 1920},
                                   "canvas_match": {"w": [1000, 1100], "h": [1800, 2000]}})
            dump("classify.json", {"thresholds": {"screen_min_w": 900, "screen_min_h": 1500,
                                                  "tile_min_w": 100, "tile_min_h": 100, "size_tol": 3}})
            dump("naming.json", {"button_prefix": "zz_"})
            dump("scripts.json", {"item_list_comp": [{"_$type": "t-uuid", "scriptPath": "x.ts"}]})
            dump("lanhu.json", {"base_url": "https://example.test"})
            dump("render.json", {"prefab_max_depth": 9})
            C.apply_rules(d)
            self.assertEqual((C.CANVAS_W, C.CANVAS_H), (1080, 1920))
            self.assertEqual(C.GEOM["canvas_match"]["w"], [1000, 1100])
            self.assertEqual(C.NAMING["button_prefix"], "zz_")
            self.assertEqual(C.ITEM_LIST_COMP[0]["_$type"], "t-uuid")
            self.assertEqual(C.LANHU["base_url"], "https://example.test")
            self.assertEqual(C.RENDER["prefab_max_depth"], 9)
            # 部分覆盖：未覆盖的顶层键仍来自内置 rules
            self.assertIn("junk_patterns", C.NAMING)
            self.assertEqual(C.CLASSIFY["categories"]["missing"], "缺素材/位图")
            self.assertEqual(C.CLASSIFY["thresholds"]["screen_min_w"], 900)
            self.assertIn("font_candidates", C.RENDER)
            self.assertTrue(C.STYLES["button"]["state_nums"])
        finally:
            C.apply_rules(C.DEFAULT_RULES_DIR)
            shutil.rmtree(d)


class TestFullCanvasBg(unittest.TestCase):
    """v1.6.25：整画布底图（720x1280）配素材库半幅美术（同宽较矮 jpg）——取用并按原图尺寸顶对齐，不拉伸。"""

    def setUp(self):
        import ts_config as C
        C.apply_rules(C.DEFAULT_RULES_DIR)

    def test_half_canvas_art_accepted_and_sized(self):
        from PIL import Image
        import ts_assets
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d)
        Image.new("RGB", (720, 594), (10, 200, 230)).save(os.path.join(d, "bg_demo_top.jpg"))
        Image.new("RGB", (720, 300), (0, 0, 0)).save(os.path.join(d, "bg_demo_small.jpg"))
        Image.new("RGB", (4568, 2591), (0, 0, 0)).save(os.path.join(d, "bg_demo_huge.jpg"))
        si = ts_assets.SearchIndex([d])
        q = si.lookup("bg_demo_top", 720, 1280, False)
        self.assertIsNotNone(q)
        self.assertTrue(q.endswith("bg_demo_top.jpg"))
        # 原 fits 的尺寸/比例门禁仍拒绝它（所以必须另走画布半幅判定）
        self.assertFalse(si.fits(q, 720, 1280, False))
        self.assertEqual(si.canvas_fit(q, 720, 1280), (720, 594))
        self.assertEqual(ts_assets.canvas_half_fit(Image.open(q).size, 720, 1280), (720, 594))
        self.assertEqual(si.lookup("bg_demo_small", 720, 1280, False), os.path.join(d, "bg_demo_small.jpg"))
        # 过大拼图仍被拒；非整画布图层不享受放宽
        self.assertIsNone(si.lookup("bg_demo_huge", 720, 1280, False))
        self.assertIsNone(ts_assets.canvas_half_fit((720, 594), 720, 600))
        self.assertIsNone(ts_assets.canvas_half_fit((650, 594), 720, 1280))


class TestStretchedArtboard(unittest.TestCase):
    """v1.6.26：Sketch 脏 bounds 画板组（bounds 被撑成整板 2220x1280，子层其实只占一屏）仍识别为画板。"""

    def _lay(self, name, l, t, w, h, kids=None):
        d = {"type": "layerSection" if kids else "layer", "name": name,
             "bounds": {"left": l, "top": t, "right": l + w, "bottom": t + h}}
        if kids:
            d["layers"] = kids
        return d

    def test_stretched_bounds_group_detected_as_screen(self):
        dirty_row = self._lay("1", 0, 0, 2220, 1280, [self._lay("img_row", 776, 596, 668, 128)])
        content = self._lay("\u5185\u5bb9", 0, 0, 2220, 1280, [dirty_row, self._lay("2", 776, 729, 668, 128)])
        stretched = self._lay("\u6392\u884c\u5956\u52b1", 0, 0, 2220, 1280, [
            self._lay("\u5e95\u90e8", 750, 1142, 720, 138, [self._lay("img_hd", 750, 1142, 720, 138)]),
            content,
            self._lay("img_bg", 750, 0, 720, 1280),
            self._lay("img_icon", 800, 600, 50, 50),
        ])
        normal = _artboard("\u79d8\u5883\u6392\u884c", 1500, 0, [_img("img_p", 1500, 0, 720, 1280), _img("img_q", 1520, 10, 20, 20)])
        raw = LA.to_raw_design({"board": {"name": "d", "width": 2220, "height": 1280, "visible": [stretched, normal]}})
        m = {a["name"]: a for a in raw["artboards"]}
        self.assertEqual(len(raw["artboards"]), 2)
        a = m["\u6392\u884c\u5956\u52b1"]
        self.assertEqual((a["left"], a["top"], a["width"], a["height"]), (750, 0, 720, 1280))
        kids = {k["name"]: k for k in raw["nodes"]["\u6392\u884c\u5956\u52b1"]}
        self.assertEqual((kids["img_bg"]["x"], kids["img_bg"]["y"]), (0, 0))
        self.assertEqual(kids["img_icon"]["x"], 50)
        self.assertEqual(kids["\u5e95\u90e8"]["x"], 0)
        # 普通画板（正坐标）照旧相对自身左上角
        self.assertEqual(raw["artboards"][1]["left"], 1500)
        self.assertEqual({k["name"]: k for k in raw["nodes"]["\u79d8\u5883\u6392\u884c"]}["img_q"]["x"], 20)


class TestScaledMultiStateButton(unittest.TestCase):
    """v1.6.27：设计稿里被等比缩放的竖排多态按钮——按宽高比折算单态高推断 stateNum（不再把两态压成一态画）。"""

    class _Ctx(object):
        def preview(self):
            return None

    def setUp(self):
        import ts_config as C
        C.apply_rules(C.DEFAULT_RULES_DIR)

    def test_scaled_two_state_button(self):
        import ts_build
        # btn_gm / btn_zhaunwgm：切图 120x204（上暗态/下亮态），设计稿节点被缩到 104x87
        n = {"name": "btn_gm", "x": 360, "y": 1186, "width": 104, "height": 87}
        props = {}
        stats = {}
        sn, selected, whole = ts_build._button_state(n, 0, 0, props, "btn_gm", "atlas/btnTab/btn_gm.png",
                                                     (120, 204), 104, 87, stats, self._Ctx())
        self.assertEqual(sn, 2)
        self.assertFalse(whole)
        self.assertFalse(selected)
        # 节点尺寸保持设计稿值（按状态切分后按节点尺寸绘制），不被改成自然尺寸
        self.assertEqual((props.get("width", 104), props.get("height", 87)), (104, 87))

    def test_single_state_and_unscaled_tab_unchanged(self):
        import ts_build
        ctx = self._Ctx()
        # 单态：自然尺寸 104x87
        sn, _s, _w = ts_build._button_state({"name": "b", "x": 0, "y": 0}, 0, 0, {}, "b", "b.png",
                                            (104, 87), 104, 87, {}, ctx)
        self.assertEqual(sn, 1)
        # 未缩放的整图两态（120x204 整张当一层）仍走 whole_tab 规范
        props = {}
        stats = {}
        sn, selected, whole = ts_build._button_state({"name": "tab", "x": 0, "y": 0, "width": 120, "height": 204},
                                                     0, 0, props, "tab", "tab.png", (120, 204), 120, 204, stats, ctx)
        self.assertEqual(sn, 2)
        self.assertTrue(whole)
        self.assertEqual((props["width"], props["height"]), (120, 102))
        # 未选/选中由 preview 像素比对决定（此处 ctx.preview() 为空 → 未选）


class TestGenericVisible(unittest.TestCase):
    """v1.6.28：props.visible 对任意节点类型生效（模板里并入的「另一种状态 / 可选角标」默认隐藏，运行时按数据切换）。"""

    def setUp(self):
        import ts_config as C
        C.apply_rules(C.DEFAULT_RULES_DIR)
        self.tmp = tempfile.mkdtemp(prefix="laya_skill_1628_")
        self.assets = os.path.join(self.tmp, "assets")
        os.makedirs(self.assets)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fixer_non_prefab_visible(self):
        import build_lh as BL
        fx = BL.Fixer(self.assets)
        # 默认隐藏：已售罄遮罩（Image）落盘 visible:false，渲染与 IDE 都不显示
        img = {"_$type": "Image", "_$id": "m1", "name": "imgSoldOutMask", "x": 2, "y": 2, "width": 166, "height": 248}
        hidden = {"type": "Image", "props": {"name": "imgSoldOutMask", "x": 2, "y": 2, "width": 166, "height": 248,
                                              "skin": "atlas/shop/img_sd_ptm.png", "visible": False}}
        fx.fix(img, hidden, "/itemRender/boxSoldOut/boxSoldOutMask")
        self.assertIs(img.get("visible"), False)
        # visible:true 回写为可见（去掉 visible:false，缺省即可见）
        shown = {"type": "Image", "props": dict(hidden["props"], visible=True)}
        fx.fix(img, shown, "/itemRender/boxSoldOut/boxSoldOutMask")
        self.assertNotIn("visible", img)
        # Label 同样受控（「免费购买」可选角标）；未写 visible 时不动已有状态
        lbl = {"_$type": "Label", "_$id": "l1", "name": "txtFree", "text": "免费购买"}
        fx.fix(lbl, {"type": "Label", "props": {"name": "txtFree", "text": "免费购买", "visible": False}}, "/itemRender/txtFree")
        self.assertIs(lbl.get("visible"), False)
        fx.fix(lbl, {"type": "Label", "props": {"name": "txtFree", "text": "免费购买"}}, "/itemRender/txtFree")
        self.assertIs(lbl.get("visible"), False, "未声明 visible 不应改动已有隐藏态")
