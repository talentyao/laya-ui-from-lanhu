# laya-ui-from-lanhu

把**蓝湖（lanhuapp.com）设计稿链接**自动转成 **LayaAir 3.x `.lh` 皮肤文件**并落盘到工程：拉取设计稿原始数据 → 解析画板 → 查项目 atlas 切图 → 生成节点树（Image / Label / Box / List、九宫格、文本折行）→ 通过 LayaAir IDE MCP 落盘并校验 → 离线渲染与设计稿并排对比，同时给出 atlas 找不到的切图清单。

它同时是一个 [WorkBuddy](https://www.workbuddy.cn) 技能（`SKILL.md` 驱动智能体编排），也可以脱离智能体当纯命令行工具用。

```
蓝湖 URL ──► fetch_raw.py ──► raw-tree.json / meta.json / preview.png
                                   │
                              to_specs.py ──► specs.json + specs.missing.md
                                   │
                              build_lh.py ──► assets/<out-dir>/<ViewName>.lh  (+IDE VALID 校验)
                                   │
                             render_check.py ──► check_01_side.png（左设计稿 / 右 .lh 渲染）
```

## 特性

- **直连蓝湖 API**：只复用 `~/.lanhu-mcp/cookie.json` 登录态，不依赖 MCP 工具是否已注册到当前会话；`tid/pid/image_id` 链接和 `detailDetach` 的 `child=` 链接都支持。
- **两种设计稿组织方式都能识别**：多画板（`board.visible` 下多个 720×1280 画板组，如军团/竞技场）与散件平铺（整块 board 就是一屏，如签到福利/限时礼包）；坐标方言 `bounds > flat > _orgBounds`。
- **切图名模糊归一化**：`img_mp_huang1→img_mp_huang`、`img_mp_lan缩放80→img_mp_lan`、`btn_zjm_zc选中→btn_zjm_zc`；只去描述后缀/尾数字且 atlas 必须真有该文件（不同款式 `dz1` 不会误配到 `dz4`）。
- **九宫格经验库**：`rules/grid_db.json` 收录 301 种切图的真实 `sizeGrid`（从 1000+ 已实现 `.lh` 统计），仅当切图被拉伸/压缩时自动套用。
- **重复行/网格 → `List`**：规则排列的兄弟容器自动生成 `List`（`scrollType:2`、`repeatX/Y`、`spaceX/Y`、内联 `itemRender`、挂 `ItemListRenderHandler.ts`），不规则布局保持静态。
- **文本折行**：含换行或文本框明显高于一行 → `wordWrap + fitContent=height`；单行 `fitContent=yes` + 中心锚点。
- **落盘校正**：IDE `createPrefab` 会把 Image 尺寸回退自然尺寸、重算 Box/List 宽高、半像素取整——`build_lh.py` 按 spec 逐节点写回（幂等），并清理场景里残留的临时 `Root*`（不保存场景）。
- **环境自举**：`bootstrap.py` 检查 Python 依赖、自动安装 `lanhu-mcp` fork（仓库自带 `vendor/lanhu-mcp` 源码）、登记 `mcp.json`（改前备份）、提醒登录蓝湖与打开 LayaAir IDE 的 AI/MCP 服务。

## 环境要求

| 依赖 | 说明 |
|---|---|
| Python 3.10+ | `requests`、`pillow`；`numpy` 可选（只影响对比图的像素差指标） |
| Node.js 18+（推荐 22） | 仅 `lanhu-mcp` 登录/自动安装用，生成流水线本身不依赖 Node |
| 蓝湖账号 | 首次用 `lanhu-mcp` 的 `lanhu_login` 登录一次，cookie 存 `~/.lanhu-mcp/cookie.json` |
| LayaAir IDE 3.3+ | 打开目标工程并启用 AI/MCP 服务（`http://127.0.0.1:18090/ai/mcp`）。IDE 是本地 GUI，脚本只能探测与提醒，不能代启动 |

## 安装

```bash
# 1) 放到 WorkBuddy 技能目录（或任意位置，当 CLI 用）
git clone https://github.com/talentyao/laya-ui-from-lanhu.git ~/.workbuddy/skills/laya-ui-from-lanhu

# 2) 体检（只读，不改环境）
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py

# 3) 缺 lanhu-mcp 就自动装 + 登记 mcp.json（改动前备份 ~/.workbuddy/mcp.json）
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --install
```

`bootstrap.py` 的待办清单会告诉你还差什么：`~/.lanhu-mcp/cookie.json` 不存在 → 让助手调用一次 `lanhu_login`；`127.0.0.1:18090` 不可达 → 打开 LayaAir IDE 3.3+、打开工程、启用 AI/MCP 服务。体检通过输出 `全部就绪 ✔`（退出码 0；有待办为 4）。

## 使用

### 一条命令

```bash
python scripts/pipeline.py "https://lanhuapp.com/web/#/item/project/stage?pid=<项目id>&tid=<团队id>&image_id=<设计稿id>" \
  --out-dir pages/activity/package/demo/xxx \
  --names "组 262=RankMainView,组 259=RankRewardView"
```

单画板用 `--name XxxView`；多画板必须用 `--names "画板名=ViewName,..."`（画板名以 `fetch_raw.py` 打印的为准），误用 `--name` 会直接退出（码 2）并列出画板。不知道有哪些画板就先 `--stop-after fetch`。

| 参数 | 说明 |
|---|---|
| `--out-dir` | 相对 `assets` 的输出目录，`.lh` 落在 `assets/<out-dir>/<ViewName>.lh` |
| `--name` / `--names` / `--prefix` | View 命名（PascalCase，惯例以 `View` 结尾） |
| `--project` | LayaAir 工程根；默认 `$LAYA_PROJECT`，否则从当前目录向上找含 `assets/atlas` 的目录 |
| `--work` | 中间产物目录（默认 `./lanhu_out/<out-dir>`）：raw、specs、对比图、缺图清单 |
| `--bg-color` | 根节点底色，如 `#f7ffff`（背景切图缺失/设计稿留白时用） |
| `--no-grid` | 关闭九宫格自动套用 |
| `--stop-after fetch\|specs` | 只跑到某一步，先看画板清单/缺图清单再决定命名 |
| `--suffix` | 追加到文件名（如 `_ai`） |

### 分步（排查或部分重跑）

```bash
python scripts/fetch_raw.py "<URL>" --out work            # 或 --list [--keyword 邮件] 列出项目设计稿 id
python scripts/to_specs.py --raw work --project <工程根> --names "画板A=AView"
python scripts/build_lh.py --specs work/specs.json --out-dir pages/... --project <工程根> [--only 1]
python scripts/render_check.py --specs work/specs.json --out-dir pages/... --project <工程根>
```

`fetch_raw.py` 可选 `--image-id <id>`（链接里没有设计稿 id 时）、`--no-preview`、`--list`。  
`build_lh.py` 依赖 IDE MCP；先跑 `bootstrap.py` 确认在线。`render_check.py` 只读 `.lh` 与 `preview.png`，不需要 IDE。

### 在 WorkBuddy / 智能体里用

`SKILL.md` 写好了编排与汇报模板：贴一个蓝湖链接，智能体会先体检，再取数、确认命名、生成、校验、给对比图与缺图清单。技能可整目录拷给同事，或做成插件包分发。

## 输出说明

| 产物 | 说明 |
|---|---|
| `specs.json` | 内部规格：每个画板 `{index, group, cn, file, origin, tree}`；`tree` 为 Laya `.lh` 同构节点树（Image/Label/Box/List） |
| `specs.missing.md/.json` | atlas 找不到的图层。「疑似漏切图」= 规范前缀（`img_/btn_/bg_/icon_/…`）但工程没有同名切图，需要美术补；「动态/非规范」= 道具 id 层、纯色块、中文默认名，不用管 |
| `check_sheet.png` / `check_NN_side.png` | 离线渲染与设计稿并排对比（左设计稿裁图，右 `.lh` 渲染） |
| `meta.json` / `preview.png` | 设计稿信息与整板预览图 |

**不做的事**：不生成游戏逻辑 TS；不导出切图（只出缺失清单）；按钮暂按 Image 还原外观，公共 prefab（`CommonDialogView`/`IconItem`/`PanelProgressBar` 等）不自动装配；离线渲染里 `List` 各行是同一模板重复（运行时由 `ItemListRenderHandler` 填数据），不是错位。

## 转换规则摘要

- 坐标：Image/Box/List 取左上角；Label 取 bbox 中心 + `anchorX/Y=0.5`；容器 Box 为子节点递归包围盒；子节点相对父；Sketch 自上而下 → `.lh` children 逆序。
- 文本：字号/颜色取 raw `textStyle`（缺省 24 / `#ffffff`）。
- 画板识别：多画板组（类型 `layerSection/groupLayer/group`、约 720×1280）各成一屏；若没有画板组，或画板组之外还有 ≥6 个且超过画板组数 2 倍的可见顶层图层 → 整板按 1 个画板（取 design 名，origin `(0,0)`）。
- 更多细节与故障排查见 [`SKILL.md`](SKILL.md)。

## 开发与测试

```bash
python -m unittest discover -s tests -v     # 离线测试：URL 解析 / raw 提取 / 模糊名 / to_specs 端到端，共 12 例
```

CI（`.github/workflows/ci.yml`）在每次 push 时跑：Python 语法编译、离线单测、文本文件 LF 检查、常见密钥模式扫描。

仓库结构：

```
SKILL.md                     技能说明（智能体编排、规则、限制、排障）
scripts/
  pipeline.py                一条命令全流程
  bootstrap.py               环境体检 / 自动装 lanhu-mcp / 登记 mcp.json / 提醒 IDE
  lanhu_api.py               蓝湖 API 客户端 + Sketch JSON → raw-tree（raw.ts 的 Python 移植 + 平铺画板识别）
  fetch_raw.py               链接 → raw-tree.json / meta.json / preview.png
  to_specs.py                raw → specs.json（+ 模糊切图名 / 九宫格 / 折行 / 缺图清单）
  laya_mcp.py                LayaAir IDE MCP 最小客户端
  build_lh.py                specs → .lh（IDE 建树落盘 + 落盘校正 + VALID 校验 + 清理临时 Root）
  render_check.py            .lh 离线渲染 vs design preview
rules/
  grid_db.json               301 种切图九宫格经验值
  bootstrap.json             可选：内网 lanhu-mcp fork 地址
vendor/lanhu-mcp/            蓝湖 MCP fork 源码（自动安装用）
tests/
  test_offline.py            离线单测
  mcp_stdio_test.mjs         手工冒烟：stdio 握手列出 lanhu-mcp 工具并真实调一次（需已安装）
```

## 已知限制

- 全屏背景默认按节点 bbox 拉伸；切图比设计稿窄（需留白）或需 `y=-160` 偏移时，用 `--bg-color` 补底色，或把该 Image 的 `y/width/height` 写进 `rules/bg_rules.json`（`{切图名: {y, w, h}}`，该 Image 以自然尺寸摆放）。
- 散件平铺且整板宽 > 770 的稿（疑似两屏并排）目前按一块处理会右溢出；先在蓝湖里拆开再转。
- 蓝湖 Sketch JSON 未导出的层（组件内部/位图化浮层）无法生成，只能靠对比图发现。
- `rules/grid_db.json` 是从某款三国题材手游工程统计的，换项目建议重新统计；不复用也能跑，只是少了自动九宫格。
- 九宫格只在切图尺寸 ≠ 节点尺寸时套用；切图本身多态（竖向双帧）的按钮变体不自动识别。

## 致谢与许可

- 依赖 [talentyao/lanhu-mcp](https://github.com/talentyao/lanhu-mcp)（fork 自 [starql/lanhu-mcp](https://github.com/starql/lanhu-mcp)，MIT）完成蓝湖登录与原始数据抓取；`vendor/lanhu-mcp` 保留其原始 `LICENSE`。
- 本项目代码以 MIT 许可发布，见 [`LICENSE`](LICENSE)。
