## 启用时先收集三项用户配置（写进 `~/.laya-ui-from-lanhu/config.json`，之后自动复用）

| 项 | 字段 | 说明 |
|---|---|---|
| 项目路径 | `--project` / `project` | LayaAir 工程根目录（含 `assets/atlas`） |
| UI 导出目录名 | `--out-dir` / `out_dir` | `.lh` 统一放 `<项目>/assets/pages/<目录名>`；从素材目录补进来的图片统一放 `<项目>/assets/atlas/<同名目录>` |
| 缺失图片搜索路径 | `--asset-search` / `asset_search` | 美术资源导出目录（如 `D:\art\ui_export`），可多个 |

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --project "<项目路径>" --out-dir "<UI导出目录名>" --asset-search "<缺失图片搜索路径>"
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/user_config.py show
```

## 环境与首次装配

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py            # 只体检（含用户配置是否齐全）
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --install  # 缺 lanhu-mcp 就自动装 + 登记 mcp.json
```

`bootstrap.py` 四件事：Python 依赖检查（`requests`、`pillow`，可选 `numpy`）；lanhu-mcp（fork）自动装到 `~/.lanhu-mcp/server` 并登记 `~/.workbuddy/mcp.json`；蓝湖登录态需人工调一次 MCP `lanhu_login`（cookie 存 `~/.lanhu-mcp/cookie.json`，流水线直连 API 只用它）；LayaAir IDE MCP（`http://127.0.0.1:18090/ai/mcp`）只能提醒——IDE 没开/没开项目/没启用服务时脚本报不可用。体检全绿再往下走。

## 分享给同事

1. 打包或 `git clone` 本仓库到 `~/.workbuddy/skills/laya-ui-from-lanhu`；目录自包含脚本 + `rules/` + `vendor/lanhu-mcp`。
2. 首次：`python scripts/bootstrap.py --install --project "<项目>" --out-dir "<目录名>" --asset-search "<美术资源UI目录>"` → 调 `lanhu_login` → 打开 LayaAir IDE 3.3+ 启用 AI/MCP。
3. 内网不能访问 npm 时把 `vendor/lanhu-mcp/node_modules` 打进去或配镜像。
4. 换项目：`rules/grid_db.json` 是某工程统计的九宫格经验（可选，没有就走 `.meta`）；`rules/name_alias.json`、`rules/prefab_rules.json` 是某工程的乱名层/公共 prefab 分派线索，换项目按新工程标准视图补充；**项目事实不必手写**，`project_facts.py` 现扫新工程自动得到。

## 故障排查

| 现象 | 原因 / 处理 |
|---|---|
| `找不到蓝湖登录态` / `鉴权失败 401/403` | 没调过或过期：调一次 `lanhu_login` |
| `URL 解析失败：缺少 pid / tid` | 用带 `tid/pid` 的 web 链接或 `--list` 找 id |
| 没识别到画板 | 非 720×1280 竖屏或画板被隐藏/叫「背景」；看 `fetch_raw` 打印的 board 尺寸 |
| `LayaAir IDE MCP 不可用` | IDE 没开/没开项目/没启用 AI/MCP（18090） |
| `createNode failed` | IDE 当前场景异常；切到任意场景后重跑（build_lh 会清残留临时 Root） |
| 缺图一大片 | 看 `specs.missing.md`；确实不在工程就列给美术，不要伪造 skin |
| 素材目录有同名图却被拒（missing.md「已拒绝（疑似误配）」） | 图层名和素材撞名但尺寸/比例悬殊（背景层 `聊天` 720×1279 vs 拼图 4568×2591）；确认素材库那张确是该切图就手工补进 atlas 或改图层名重跑（`--copy-found` 只拷通过守卫的） |
| `读取项目事实失败` | 工程路径不对或 `assets/pages` 不存在；红点/脚本退回内置定义，检查 `--project` |
| 渲染里按钮/进度条/头像还是不对 | 看 `specs.decisions.md` 找到对应节点，确认 overrides 的 `_$override` id 是不是该 prefab 的子节点 id；对照 `project_facts.md` 里工程真实实例的 overrides 写法 |

## 目录

```
laya-ui-from-lanhu/
  SKILL.md  VERSION（本地版本，自动更新由模型按 SKILL.md 步骤执行）
  scripts/  bootstrap.py user_config.py lanhu_api.py fetch_raw.py project_facts.py to_specs.py regroup.py laya_mcp.py build_lh.py render_check.py pipeline.py
           ts_config.py ts_names.py ts_assets.py ts_geom.py ts_layout.py ts_lists.py ts_build.py（to_specs 的按职责拆分子模块）
  rules/    grid_db.json name_alias.json prefab_rules.json（分派线索） asset_rules.json naming.json geometry.json styles.json scripts.json classify.json render.json lanhu.json bootstrap.json
  vendor/   lanhu-mcp/（蓝湖 MCP fork 源码，用于自动安装与登录）
  tests/    test_offline.py（95 例离线单测）
```

`to_specs.py` 是对外入口（CLI + 阶段编排 + 兼容 re-export，约 420 行），实现按职责在 `scripts/ts_*.py`，**改代码先看表**：

| 想改什么 | 去哪个模块 |
|---|---|
| 规则文件加载 / 可调阈值 / 可变全局（`AUTO_GROUP`、`AUTO_NODE_IDS`、`ALIAS_CFG`…） | `ts_config.py`（唯一可变配置源，其它模块 `import ts_config as C` 经 `C.X` 读写） |
| ASCII 命名清洗、占位名登记、`polish_tree` 层级整理 | `ts_names.py` |
| atlas 索引（`Atlas`）、素材目录散图检索（`SearchIndex`） | `ts_assets.py` |
| 几何/判定纯函数（`_rect`/`_rarea`/`_vkind`/`_size_mismatch`/按钮选中检测…） | `ts_geom.py` |
| 自动分组 `auto_group`、网格成 List `promote_grids` | `ts_layout.py` |
| List 区识别与 item 变体合并（`find_*` / `merge_*`） | `ts_lists.py` |
| 节点构造 `make_node`、prefab 绑定、`convert_children` 串联 | `ts_build.py` |
