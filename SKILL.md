---
name: laya-ui-from-lanhu
description: 把蓝湖（lanhuapp.com）设计稿链接自动转成 LayaAir 3.x 的 .lh 皮肤文件并落盘到工程：拉取设计稿原始数据 → 解析 720×1280 画板 → 查项目 atlas 切图 → 生成节点树（Image/Label/Box/List、九宫格、文本折行）→ 通过 LayaAir IDE MCP 落盘并校验 → 离线渲染与设计稿并排对比，同时给出 atlas 找不到的切图清单。当用户贴出蓝湖链接要求"帮我转成 lh / 生成 UI / 还原这个界面"时使用；需要 Node（lanhu-mcp 登录用）和已打开并启用 AI/MCP 的 LayaAir IDE 3.3+。
agent_created: true
---

# 蓝湖设计稿 → LayaAir `.lh` 皮肤

## 用途与边界

输入：一条蓝湖设计稿链接（`https://lanhuapp.com/web/#/item/project/...?tid=...&pid=...&image_id=...` 或带 `child=` 的 detailDetach 链接）。
输出：`assets/pages/<out-dir>/<ViewName>.lh`（每个 720×1280 画板一份），外加缺切图清单与渲染对比图。

只生成 `.lh` 皮肤，不写游戏逻辑 TS。切图**不自动导出**：atlas 里找不到的图层统一列进 `specs.missing.md` 让美术/程序补。

## 环境与首次装配（技能启用后先跑一次）

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py            # 只体检
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --install  # 缺 lanhu-mcp 就自动装 + 登记 mcp.json
```

`bootstrap.py` 自动做四件事：

| 项 | 自动程度 | 说明 |
|---|---|---|
| Python 依赖 | 检查 | 需要 `requests`、`pillow`（对比图用 `numpy`，可选）；缺了按提示 `pip install` |
| lanhu-mcp（fork） | **自动安装** | 技能自带源码 `vendor/lanhu-mcp` → 拷到 `~/.lanhu-mcp/server` → `npm install --legacy-peer-deps` → `npm run build`；并在 `~/.workbuddy/mcp.json` 登记 `lanhu`（改前自动备份）。没有 Node 时提示先装 Node 18+ |
| 蓝湖登录态 | 需人工 | `~/.lanhu-mcp/cookie.json` 不存在时，让用户**调用一次 MCP 工具 `lanhu_login`**（弹系统 Edge 登录，登录一次长期有效）。生成流水线本身直连蓝湖 API，只读这个 cookie |
| LayaAir IDE MCP | **只能提醒** | 探测 `http://127.0.0.1:18090/ai/mcp`；不可达时告诉用户：打开 LayaAir IDE 3.3+ → 打开目标工程 → 在 IDE 里启用 AI/MCP 服务，然后重跑体检。IDE 是本地 GUI，脚本不能代启动；`mcp.json` 里的 `layaair` 地址会自动补登 |

体检全绿（`全部就绪 ✔`）再往下走。MCP 工具在会话里的可见性：`bootstrap` 新登记的 `lanhu` 服务要重开会话才会出现在工具列表里，但**登录之外的步骤都不依赖它**。

## 流水线（一条命令或分步）

先问清/确认三件事，缺什么补什么：

1. **输出目录** `--out-dir`：相对 `assets` 的目录，如 `pages/activity/package/<模块>/xxx`。
2. **View 命名**：PascalCase 且以 `View` 结尾（与工程一致，如 `MailDetailView`）。单画板用 `--name XxxView`；多画板用 `--names "画板名A=XxxView,画板名B=YyyView"`（画板名以 `fetch_raw` 打印的为准，中文带空格要加引号）。
3. **项目路径** `--project`：LayaAir 工程根目录；不传时取环境变量 `LAYA_PROJECT`，再否则从当前目录向上找含 `assets/atlas` 的目录。

### 方式 A：一条命令

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/pipeline.py "<蓝湖URL>" \
  --out-dir pages/activity/package/demo/xxx --names "组 262=RankMainView,组 259=RankRewardView"
```

可选参数：`--project`、`--work <中间目录>`（默认 `./lanhu_out/<out-dir>`）、`--bg-color "#f7ffff"`（画板底色留白/背景切图缺失时）、`--no-grid`、`--suffix _ai`、`--stop-after fetch|specs`（先看画板/缺图清单再决定命名）。

### 方式 B：分步（排查或部分重跑时用，脚本都在 `scripts/` 下）

| 步骤 | 命令 | 产物 |
|---|---|---|
| 1 取数 | `fetch_raw.py "<URL>" --out <work>` | `<work>/raw-tree.json`（画板 + 节点树）、`meta.json`（画板 origin/尺寸/节点数）、`preview.png`（整板预览图） |
| 2 转规格 | `to_specs.py --raw <work> --names "..."` | `<work>/specs.json`、`specs.missing.json/.md` |
| 3 落盘 | `build_lh.py --specs <work>/specs.json --out-dir pages/...` | `assets/pages/.../<View>.lh`（IDE 分配节点 id + 落盘校正 + VALID 校验） |
| 4 自检 | `render_check.py --specs ... --out-dir ...` | `<work>/check_NN_side.png`（左设计稿 右 .lh 渲染）、`check_sheet.png` |

没给 `image_id/child` 的链接（只有项目地址）：`fetch_raw.py "<URL>" --list [--keyword 邮件]` 列出项目设计稿 id，再用 `--image-id <id>` 或带 `image_id` 的链接。

## 转换规则（`to_specs.py`，与已验证的军团 13 屏流水线同源）

- **画板识别**（`lanhu_api.py`，移植自 lanhu-mcp 的 `raw.ts` 并增强）：设计稿有两种组织方式——① 多画板：`board.visible` 下是若干 ~720×1280 的 `layerSection/groupLayer/group`，每个是一屏；② 散件平铺：整块 board 就是一屏，图层直接挂在 `board.visible` 下（如 签到福利01、限时礼包）。没有画板组、或画板组之外还有 ≥6 个且超过画板组数 2 倍的可见顶层图层 → 按整板 1 个画板（名字取 design 名，origin 0,0）。坐标方言 `bounds > flat > _orgBounds`。
- **坐标**：raw 节点是画板内绝对坐标；Image/Box/List 取左上角，Label 取 bbox 中心 + `anchorX/Y=0.5`；容器 Box 取其子节点递归包围盒；子节点相对父。
- **类型**：`text` → Label；`container` → Box；`image/unknown/shape` → 名字清洗后查 `assets/atlas/**` 命中 → Image，否则进缺失清单。
- **顺序**：Sketch 从上到下 → `.lh` children 逆序（下层在前）。
- **List**：兄弟容器去掉尾数字后同名 ≥2 且排列规则（纵向等高/等距/左对齐，或网格等高数列距均匀）→ `List`（`scrollType:2`、`repeatX/Y`、`spaceX/Y`、挂 `ItemListRenderHandler.ts`），首行为 `itemRender` 模板；不规则布局保持静态 Box，不硬凑。
- **文本**：字号取 raw `textStyle.size`，颜色取 raw `textStyle.color`（缺省 24 / `#ffffff`）；单行 `fitContent=yes`、中心锚点；含换行或文本框明显高于一行 → `wordWrap:True + fitContent:height + align:left`（段落按宽度折行）。
- **切图名规范化**：清掉尾空格、` 拷贝 N`、`*NN%`；模糊兜底：去 `缩放NN/透明度到NN%/选中/改色` 描述后缀、去尾数字 ⇒ `img_mp_huang1→img_mp_huang`、`img_mp_lan缩放80→img_mp_lan`、`btn_zjm_zc选中→btn_zjm_zc`；`img_llbk_dz1` 这类 atlas 只有 `dz4` 的不会误配。
- **九宫格**：切图被拉伸/压缩（节点尺寸 ≠ 切图自然尺寸）且 `rules/grid_db.json` 有该切图经验值时自动写 `sizeGrid`（301 种，来自工程 1049 个 `.lh` 的统计）。
- **落盘校正**：IDE `createPrefab` 会把 Image 尺寸回退自然尺寸、把 Box/List 宽高按场景重算、半像素取整、根节点加 `left/right/top/bottom` —— `build_lh.py` 按 spec 逐节点写回（幂等），并清理场景里残留的临时 `Root*`（不保存场景）。

## 验收与汇报（每次生成完必须给）

- `build_lh.py` 输出 `VALID`/`INVALID` 统计（走 `Laya_ValidateLayaAsset`）。
- 打开（或直接把路径给用户）`<work>/check_sheet.png`：左设计稿、右离线渲染，肉眼核对错位/缺图/折行。
- 缺切图：`specs.missing.md` 的「疑似漏切图」行（`img_/btn_/bg_/icon_…` 前缀但 atlas 没有）；「动态/非规范」是道具 id 层/纯色块/中文默认名，不用管。
- 汇报用表格：文件、节点数（img/lbl/box/list/grid/fuzzy/skip）、VALID、缺图 top 项、已知差异（如 raw 里没有的浮层——蓝湖 Sketch JSON 未导出时 preview 有但生成没有，不是 bug）。

## 已知限制（遇到如实说，不要硬编）

- 按钮/公共 prefab（`CommonDialogView`/`IconItem`/`PanelProgressBar`/`HomeHeadResourceView` 等）暂不自动装配，按钮先按 Image 还原外观；点击事件、Tab 选中态、红点等交互逻辑不在范围内。
- 全屏背景默认按节点 bbox 拉伸；若切图比设计稿窄（留白）或需 `y=-160` 偏移，用 `--bg-color` 补底色或手工把该 Image 的 `y/width/height` 写进 `rules/bg_rules.json`（`{切图名:{y,w,h}}`，该 Image 以自然尺寸摆放）。
- 设计稿里 `raw` 未导出的图层（蓝图/组件内部层）无法生成，只能靠 preview 对比发现。
- 不导出切图。atlas 缺的切图需要美术补图后再重跑 `to_specs` + `build_lh`。
- 散件平铺且整板宽 > 770 的稿（如 限时礼包 整板 1431×1280，疑为两屏并排）目前按一块处理会右溢出；遇到就先用 `--stop-after fetch` 看 `boardSize`，把需要的画板在蓝湖里单独导出/裁剪后再跑。
- 离线渲染里 List 的预览行是同一模板重复（首行文案/序号），真实内容由 `ItemListRenderHandler` 运行时填；不要把它当错位。

## 分享给同事

1. 整个 `~/.workbuddy/skills/laya-ui-from-lanhu/` 目录打包，或直接 `git clone` 本仓库到 `~/.workbuddy/skills/laya-ui-from-lanhu`（也可做成 WorkBuddy 插件包）。目录自包含：脚本 + `rules/grid_db.json` + `vendor/lanhu-mcp` 源码。
2. 同事侧首次：解压到自己的 `~/.workbuddy/skills/` → `python scripts/bootstrap.py --install` → 调 `lanhu_login` 登录蓝湖 → 打开 LayaAir IDE 3.3+ 并启用 AI/MCP。
3. 若公司不能访问 npm 公共源，先把 `vendor/lanhu-mcp/node_modules` 打进去，或把 npm registry 配成内网镜像。
4. 换项目：`rules/grid_db.json` 是从某款游戏工程已实现的 `.lh` 统计出来的（301 种切图），换项目/换画风需重新统计；不复用旧表也能跑，只是少了自动九宫格。

## 故障排查

| 现象 | 原因 / 处理 |
|---|---|
| `找不到蓝湖登录态` | 没调过 `lanhu_login`；调一次（Edge 弹出登录） |
| `蓝湖鉴权失败 HTTP 401/403` | cookie 过期，重新 `lanhu_login` |
| `URL 解析失败：缺少 pid / tid` | 链接不是设计稿页；用带 `tid`/`pid` 的 web 链接，或 `--list` 找 id |
| 没识别到画板 | 设计稿不是 720×1280 手机竖屏（如 720×1600）或画板被隐藏/命名成「背景」；看 `fetch_raw` 打印的 board 尺寸 |
| `LayaAir IDE MCP 不可用` | IDE 没开 / 没开项目 / 没启用 AI/MCP 服务（18090 端口） |
| `createNode failed` | IDE 当前场景异常；在 IDE 里切到任意场景后重跑；`build_lh.py` 会先清残留临时 Root |
| 缺图一大片 | 看 `specs.missing.md`；切图确实不在工程里就列给美术，不要伪造 skin |
| npm install 报 `edgesOut` | 已用 `--legacy-peer-deps` 规避；手动装时也要加这个参数 |

## 目录

```
laya-ui-from-lanhu/
  SKILL.md
  scripts/  bootstrap.py lanhu_api.py fetch_raw.py to_specs.py laya_mcp.py build_lh.py render_check.py pipeline.py
  rules/    grid_db.json（九宫格经验库；可选 bg_rules.json / bootstrap.json）
  vendor/   lanhu-mcp/（蓝湖 MCP fork 源码，用于自动安装与登录）
```
