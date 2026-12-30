# laya-ui-from-lanhu

把**蓝湖（lanhuapp.com）设计稿链接**自动转成 **LayaAir 3.x `.lh` 皮肤文件**并落盘到工程：拉取设计稿原始数据 → 解析画板 → 查项目 atlas 切图 → 生成节点树（Image / Label / Box / List、九宫格、文本折行）→ 通过 LayaAir IDE MCP 落盘并校验 → 离线渲染与设计稿并排对比，同时给出 atlas 找不到的切图清单。

它同时是一个 [WorkBuddy](https://www.workbuddy.cn) 技能（`SKILL.md` 驱动智能体编排），也可以脱离智能体当纯命令行工具用。

> 当前版本 **v1.7.0** · 更新记录见 [CHANGELOG.md](CHANGELOG.md)

```
蓝湖 URL ──► fetch_raw.py ──► raw-tree.json / meta.json / preview.png
                                   │
                              to_specs.py ──► specs.json + specs.missing.md
                                   │
                              build_lh.py ──► assets/pages/<导出目录名>/<ViewName>.lh  (+IDE VALID 校验)
                                   │
                             render_check.py ──► check_01_side.png（左设计稿 / 右 .lh 渲染；默认跑）
```

> **完整流程（v1.6.18）**：`pipeline.py` 固定跑 `fetch_raw → to_specs（含 auto_group 视觉分组 + 图片拉伸优先、变形走九宫格（含 prefab overrides 的 bgImg/pbImg 九宫格）+ 行内动态层吸进 item + item 模板合并多个 item 的状态特性（含选中态高亮框并入模板）+ 规则网格优先成 gridList）→ build_lh（落盘校正 + IDE `VALID`）→ render_check（离线渲染 + 并排图 + MAE）→ list_check（List 区域模拟只放 1 个 / N 项静态 item + 非联动叠加层扫描，出 `list_check.md` + `list_NN_<name>.png`）`，v1.3 起功能一个不少，也不提供跳过开关；脚本全跑完约几十秒，出完**必须展示对比图**（`check_sheet.png` / `check_NN_side.png` + `list_*.png`）再汇报，List 区域由模型逐区判定。

## 特性

- **直连蓝湖 API**：只复用 `~/.lanhu-mcp/cookie.json` 登录态，不依赖 MCP 工具是否已注册到当前会话；`tid/pid/image_id` 链接和 `detailDetach` 的 `child=` 链接都支持。
- **自动更新（v1.6.22，模型执行、不写死脚本）**：本目录 `VERSION` 是本地版本事实源；每段对话首次启用技能时，智能体按 `SKILL.md`「自动更新」节查 GitHub `releases/latest` 并与 `VERSION` 比较，有新版本才更新（git clone 且干净 → `merge --ff-only origin/main`；压缩包安装 → 下载新 tag 归档覆盖并备份；有未提交改动不动文件并提示）；脚本不做联网更新。
- **三种排版 + 浮层都能识别**：多画板（`board.visible` 下多个 720×1280 画板组，被溢出撑到 803 宽也算一屏）、散件平铺（整块 board 就是一屏，如签到福利/限时礼包）、散件屏（多屏里某屏没有画板组，靠整屏位图定界，自动补「散件屏@x(位图名)」）；挂在 board 顶层的共享浮层（弹窗/按钮/整屏位图）按距离归属到最近一屏并保持 z 序；坐标方言 `bounds > flat > _orgBounds`。
- **用户配置（启用时收集一次）**：项目路径、UI 导出目录名、缺失图片搜索路径存 `~/.laya-ui-from-lanhu/config.json`；`.lh` 统一落 `assets/pages/<导出目录名>`。
- **缺失图片自动补齐 + 缺图提醒**：工程 atlas 没有的切图，先按「图层名+尺寸」查 `rules/name_alias.json` 认到工程已有切图/预制体/纯色块（`底`/`返回按钮`/`组 266`/`顶部` 等），再按名到美术资源目录递归查找，命中就拷到 `assets/atlas/<与导出目录同名>/` 并直接生成 Image；**真正两边都没有的（缺素材/位图、疑似漏切图、整屏/拼合截图位图）才会进 `specs.missing.md` 顶部「⚠️ 需要补图」和控制台 `!! 提醒`**（其中整屏/拼合截图位图单独归为「向美术确认底图」），预制体/动态道具头像/形状等占位单独归入「不算缺图」。素材库命中的同名图还要过尺寸守卫（见下）；没开 `--copy-found` 时命中的只列入 `specs.missing.md`「素材目录里有、但没有导入工程」节，不拷贝不建节点。
- **切图名模糊归一化**：`img_mp_huang1→img_mp_huang`、`img_mp_lan缩放80→img_mp_lan`、`btn_zjm_zc选中→btn_zjm_zc`、`btn_com_huangs（缩放90）→btn_com_huangs`；只去描述后缀/尾数字且 atlas 必须真有该文件（不同款式 `dz1` 不会误配到 `dz4`）。
- **九宫格经验库**：`rules/grid_db.json` 收录 301 种切图的真实 `sizeGrid`（从 1000+ 已实现 `.lh` 统计），仅当切图被拉伸/压缩时自动套用。
- **重复行/网格 → `List`**：① 规则排列的兄弟容器（含 v1.6.11 规格层 `promote_grids`：≥3 个尺寸相近的 Box 格子排成等距网格→`gridList`，模板合并各格状态特性；v1.6.12 起选中态高亮框并进 item 模板最上层、外壳整块移除，只有提示气泡等外部浮层保留为上层叠加层）；② 平铺散层等距行（每行压成一张 ~550×153 位图、按钮/次数/价格散在同层）——同基名+同尺寸+同 x+等距 y ≥3 行即生成 `List`，以第 1 行（含 ±12px 内按钮/文本）作 `itemRender`，`spaceY = 行距-行高`（`scrollType:2`、挂 `ItemListRenderHandler.ts`）；行模板命中 `rules/prefab_rules.json` 的 `list_items` 时 `itemRender` 直接用工程 prefab 实例（如 `组 1` 550×153 → `LimitGiftItem.lh`），否则内联在当前 `.lh`；不规则布局保持静态。
- **按钮生成 `Button`**：切图名 `btn_` 开头且 ≥40×30 → `Button`，`stateNum` 按切图自然高 ÷ 节点高推断（两态合并图如 `btn_com_mzmy` 190×124 放 176×62 → 2）；竖排两态页签（整图 `120×204` 或局部露出 `120×94`）统一规范到单态 `120×102` 底对齐 + `stateNum=2`；多态按钮上的设计稿文字吸收进 `Button.label` + `labelColors`，不另叠 Label；单态按钮上的文字同样吸收——居中→`Button.label`，偏在可见内容区（切图带透明留白/选中页签药丸）→Button 的子 Label（随按钮移动，v1.6.10）。
- **公共 prefab 自动装配**：`rules/prefab_rules.json` 登记「设计稿特征 → 工程 prefab」（uuid 从 `<项目>/assets/<prefab>.meta` 读）——`顶部` 693×124 → `HomeHeadResourceView.lh`（放 0,0）；`元宝资源`+`铜钱资源` 顶层散件 → `CommonTopResItem.lh`（放 176,26，连同 `微信关闭` 一起吸收）；`组 1` 550×153 平铺行 → List.itemRender 用 `LimitGiftItem.lh`。`build_lh.py` 走 IDE `scene.instantiatePrefab` 落盘，结果与工程里手工摆的 prefab 实例同构（`_$prefab`+`name`+`x/y`+`active/visible`）。
- **自动视觉分组（`to_specs.py` 末尾 `auto_group`，`--no-group` 关闭）**：把视觉上同属一体的兄弟层自动收进 `Box` 组——底板（Image ≤ 画布 15%）吸收压在其上的文字/小图/小角标成「格/卡/气泡」；设计稿用一个托盘容器装多格的（`组 11` 233×103）拆回独立格组；相交 Box 合并（带面积比下限防小卡被大容器吞）；含按钮/预制体的操作行带成组（底栏）；同规格的单行 List 上下等距排列合成一个网格 List（`4×1 + 4×1 → 4×2`，行间夹东西不合并）；浮层组（气泡）按 z 序垫后。`specs.decisions.md` 有「自动分组」节、控制台 `group=N`。
- **模型视觉重分组（`scripts/regroup.py`）**：1:1 落盘渲染后，`outline` 打印每屏大纲（类型/名/绝对 bbox/文本/切图）给模型对着渲染图看；模型写 `regroup_plan.json`（`rename` 语义命名 / `group` 合并松散兄弟 / `ungroup` 拆壳 / `to_list` 把同规格规则排列的多个兄弟组转成 `List`+itemRender），`apply` 改 `specs.json` 后重建。plan 落盘可重放。
- **文本折行**：设计稿已给显式换行 → 硬换行（不设 `wordWrap`、`fitContent=yes`，与工程既有 `.lh` 写法一致）；无换行但框高明显大于一行 → `wordWrap + fitContent=height`；单行 `fitContent=yes` + 中心锚点。`leading` 按引擎语义写**额外行间距**（= 设计稿行距 − 字号，≤0 不写）。
- **离线渲染按引擎语义**：用工程默认字体（`PlayerSettings.defaultFont` → `assets/subset.TTF`），文本框 + `align/valign` + `wordWrap` 折行 + leading 行推进与运行时同口径，并统计 `label_overflow`（放不下文本框的 Label，应为 0）。工程没配 `PlayerSettings.defaultFont` 时按平台找兜底字体（Windows msyh/simhei → Linux wqy-zenhei / Noto CJK → macOS PingFang，都没有再用 Pillow 内置字体），Linux 上同样可跑。
- **素材搜索同名尺寸守卫**：`asset_search` 按名命中的候选要验尺寸——同尺寸 ±20%、等比放大 1.4~4.5（@2x/@3x/@4x 切片）、`btn_` 竖排多态按钮（宽≈节点宽，高=节点高×2/3/4）才导入；同名但对不上的（例：720×1279 背景层「聊天」撞上 4568×2591 的聊天界面拼图）不拷贝、不生成 Image，按缺图记入 `missing.json`（`rejected`）并在 `missing.md` 单列「已拒绝（疑似误配）」。
- **缺失位图从 preview 裁切兜底（`--cover-missing`，默认关）**：设计稿把整屏/整块导出成一张位图（整屏拼合图、PSD 像素层 `图层 1266`/`白色块` 等）且工程 atlas 与素材目录都没有时，从整板 `preview.png` 按画板原点+节点坐标裁出存 `assets/<found-dir>/_pv/` 并生成 Image，让并排图可读；裁出的是设计稿最终画面（文字/头像/按钮已烤进图里），**只作视觉占位、不可上线**。占位图不会留在工程里：不带开关重跑 `to_specs` 自动清理 `_pv/`，`build_lh` 默认拒绝引用 `_pv/` 的 specs（exit 4，对照预览需 `--allow-placeholder`），`render_check` 输出 `placeholder` 计数（交付必须 0）。
- **图片尺寸规则（v1.6.5）**
- **List 使用规则（v1.6.7）**：List 用于滚动与多个动态同类型资源排版（starList）；**List 区域严禁多层叠加**（矩形内有非组内兄弟层→拒绝成 List）；**item 高度可不同**（主图同一张整宽底图 + 连续排布/间隔一致 → 变高纵向 List）；**itemRender 抽独立 `.lh`**（`<View基名>Item.lh`，`itemTemplate` 指向该 prefab 实例；`build_lh.py` 自动建 item 文件并读 uuid）；做成 List 的动态区不看 MAE，非动态区仍与设计稿一致。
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

# 3) 缺 lanhu-mcp 就自动装 + 登记 mcp.json（改动前备份 ~/.workbuddy/mcp.json），同时保存用户配置
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --install \
  --project "E:/workspace/your_client" \
  --out-dir "my_ui" \
  --asset-search "D:/art/ui_export"

# 4) 之后随时查看/修改用户配置
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/user_config.py show
```

**启用时用户必须提供三项**（缺任一项 `bootstrap.py` 退出码 4 并在待办里列出，`pipeline.py` 缺目录名/项目不对时退出码 2）：

| 配置 | 参数 | 约定 |
|---|---|---|
| 项目路径 | `--project` | LayaAir 工程根（含 `assets/atlas`） |
| UI 导出目录名 | `--out-dir` | `.lh` 统一放 `assets/pages/<目录名>`；补进来的图片放 `assets/atlas/<同名目录>`（可用 `--atlas-dir` 改补图目录名） |
| 缺失图片搜索路径 | `--asset-search` | 美术资源导出目录，可多个（多次传或分号分隔）；`--no-copy-found` 可关自动补齐（只定位不拷贝） |

配置存 `~/.laya-ui-from-lanhu/config.json`（每台机器各自一份，不进仓库）。

**更新技能**：本地版本看技能目录的 `VERSION`；在 WorkBuddy / 智能体里由模型按 `SKILL.md`「自动更新」节检查并执行（`git merge --ff-only origin/main` 或下载新 tag 归档覆盖，未提交改动不覆盖）。纯命令行用户手动 `git -C ~/.workbuddy/skills/laya-ui-from-lanhu pull --ff-only`，或重新下载最新 Release 解压覆盖即可（`~/.laya-ui-from-lanhu/` 里的用户配置不受影响）。

`bootstrap.py` 的待办清单会告诉你还差什么：`~/.lanhu-mcp/cookie.json` 不存在 → 让助手调用一次 `lanhu_login`；`127.0.0.1:18090` 不可达 → 打开 LayaAir IDE 3.3+、打开工程、启用 AI/MCP 服务。体检通过输出 `全部就绪 ✔`（退出码 0；有待办为 4）。

## 使用

### 一条命令

```bash
python scripts/pipeline.py "https://lanhuapp.com/web/#/item/project/stage?pid=<项目id>&tid=<团队id>&image_id=<设计稿id>" \
  --names "组 259=RankMainView,组 255=RankEmptyView,组 262=RankRewardView,散件屏@2267(img_bj_ptm)=RankServerView"
```

单画板用 `--name XxxView`；多画板必须用 `--names "画板名=ViewName,..."`（画板名以 `fetch_raw.py` 打印的为准），误用 `--name` 会直接退出（码 2）并列出画板。不知道有哪些画板就先 `--stop-after fetch`。项目路径/导出目录/素材搜索路径默认取用户配置，可省略。

| 参数 | 说明 |
|---|---|
| `--out-dir` | UI 导出目录名（`assets/pages` 下；也可 `activity/package/xxx/ui` 或绝对路径），默认取配置 `out_dir` |
| `--name` / `--names` / `--prefix` | View 命名（PascalCase，惯例以 `View` 结尾） |
| `--project` | LayaAir 工程根；默认取配置 `project`，再 `$LAYA_PROJECT`，再向上找含 `assets/atlas` 的目录 |
| `--asset-search` | 缺失图片搜索目录（覆盖配置，可多次/分号分隔） |
| `--copy-found` / `--no-copy-found` | 素材目录命中的图是否拷入 `assets/atlas/<同名目录>`（默认取配置，默认开） |
| `--work` | 中间产物目录（默认 `./lanhu_out/<导出目录名>`）：raw、specs、对比图、缺图清单 |
| `--bg-color` | 根节点底色，如 `#f7ffff`（背景切图缺失/设计稿留白时用） |
| `--no-grid` | 关闭九宫格自动套用 |
| `--cover-missing` | 缺失位图从 `preview.png` 裁切占位（只用于对照预览、不可上线；不带开关重跑会自动清掉 `_pv/`） |
| `--stop-after fetch\|specs` | 只跑到某一步，先看画板清单/缺图清单再决定命名 |
| `--suffix` | 追加到文件名（如 `_ai`） |

### 分步（排查或部分重跑）

```bash
python scripts/project_facts.py --project <工程根> --out work       # 扫工程 .lh 生成项目事实（可 --refresh / --only 关键字）
python scripts/fetch_raw.py "<URL>" --out work            # 或 --list [--keyword 邮件] 列出项目设计稿 id
python scripts/to_specs.py --raw work --project <工程根> --names "画板A=AView" \
  --asset-search "D:/art/ui_export" --found-dir atlas/<同名目录> --copy-found [--reddot 层名,切图基名]
python scripts/build_lh.py --specs work/specs.json --out-dir pages/<同名目录> --project <工程根> [--only 1]
python scripts/render_check.py --specs work/specs.json --out-dir pages/<同名目录> --project <工程根>   # 默认流水线已含；可单独重跑
```

`fetch_raw.py` 可选 `--image-id <id>`（链接里没有设计稿 id 时）、`--no-preview`、`--list`。  
`to_specs.py` 可选 `--asset-search`（多次/分号分隔）、`--copy-found`、`--found-dir`（导入目录，相对 `assets`，默认 `atlas/_found`）、`--cover-missing`（preview 裁切占位）、`--reddot`（模型复核后指定挂 `Reddot.ts` 的按钮）、`--refresh-facts`、`--no-group`（不让脚本自动分组）。  
`regroup.py outline --specs work/specs.json [--only XxxView] --out work/outline.md` 出大纲；模型写 `regroup_plan.json` 后 `regroup.py apply --specs work/specs.json --plan work/regroup_plan.json`，再重跑 `build_lh` + `render_check`。
`build_lh.py` 依赖 IDE MCP；先跑 `bootstrap.py` 确认在线（specs 引用 `_pv/` 占位图时默认 exit 4，纯对照预览才加 `--allow-placeholder`）。`render_check.py` 只读 `.lh` 与 `preview.png`，不需要 IDE。

### 在 WorkBuddy / 智能体里用

`SKILL.md` 写好了编排与分工：**完整流程**——体检、取数、确认命名 → `to_specs.py` 出底稿与 `specs.decisions.md` → `build_lh.py` 落盘 → `render_check.py` 并排对比；出完直接汇报，长尾复核/逐屏分析只在 dev 模式（`LAYA_UI_DEV=1`）才做。技能可整目录拷给同事，或做成插件包分发。

## 输出说明

| 产物 | 说明 |
|---|---|
| `specs.json` | 内部规格：每个画板 `{index, group, cn, file, origin, tree}`；`tree` 为 Laya `.lh` 同构节点树（Image/Label/Box/List/Button/Prefab） |
| `specs.decisions.md` | 自动装配决策记录（供模型复核）：每个 prefab 实例的触发规则/吸收的层/overrides 字段；每个 Button 的 stateNum、selected 判定依据、是否挂 Button.ts/Reddot.ts，以及「工程里同皮肤有 Reddot 先例」这类提示 |
| `project_facts.md/.json` | 由 `project_facts.py` 扫描工程现有 `.lh` 得到：脚本组件 uuid/使用分布、Button 挂红点的皮肤清单、各公共 prefab 的 uuid/内部子节点 id/使用次数/真实实例 overrides 样例 |
| `specs.missing.md/.json` | atlas（和素材搜索目录）找不到的图层。三类：**缺素材/位图**（PS 位图层 `pixel:true` 或 ≥100×100 的中文/默认名大图）、**疑似漏切图**（规范前缀 `img_/btn_/bg_/icon_/…` 但工程没有）、**整屏拼合位图 / 拼合截图位图**（720×1280 默认名位图或登记的区块截图，文字/头像已烤进图，不是切图，需向美术确认底图）；另有「预制体占位 / 动态预制体 / 动态非规范 / 空图层 / 空容器」等不算缺图的占位。图层名里手滑的空格/重复下划线会先规整再比（`img_jbxt _xbt3` → `img_jbxt_xbt3`）；「素材库」列 ✅ 表示素材目录里有（已导入或可加 `--copy-found`），❌ 无的汇总在顶部「⚠️ 需要补图」（① 要补切图 / ② 拼合截图位图需确认）并在控制台 `!! 提醒` 打印名字；素材库有同名但尺寸/比例对不上的另列「ℹ️ 已拒绝（疑似误配）」节 |
| `check_sheet.png` / `check_NN_side.png` | 离线渲染与设计稿并排对比（左设计稿裁图，右 `.lh` 渲染） |
| `meta.json` / `preview.png` | 设计稿信息与整板预览图 |

**不做的事**：不生成游戏逻辑 TS；不从设计稿自动切图（只在 atlas → 美术资源目录里按名查找并拷贝，两边都没有的列清单提醒）；`Reddot.ts` 不按按钮名猜（工程先例只写进 `specs.decisions.md`，由模型用 `--reddot` 决定）；组件选型、选中态、占位文本填不填等取舍由模型看 `project_facts.md` + `decisions.md` + 渲染对比复核，脚本给默认值与依据但不固化。prefab 实例里运行时才填的内容（头像/道具格/文案）在设计值能对上时已按设计稿写进 `overrides` 方便预览；离线渲染里 `List` 各行是同一模板重复（运行时由 `ItemListRenderHandler` 填数据），不是错位。

## 转换规则摘要

- 坐标：Image/Box/List 取左上角；Label 取 bbox 中心 + `anchorX/Y=0.5`；容器 Box 为子节点递归包围盒；子节点相对父；Sketch 自上而下 → `.lh` children 逆序。
- 文本：字号/颜色取 raw `textStyle`（缺省 24 / `#ffffff`）。
- 画板识别：多画板组（`layerSection/groupLayer/group`，宽 650~920、高 1240~1320，宽 803 这类被撑大的规范回 720×1280）各成一屏；散件屏（顶层 ≥650×1200 的整屏位图、中心不在任何画板组内）补一屏；board 顶层其余浮层按中心点到画板矩形距离 ≤160px 归属最近一屏并按 z 序叠放；无画板组或顶层图层 ≥6 个且超过组数 2 倍 → 整板按 1 个画板。
- 缺失图片：先工程 `assets/atlas/**`（精确→模糊），再 `asset_search` 递归索引（`.png/.jpg/.jpeg/.webp`）；命中且允许补图就拷到 `assets/<found-dir>/` 并生成 Image。素材库命中还要验尺寸——同尺寸 ±20%、等比放大 1.4~4.5（@2x~@4x 切片）、`btn_` 竖排多态（宽≈节点宽，高=节点高×2/3/4）才收，对不上的视为同名误配：不拷贝、记 `missing.json.rejected` 并在 `missing.md` 列「已拒绝（疑似误配）」。
- 更多细节与故障排查见 [`SKILL.md`](SKILL.md)。

## 开发与测试

```bash
python -m unittest discover -s tests -v     # 离线测试：URL 解析 / raw 提取（浮层、散件屏、803 宽）/ 模糊名与括号 / 缺图分类 / 别名与纯色块 / 平铺行 List 与按钮 / 公共 prefab 装配 / 素材搜索导入与提醒 / 自动分组 / 视觉重分组 / preview 裁切兜底与占位拦截 / 素材搜索同名尺寸守卫 / 图片拉伸优先与九宫格 / 透明留白对齐 / 用户配置 / 版本与自动更新契约 / 规则外置契约 / 整屏半幅底图 / 负原点夹取 / 脏 bounds 画板 / 缩放两态按钮 / 通用节点隐藏态，共 95 例
```

CI（`.github/workflows/ci.yml`）在每次 push 时跑：Python 语法编译、离线单测（Ubuntu 上先装 `fonts-wqy-zenhei` 作为渲染兜底中文字体）、文本文件 LF 检查、常见密钥模式扫描。

仓库结构：

```
SKILL.md                     技能说明（智能体编排、规则、限制、排障）
scripts/
  pipeline.py                一条命令全流程
  bootstrap.py               环境体检 / 自动装 lanhu-mcp / 登记 mcp.json / 保存并检查用户配置 / 提醒 IDE
  user_config.py             用户配置：项目路径、UI 导出目录名、缺失图片搜索路径（~/.laya-ui-from-lanhu/config.json）
  lanhu_api.py               蓝湖 API 客户端 + Sketch JSON → raw-tree（raw.ts 的 Python 移植 + 平铺/散件屏/浮层归属）
  fetch_raw.py               链接 → raw-tree.json / meta.json / preview.png
  to_specs.py                raw → specs.json（+ 模糊切图名 / 九宫格 / 折行 / 自动视觉分组 / 素材目录搜图补图与尺寸守卫 / 图片拉伸优先+九宫格 / 透明留白对齐 / 缺图清单与提醒）
  regroup.py                 模型视觉重分组工具：outline 出大纲 / apply 执行 plan（rename/group/ungroup/to_list）
  laya_mcp.py                LayaAir IDE MCP 最小客户端
  build_lh.py                specs → .lh（IDE 建树落盘 + 落盘校正 + VALID 校验 + 清理临时 Root）
  render_check.py            .lh 离线渲染 vs design preview（工程默认字体 + 引擎文本排版语义 + label_overflow 告警）
rules/
  asset_rules.json           目录顺序/前缀/阈值/默认目录（raw、found、work、缓存、跳过目录）
  naming.json                切图名清理/ASCII 化/占位名/保留名/模板名/item 复用命名/默认按钮前缀
  geometry.json              画板尺寸、auto_group/网格/List/留白对齐/按钮选中/构图阈值
  styles.json                按钮 stateNum 推断、默认字号/颜色/标签名
  scripts.json               ItemListRenderHandler/Button.ts/Reddot.ts 组件 uuid 与 scriptPath、扫描正则
  classify.json              缺失图层分类正则/文案/排序/阈值 + missing.md 图例
  render.json                兜底字体候选、离线渲染默认色/字号/深度、FontClip 数字表、List 校验绘制类型
  lanhu.json                 蓝湖 base_url/cookie/UA、画板组与散件屏识别阈值/命名格式
  grid_db.json               301 种切图九宫格经验值
  name_alias.json            乱名/占位层 ↔ 工程已有切图/预制体/动态资源（底/返回按钮/组 266/全服奖励/顶部/组 29=IconItem/元宝资源等顶部散件/道具头像 id/拼合截图位图登记等）
  prefab_rules.json          公共 prefab 自动装配：bind（顶部→HomeHeadResourceView；元宝资源+铜钱资源→CommonTopResItem）、list_items（组 1 550×153→LimitGiftItem）、progress/star_row/cost/icon_item/common_head 阈值
  bootstrap.json             可选：内网 lanhu-mcp fork 地址 + MCP 端点/mcp.json/依赖/安装命令
  bg_rules.json              可选：按切图名指定背景层的 y/w/h（工程自备）
vendor/lanhu-mcp/            蓝湖 MCP fork 源码（自动安装用）
tests/
  test_offline.py            离线单测（95 例）
  mcp_stdio_test.mjs         手工冒烟：stdio 握手列出 lanhu-mcp 工具并真实调一次（需已安装）
```

## 已知限制

- 全屏背景默认按节点 bbox 拉伸；切图比设计稿窄（需留白）或需 `y=-160` 偏移时，用 `--bg-color` 补底色，或把该 Image 的 `y/width/height` 写进 `rules/bg_rules.json`（`{切图名: {y, w, h}}`，该 Image 以自然尺寸摆放）。
- 散件平铺且整板宽 > 820 的稿（疑似多屏并排但没有任何画板组/整屏位图）目前按一块处理会右溢出；先在蓝湖里拆开再转。
- 补图只按名查找+拷贝：素材目录里也没有的新版整屏背景/拼合截图位图（如 `img_gg_bjtu`、`bg_com_mb`、`图层 919`、`图层 573`、`图层 80`）需要美术重新出图或设计稿切片；这些层生成时跳过，整屏背景沿用工程旧版切图。
- 蓝湖 Sketch JSON 未导出的层（组件内部/位图化浮层）无法生成，只能靠对比图发现。
- `rules/prefab_rules.json` 里的 prefab 路径/触发尺寸来自某款工程的标准答案，换项目要么改这份规则（`bind`/`list_items` 里的 `prefab`、`detect`、`name/w/h`），要么删掉它退回占位处理；规则里 prefab 的 `.meta` 不存在会自动跳过。
- 列表项/顶部资源条换成 prefab 后，离线渲染只能画 prefab 的静态壳（运行时才填的头像、道具格、文本为空），与设计稿整行位图的 `mean_abs_diff` 会偏高（限时活动 16.3 → 25.4），结构请对照工程标准 `.lh` 看。
- `rules/grid_db.json` 是从某款三国题材手游工程统计的，换项目建议重新统计；不复用也能跑，只是少了自动九宫格。
- 九宫格只在切图尺寸 ≠ 节点尺寸时套用；公共 prefab 实例的 image overrides（如 `PanelProgressBar` 的 `bgImg`/`pbImg`）同样按「`grid_db` 优先、切图 `.meta` 兜底」写 `sizeGrid`（v1.6.18），不然 prefab 里的图没有默认九宫格会被硬拉伸变形；`btn_` 切图按自然高 ÷ 节点高推断 `stateNum`（≈2/≈3 态），非整倍数的特殊切法识别不到，会退回 1 态。
- 素材尺寸守卫只作用于「素材目录命中 → 是否导入」这一步：已经在工程 `assets/atlas` 里的图走 atlas 精确命中，不再校验尺寸。确认补进来的图不该留时，删掉文件并重跑 `to_specs`（**不要带 `--copy-found`**，否则同尺寸的命中会被再拷回来；被拒的会记进 `missing.md`「已拒绝（疑似误配）」）。

## 动态 UI 与场景隔离

有蓝湖链接即可开始。可选的需求文档用于核对数据量、滚动方向和状态切换。优先看生成目录的 `specs.dynamic.txt`，需要定位细节再查 `specs.dynamic.md` 与 `specs.dynamic.json`。样例预览只模拟设计值，不会向工程写入业务数据。

已有预制体可直接检查，输出目录需已存在。

```bash
python scripts/dynamic_ui.py --project "<工程>" --lh "<已有预制体.lh>" --out "<工作目录>/review"
```

请在 LayaAir 3.3 编辑模式运行。生成期间 IDE 会短暂切换至临时场景，完成后恢复原场景。构建期间请避免手动切换场景。若当前 IDE 无法提供隔离环境，脚本会停止构建。

## 版本要点

完整记录见 [CHANGELOG.md](CHANGELOG.md)。

| 版本 | 要点 |
|---|---|
| v1.7.0 | 商品网格与嵌套奖励列表、编号选择行、动态复核摘要、样例预览、IDE 临时场景隔离。124 项离线测试通过。 |
| v1.6.28 | `props.visible` 对任意节点类型生效（此前只有 prefab 实例支持）：模板里并入的第二种状态层（免费购买文案、折扣角标、已售罄/未解锁遮罩、已领取印章…）默认隐藏，运行时按数据切换；摘星秘藏02 七屏（拍脸图/商店/召唤达标×2/每日任务/排行奖励/登云排行）7 View+7 item 全 VALID，MAE 13.09–19.68；单测 95 例 |
| v1.6.26 | 脏 bounds 画板组识别：Sketch 画板组 bounds 被撑成整板时按子层紧包围盒定屏（右下角对齐整屏，`_tight_box/_stretched_screen`）；秘境冲榜恢复第三屏「排行奖励」`MojinRankRewardView.lh`，三屏+4 item 7 个 `.lh` VALID，MAE 10.82/24.33/12.69；单测 92 例 |
| v1.6.27 | 多态按钮推断补「自然尺寸 vs 节点尺寸等比折算」：被缩放的两态页签（120×204 切图 → 104×87 节点）判 stateNum=2 不再压成重影；战马共鸣 `HeroHorseResonanceView`+3 item 4 个 `.lh` VALID，MAE 25.10；单测 94 例 |
| v1.6.25 | 秘境冲榜实跑修两处通用缺陷：① 整屏底图「半幅美术」（整画布图层配同宽较矮 jpg）按 `canvas_half_fit` 取用、原图尺寸顶对齐不拉伸（`geometry.search_fit.full_canvas`）；② 画板组 `left/top<0` 越过整板边界时 origin 夹到 0，子节点不再整体 +12 右移；两屏实测 MAE 61.53→10.82 / 47.75→12.69（含模型补丁 bgColor/状态隐藏/FontClip/语义命名）；单测 91 例 |
| v1.6.24 | 规则外置收口：业务常量/正则/阈值/文案/平台参数全部进 `rules/*.json`（新增 `naming`/`geometry`/`styles`/`scripts`/`classify`/`render`/`lanhu`，扩展 `asset_rules`/`prefab_rules`/`bootstrap`）；`ts_config.apply_rules` 一次热加载、`--rules <dir>` 顶层键部分覆盖；脚本内不再写死业务 uuid/字体/平台地址；单测 89 例 |
| v1.6.23 | 位图数字条 `FontClip` / prefab 实例隐藏态 `visible:false` / 根 `bgColor` 三类模型可写结构：`build_lh` 透传 prefab `visible`，`render_check` 支持 `FontClip`（按 `sheet` 切字形格画 `value`，`align` 居中）与根 `bgColor` 铺底；秘境冲榜两屏实测 MAE 109.99→34.78、85.13→37.72；单测 86 例 |
| v1.6.8 | 嵌套同行合并：外层行容器 + 内层玩家信息行（行数同/行距同/内层落在外层内）→ 合成单 List（View01 `rowList r1x5 594x604`，不再出 `rowList_2`）；明确「大模型必须参与结构复核」：脚本出事实、模型判结构，认不出由模型 `regroup.py`/改 specs 兜底并回写规则 |
| v1.6.22 | 自动更新（模型执行、不写死脚本）：新增 `VERSION` 作为本地版本事实源；`SKILL.md` 顶部「自动更新」节规定每对话首次启用时模型查 GitHub `releases/latest` 对比 `VERSION`，新版才更新（git 干净快进 / 压缩包备份后覆盖 / 有本地改动不动文件 / 离线不重试 / 更新后 compileall 自检失败回滚）；脚本不联网不改文件；单测 84 例 |
| v1.6.21 | item 模板同屏 + 跨屏共用（`plan_item_reuse`：结构一致的同构 List 模板/散放 Box 共用先登记的 `XxxItem.lh`，不再出 `XxxItem2.lh`）；含 v1.6.19 `IconItem` 语义格（≈102×102 底框+右下数量 → `IconItem` 实例）与 v1.6.20 同屏 item 模板复用；单测 82 例 |
| v1.6.18 | 修复公共 prefab 实例 image overrides 漏写九宫格导致的拉伸形变：`PanelProgressBar` 的 `bgImg`/`pbImg` 被拉宽时补写 `sizeGrid`（`grid_db` 优先、切图 `.meta` 兜底，新增 `_stretch_grid`）；邀请好友稿进度条 56×18→664×18 恢复端头尖角与描边，3 个 `.lh` VALID、MAE 16.16→16.13；单测 79 例 |
| v1.6.17 | 修复变高 List 的 item 模板合并：同基名/同类/同字号同对齐的元素随行高挪位置时记为数据变体，不再重复并进模板（时装天赋详情两屏从 32 节点嵌套重复恢复为 9 节点干净模板，MAE 34.1→30.97，5 屏 VALID）；单测 79 例 |
| v1.6.16 | 可维护性重构（行为零变化）：`to_specs.py` 3629 → 421 行，实现拆到 `ts_config`/`ts_names`/`ts_assets`/`ts_geom`/`ts_layout`/`ts_lists`/`ts_build` 七个模块并保持入口 re-export 兼容；`main`(331)、`auto_group`(278)、`promote_grids`(231)、`make_node`(278)、`convert_children`(130) 全部拆成阶段函数；修复 `AUTO_NODE_IDS` 跨画板 `id()` 复用导致的输出不确定；实测 `specs.json` 逐字节一致、MAE 不变；单测 79 例 |
| v1.6.15 | 代码体检整改（减少写死、保持准确与效率）：项目专属目录顺序/前缀/阈值集中到 `rules/asset_rules.json`（`--rules` 可覆盖），删掉脚本内旧业务皮肤名 fallback 与 4 处重复 `_default_project`（统一到 `scripts/common.py`）；`build_lh.py` 加 IDE 预制体场景守卫，自动避开「不能将预制体加入自身」；单测 75 例、实测 12 `.lh` 数值不变 |
| v1.6.14 | 纠正 v1.6.13：**恢复共用 `Button1/Button2` prefab**（`btn_com_huangs/lans` 仍按 prefab 实例 + `btn.label` override 装配，外层实例由模型语义命名如 `btnCancel/btnConfirm`，避免与 prefab 内部固有 `btn` 重复；单孩子纯 Box 塌缩只作用于脚本生成的纯 Box 容器，不拆共用 prefab）；保留 v1.6.13 的「命名交回模型 + 结构整理」与 `.lh` 语义名，实测 12 `.lh` VALID、单测 71 例 |
| v1.6.13 | 命名交回模型 + 层级整理：`to_specs.py` 不再按文案/皮肤猜语义名（撤掉 `txt_rank`/`txt_attrValue`/`box_color` 这类同构名），只做结构整理（空 Box 删、单孩子纯 Box 组塌缩、Root 唯一纯 Box 外壳拆掉）并把占位名记进 decisions.md「待语义命名」；语义名由模型写 `regroup_plan.json` 经 `regroup.py apply` 落地（`.lh` 名同样用模型给的 PascalCase 语义名，第一版 BreakThrough*View 风格）；（`btn_com_huangs/lans` 取消 plain Button 改动见 v1.6.14）；实测 12 `.lh` VALID、单测 69 例；按钮 plain 方案已由 v1.6.14 撤销 |
| v1.6.12 | 纠正 v1.6.11：选中态高亮框属于 item 内部状态特性、不作 List 叠加层——`promote_grids` 把高亮/光效外壳整块移除、边框子节点平移并进 item 模板最上层（`_shift_spec`）；View03 补丁 `patch_v1612_view03.py` 把 `img_com_djxz` 并进模板 `grp_mp_zi2`；View03 `buffGridList` 与 View06 `gridList` 的叠加嫌疑消失，`list_check` 剩气泡/固定栏可接受（v1612，67 例单测） |
| v1.6.11 | item 模板合并多个 item 的状态特性（`merge_row_variants`：同槽位变体只记账，独有状态元素并进模板，并放在绘制最上层）；规则网格大胆优先成 `gridList`（`promote_grids`：4x2 加成格 / 3x1 选择卡，高亮框拆壳、气泡/外框作上层叠加层；View06 两个网格自动成 List，新出 `View06Item.lh`/`View06Item2.lh`） |
| v1.6.10 | 按钮上的设计稿文字跟着按钮走：单态 `sn==1` 也吸收——文字居中→`Button.label`（`labelColors` 字色三连）；不居中（切图透明留白把节点撑高，如 View01 `btn_bjxt_hynv02` 172×120@-60 的「积分排名」）→Button 子 Label（设计稿坐标、anchor 0.5）；不再留成同级独立 `txt` 被按钮盖住；render_check 画 Button 子节点 |
| v1.6.9 | List 区域校验：`absorb_inside_rows` 把整层落在合并行内的根层动态层（名次徽章/数字/角标）吸进 item；新增 `list_check.py`（模拟只放 1 个 / N 项静态 item + 非联动叠加层扫描，`list_check.md` + `list_NN_<name>.png`）接入 pipeline；模型逐区复核（View03 修正为 `buffGridList` 4×2） |
| v1.6.7 | List 使用规则：禁多层叠加（升星前后两卡+箭头 `gridList` 误用→退成普通 Box）；变高 item（主图同张+间隔一致）→垂直 `rowList`（天赋详情两屏 7 星级条）；itemRender 抽独立 `.lh`（`FashionSkillDetailItem.lh` / `FashionAttrDetailItem.lh`）；动态区不看 MAE |
| v1.6.5 | 图片尺寸规则改为**拉伸优先**：删掉 `pixel_natural_fit` 自然尺寸拟合；拉伸变形（尺寸≠切图自然尺寸）走九宫格 `sizeGrid`；时装 `img_zqmj_kpxz` 194×384 按设计尺寸+九宫格出图（卡区 MAE 25.5→18.8）；出完必须展示对比图 |
| v1.6.4 | 删掉 `--no-check` / `--no-fit` 跳过开关（属于完整流程的一部分，不提供跳过）；`LAYA_UI_DEV=1` 的长尾复核为 dev 专属 |
| v1.6.3 | 出完 `.lh` 后的长尾复核/逐屏分析改为 **dev 模式**专属（`LAYA_UI_DEV=1`，开发打磨技能时用）；实际使用出完汇报即结束 |
| v1.6.2 | 默认全套功能不变，但出完 `.lh`/并排图后直接汇报收工：不再自动逐屏放大分析、手改 specs 追像素偏差、重编重渲染 |
| v1.6.1 | 恢复默认全套：`pipeline.py` 默认跑 `render_check`、`to_specs.py` 的 preview 摆法拟合默认开（v1.3 起功能一个不少） |
| v1.6.0 | 快出优先实验版：默认跳过 `render_check`、拟合改 `--fit` 才开（v1.6.1 已恢复默认全套，开关反向保留） |
| v1.5.9 | 时装稿三修：`pixel:true` 竖排多态页签不再被自然尺寸拟合；切图文件名带空格（`img_zqmj_kpxz .png`）按规整名索引；透明留白素材按内容区 bbox 放行并按「整张素材、内容区对齐节点」摆放 |
| v1.5.8 | 文档版：README 与当前行为对齐（尺寸守卫、未导入清单节、跨平台字体、摆法校正、新参数） |
| v1.5.7 | raw bbox 与素材宽高比差 ≥10% 的图层也做 preview 实测摆法校正（`btn_jdwg` 纵拉溢出）；拟合候选加「等比缩放到节点宽」 |
| v1.5.6 | `render_check` 字体跨平台（Linux CI 修复）：字体候选链 + `_truetype` 兜底，ci.yml 装 wqy-zenhei |
| v1.5.5 | 素材搜索同名尺寸守卫：同名但尺寸/比例悬殊的图（背景层撞上整屏拼图）拒绝导入，记 `rejected` |
| v1.5.4 | preview 占位图 `_pv/` 门禁：不带开关重跑自动清、`build_lh` 遇引用 exit 4、`render_check` 输出 `placeholder` |
| v1.5.3 | 自动分组：同容器同规格单行 List 上下等距 → 合成一个网格 List |
| v1.5.2 | `--cover-missing`：缺失位图从 preview 裁切占位（仅视觉对照，不可上线） |
| v1.5.1 | `pixel:true` 层 raw bbox 不可信时按 preview 实测校正为切图自然尺寸贴靠 |
| v1.5.0 | 自动视觉分组 `auto_group` + 模型重分组工具 `regroup.py`（outline 出大纲 / plan apply） |
| v1.4.x | 公共 prefab 自动装配（Button1/2、IconItem、HomeHeadResourceView、CommonTopResItem、LimitGiftItem…）、stretched 画板组拆分、跨屏副本剔除、prefab 落位 z 序 |
| v1.3.x | 项目事实 `project_facts.py`（脚本出事实、模型做判断）、星条/进度条装配、组件名 ASCII 化、reddot 由模型 `--reddot` 决定 |

## 致谢与许可

- 依赖 [talentyao/lanhu-mcp](https://github.com/talentyao/lanhu-mcp)（fork 自 [starql/lanhu-mcp](https://github.com/starql/lanhu-mcp)，MIT）完成蓝湖登录与原始数据抓取；`vendor/lanhu-mcp` 保留其原始 `LICENSE`。
- 本项目代码以 MIT 许可发布，见 [`LICENSE`](LICENSE)。
