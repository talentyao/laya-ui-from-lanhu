---
name: laya-ui-from-lanhu
description: 把蓝湖（lanhuapp.com）设计稿链接自动转成 LayaAir 3.x 的 .lh 皮肤文件并落盘到工程：拉取设计稿原始数据 → 解析 720×1280 画板（含顶层浮层归属、散件屏补全）→ 查项目 atlas 切图，缺失的到美术资源目录搜索并补齐到 atlas 同名目录 → 生成节点树（Image/Label/Box/List、九宫格、文本折行）→ 通过 LayaAir IDE MCP 落盘并校验 → 离线渲染与设计稿并排对比，并给出"工程和素材目录都找不到"的缺图提醒。首次启用会要求用户提供项目路径、UI 导出目录名、缺失图片搜索路径。当用户贴出蓝湖链接要求"帮我转成 lh / 生成 UI / 还原这个界面"时使用；需要 Node（lanhu-mcp 登录用）和已打开并启用 AI/MCP 的 LayaAir IDE 3.3+。
agent_created: true
---

# 蓝湖设计稿 → LayaAir `.lh` 皮肤

## 用途与边界

输入：一条蓝湖设计稿链接（`https://lanhuapp.com/web/#/item/project/...?tid=...&pid=...&image_id=...` 或带 `child=` 的 detailDetach 链接）。
输出：`<项目>/assets/pages/<UI导出目录名>/<ViewName>.lh`（每个 720×1280 画板一份），外加缺切图清单与渲染对比图。

只生成 `.lh` 皮肤，不写游戏逻辑 TS。切图**不从设计稿自动导出**：工程 atlas 没有的图层，先去「缺失图片搜索路径」（美术资源目录）里按名查找，命中且开启补图时拷到 `<项目>/assets/atlas/<与导出目录同名>/`；两处都没有的统一写进缺图清单并**在控制台/清单里醒目提醒用户找美术补图**。

## 启用时先收集三项用户配置（写进 `~/.laya-ui-from-lanhu/config.json`，之后自动复用）

技能每次启用/首次使用，**先向用户确认这三项再做别的**（缺什么问什么；用户已提供过就直接读配置）：

| 项 | 字段 | 说明 |
|---|---|---|
| 项目路径 | `--project` / `project` | LayaAir 工程根目录（含 `assets/atlas`） |
| UI 导出目录名 | `--out-dir` / `out_dir` | `.lh` 统一放 `<项目>/assets/pages/<目录名>`；从素材目录补进来的图片统一放 `<项目>/assets/atlas/<同名目录>` |
| 缺失图片搜索路径 | `--asset-search` / `asset_search` | 美术资源导出目录（如 `D:\art\ui_export`），可多个；atlas 找不到的切图按名去这里找 |

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py --project "<项目路径>" --out-dir "<UI导出目录名>" --asset-search "<缺失图片搜索路径>"
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/user_config.py show   # 查看/核对当前配置与解析出的目录
```

## 环境与首次装配（技能启用后先跑一次）

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/bootstrap.py            # 只体检（含用户配置是否齐全）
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

先确认三项用户配置（见上一节；`bootstrap.py --project/--out-dir/--asset-search` 会保存，之后流水线可省略），再确认 View 命名：

1. **UI 导出目录名** `--out-dir`：`assets/pages` 下的目录名（也可给相对路径如 `activity/package/xxx/ui`，或直接给 `assets/pages/...` 下的绝对路径）；缺省取配置 `out_dir`。
2. **View 命名**：PascalCase 且以 `View` 结尾（与工程一致，如 `MailDetailView`）。单画板用 `--name XxxView`；多画板用 `--names "画板名A=XxxView,画板名B=YyyView"`（画板名以 `fetch_raw` 打印的为准，中文带空格要加引号；画板名有首尾空格时映射会自动 trim 匹配）。
3. **补图策略**：默认开（素材目录命中的图拷到 `assets/atlas/<同名目录>` 并直接生成 Image）；只定位不拷贝用 `--no-copy-found` 或 `user_config.py set --no-copy-found`。

### 方式 A：一条命令

```bash
python ~/.workbuddy/skills/laya-ui-from-lanhu/scripts/pipeline.py "<蓝湖URL>" \
  --names "组 259=RankMainView,组 255=RankEmptyView,组 262=RankRewardView,散件屏@2267(img_bj_ptm)=RankServerView"
```

可选参数：`--project`、`--out-dir`、`--asset-search`、`--copy-found/--no-copy-found`、`--work <中间目录>`（默认 `./lanhu_out/<导出目录名>`）、`--bg-color "#f7ffff"`（画板底色留白/背景切图缺失时）、`--no-grid`、`--suffix _ai`、`--stop-after fetch|specs`（先看画板/缺图清单再决定命名）。

### 方式 B：分步（排查或部分重跑时用，脚本都在 `scripts/` 下）

| 步骤 | 命令 | 产物 |
|---|---|---|
| 1 取数 | `fetch_raw.py "<URL>" --out <work>` | `<work>/raw-tree.json`（画板 + 节点树）、`meta.json`（画板 origin/尺寸/节点数）、`preview.png`（整板预览图） |
| 2 转规格 | `to_specs.py --raw <work> --names "..."` | `<work>/specs.json`、`specs.missing.json/.md` |
| 3 落盘 | `build_lh.py --specs <work>/specs.json --out-dir pages/...` | `assets/pages/.../<View>.lh`（IDE 分配节点 id + 落盘校正 + VALID 校验） |
| 4 自检 | `render_check.py --specs ... --out-dir ...` | `<work>/check_NN_side.png`（左设计稿 右 .lh 渲染）、`check_sheet.png` |

没给 `image_id/child` 的链接（只有项目地址）：`fetch_raw.py "<URL>" --list [--keyword 邮件]` 列出项目设计稿 id，再用 `--image-id <id>` 或带 `image_id` 的链接。

## 转换规则（`to_specs.py`，与已验证的军团 13 屏流水线同源）

- **画板识别**（`lanhu_api.py`，移植自 lanhu-mcp 的 `raw.ts` 并增强）：设计稿常见三种组织（可混用）——① 多画板：`board.visible` 下是若干 ~720×1280 的 `layerSection/groupLayer/group`，每个是一屏（宽度接受 650~920，被溢出撑大的 803 宽画板组仍算一屏，建屏时规范为 720×1280）；② 散件平铺：整块 board 就是一屏，图层直接挂在 `board.visible` 下（如 签到福利01、限时礼包）。没有画板组、或画板组之外还有 ≥6 个且超过画板组数 2 倍的可见顶层图层 → 按整板 1 个画板（名字取 design 名，origin 0,0）；③ 多屏排版里某屏没有画板组而是散件：顶层出现整屏大小（≥650×1200）且中心不在任何画板组内的位图 → 补一屏「散件屏@<x>(<位图名>)」。其余挂在 board 顶层的浮层（弹窗/按钮/整屏位图，如邮件的 `组 250`/`btn_com_huangs`/`img_com_kls`）按「中心点到画板矩形的曼哈顿距离 ≤160px」归属到最近一屏，并保持 z 序叠在画板组上方。坐标方言 `bounds > flat > _orgBounds`。PS 位图层（`pixels:true`）打 `pixel` 标记。
- **坐标**：raw 节点是画板内绝对坐标；Image/Box/List 取左上角，Label 取 bbox 中心 + `anchorX/Y=0.5`；容器 Box 取其子节点递归包围盒；子节点相对父。
- **类型**：`text` → Label；`container` → Box；`image/unknown/shape` → 名字清洗后查 `assets/atlas/**` 命中 → Image；**切图名 `btn_` 开头且尺寸 ≥40×30 的生成 `Button`**（`stateNum` 按切图自然高 ÷ 节点高推断：≈2 → 2 态、≈3 → 3 态，如 `btn_com_mzmy` 190×124 放 176×62 → 2 态；`btn_com_huangs` 200×73 → 1 态，统计 `button=N`）；否则查素材搜索目录（见下）；都没有进缺失清单。
- **公共 prefab 自动装配**（`rules/prefab_rules.json`，来自与工程已实现 `.lh` 的比对；prefab uuid 读 `<项目>/assets/<prefab>.meta`，缺 `.meta` 则整条规则不生效、退回原处理）：`bind`——① 同级有 `顶部` 693×124 → 换成 `pages/home/HomeHeadResourceView.lh` 实例（放 `0,0`，吸收 `顶部`）；② 同级同时有 `元宝资源`(h≈43) 与 `铜钱资源`(h≈45) → 换成 `pages/common/CommonTopResItem.lh` 实例（放 `元宝资源` 左上角 +(1,3) → `176,26`，吸收 `元宝资源/铜钱资源/微信关闭`；关闭按钮是运行时胶囊）；`list_items`——平铺行模板 `组 1` 550×153 → List.itemRender 直接用 `pages/limitgift/LimitGiftItem.lh` 实例。落盘后与标准答案同构：`{"_$prefab":"<uuid>","name":"CommonTopResItem","x":176,"y":26}`，统计 `prefab=N`（含列表项 prefab）。
- **顺序**：Sketch 从上到下 → `.lh` children 逆序（下层在前）。
- **List**：两种来源——① 兄弟容器（同名去尾数字）≥2、子节点数相近且排列规则（纵向等高/等距/左对齐，或网格等高数列距均匀）→ `List`；② **平铺散层等距行**（设计稿把每行压成一张 ~550×153 位图、按钮/次数/价格等散落在同层）：同基名+同尺寸+同 x+等距 y 且 ≥3 行 → 以第 1 行内容建 `itemRender`（container 取子节点，位图取自身，并把覆盖范围内 ±12px 的按钮/文本收进模板），`repeatY=行数`、`spaceY=行距-行高`（如限时购 `rowList r1x5 550x793 spaceY=7`，对应工程 `LimitGiftView.giftList repeat(1,6) spaceY=7`）；`scrollType:2`、挂 `ItemListRenderHandler.ts`。行模板若命中 `rules/prefab_rules.json` 的 `list_items`（`组 1` 550×153 → `pages/limitgift/LimitGiftItem.lh`，标准答案 `LimitGiftView.giftList` 的 itemRender 就是它），`itemRender` 直接用该 prefab 实例（带 `width/height` 覆盖，`itemTemplate` 引用它），不再内联行内散层。不规则布局保持静态 Box，不硬凑。
- **文本**：字号取 raw `textStyle.size`，颜色取 raw `textStyle.color`（缺省 24 / `#ffffff`）；单行 `fitContent=yes`、中心锚点；含换行或文本框明显高于一行 → `wordWrap:True + fitContent:height + align:left`（段落按宽度折行）。
- **切图名规范化**：清掉尾空格、` 拷贝 N`、`*NN%`、全角/半角括号缩放描述 `（缩放90）/(缩放90%)`；模糊兜底：去 `缩放NN/透明度到NN%/选中/改色` 描述后缀、去尾数字 ⇒ `img_mp_huang1→img_mp_huang`、`img_mp_lan缩放80→img_mp_lan`、`btn_zjm_zc选中→btn_zjm_zc`、`btn_com_huangs（缩放90）→btn_com_huangs`；`img_llbk_dz1` 这类 atlas 只有 `dz4` 的不会误配。
- **缺失图片搜索与补图**：atlas 找不到时，按名（精确→模糊）在 `asset_search`（递归扫 `.png/.jpg/.jpeg/.webp`，同名优先取 `切片库 > 通用 > 按钮 > 图标 > …`）里找；命中且 `copy_found` 开启 → 拷到 `<项目>/assets/atlas/<导出目录同名>/`，skin 写 `atlas/<同名目录>/<文件名>`，直接生成 Image；命中但未开补图 → 清单「素材库」列标 ✅ 路径；**两边都没有且属「缺素材/位图 / 疑似漏切图 / 整屏拼合位图 / 拼合截图位图」→ 清单顶部「⚠️ 需要补图」+ 控制台 `!! 提醒` 列出名字**（其中整屏/拼合截图位图单独归为「需向美术确认底图」）。图层名里手滑打的空格/重复下划线会先规整再比（`img_jbxt _xbt3` → `img_jbxt__xbt3` → 命中 `atlas/friendjb/img_jbxt_xbt3.png`，统计 `fuzzy=N`，via=`exact-norm`）。
- **乱名层别名**（`rules/name_alias.json`，来自与工程已实现 `.lh` 的比对，按「图层名 + 尺寸」双匹配才生效）：`底`(720×107)→`atlas/common/img_com_yqqhd.png`（39×107 九宫格拉伸）、`返回按钮`(78×52)→`atlas/common/btn_com_fh.png`、`组 266`(288×89)→`atlas/rank/img_phb_mq01b.png`、`全服奖励`(100×107)→`atlas/rank/btn_phb_qfujl.png`（已实现 RankView 节点 btnQf 同款）；生成为普通 Image（统计里 `alias=N`）。
- **整屏/拼合截图位图不降级成切图**：720×1280 的 `图层 N`/`组 N` 这类默认名位图，视觉上是设计稿把整屏已拼好的界面导出成一张图（文字/头像/按钮都烤进图里），归 `整屏拼合位图`；`rules/name_alias.json` 的 `composite_bitmaps` 里按名字+尺寸登记过的区块截图（`未标题-2` 496×428 / 379×328、`组 261` 594×56、`组 1` 550×153 限购整行）归 `拼合截图位图`。名字带 `img_/bg_/btn_…` 规范前缀的整屏位图（`img_gg_bjtu`、`bg_com_mb`）不降级，仍按缺图提醒。
- **纯色块图层** `纯色：e1eef5` → 生成 `Box{ bgColor:"#e1eef5" }`（与工程现有 `RankView.lh` 写法一致，统计 `color=N`），不当缺图。
- **不当作缺图的占位**：位于公共预制体容器内（`顶部` 693×124 = `pages/home/HomeHeadResourceView.lh`，含头像/头像框/钻石/金币/矩形/微信关闭）或整格预制体截图（`组 29` 102×103 = `pages/common/IconItem.lh` 奖励格）→ `预制体占位`；顶部资源条被平铺在顶层的子层（`元宝资源` 157×43、`铜钱资源` 157×45、`微信关闭` 160×60，见 `prefab_parts`）也算预制体占位——这两类已优先被上面的 prefab 装配吸收成真正的 prefab 实例，只有工程缺对应 `.meta` 时才退回占位；`i340051`、`i322401`、`head_i1000_1` 等动态 id → `动态/预制体`；0×0 → `空图层`；这些不计入提醒，只在清单「不算缺图」段落与明细里备查。
- **九宫格**：切图被拉伸/压缩（节点尺寸 ≠ 切图自然尺寸）且 `rules/grid_db.json` 有该切图经验值时自动写 `sizeGrid`（301 种，来自工程 1049 个 `.lh` 的统计）。
- **落盘校正**：IDE `createPrefab` 会把 Image 尺寸回退自然尺寸、把 Box/List 宽高按场景重算、半像素取整、根节点加 `left/right/top/bottom` —— `build_lh.py` 按 spec 逐节点写回（幂等），并清理场景里残留的临时 `Root*`（不保存场景）。spec 里带 `prefab` 的节点走 `scene.instantiatePrefab(uuid,{name},parent)` + 设 `x/y`（列表项再设 `width/height`）+ `syncNode`，落盘即 `{"_$prefab":"<uuid>","name":…,"active":true,"x":…,"y":…,"visible":true}`，与工程里手工摆的 prefab 实例同构。

## 验收与汇报（每次生成完必须给）

- `build_lh.py` 输出 `VALID`/`INVALID` 统计（走 `Laya_ValidateLayaAsset`）。
- 打开（或直接把路径给用户）`<work>/check_sheet.png`：左设计稿、右离线渲染，肉眼核对错位/缺图/折行。离线渲染会把 prefab 实例展开画其内部静态节点（按 `<assets>/**/*.meta` 的 uuid 反查 `.lh`/贴图，`res://` 贴图同样按 uuid 解析，嵌套 prefab 递归、`visible:false` 不画）；prefab 里留给运行时填的默认文案（`Label`/`label`/`Title`）不画。
- 缺切图：`specs.missing.md` 分类——「缺素材/位图」（PS 位图层 `pixel:true` 或 ≥100×100 的中文/默认名大图）、「疑似漏切图」（`img_/btn_/bg_/icon_…` 前缀但 atlas 没有）、「整屏拼合位图 / 拼合截图位图」（720×1280 默认名位图或已登记的区块截图：已把文字/头像烤进图，不是切图）、「预制体占位」（公共预制体/IconItem 等整格截图）、「动态/预制体」（道具/头像 id）、「动态/非规范 / 空图层 / 空容器」；「素材库」列 ✅ 表示素材目录里有（已导入或可用 `--copy-found` 导入）。顶部「⚠️ 需要补图」分两组：**① 缺图，要美术补切图**（缺素材/位图、疑似漏切图）、**② 设计稿给的是整屏/拼合截图位图，需向美术确认底图**。
- **必须转告用户的提醒**：`to_specs` 控制台会打印 `!! 提醒：以下 N 个图层名在工程 atlas 和素材目录 UI 都找不到，需要向美术补图/确认：…`（并注明其中哪几个是整屏/拼合截图位图）；汇报时把这份名单原样（或按重要度）给用户，不要省略。
- 汇报用表格：文件、节点数（img/lbl/box/list/button/prefab/grid/fuzzy/skip）、VALID、缺图 top 项、已知差异（如 raw 里没有的浮层——蓝湖 Sketch JSON 未导出时 preview 有但生成没有，不是 bug）。

## 已知限制（遇到如实说，不要硬编）

- `btn_` 切图已生成 `Button`（含 `stateNum`），但 `Button.ts`/`Reddot.ts` 脚本组件不自动挂；公共 prefab 已能按 `rules/prefab_rules.json` 自动装配：`HomeHeadResourceView`（`顶部` 693×124）、`CommonTopResItem`（`元宝资源`+`铜钱资源` 散件）、列表项 `LimitGiftItem`（`组 1` 550×153 平铺行），落盘为与工程同构的 prefab 实例；其它公共 prefab（`CommonDialogView`/`IconItem` 整格 `组 29`/`PanelProgressBar`/`CommonHeadItem` 等）仍未自动装配，只按 Image 还原外观或标为预制体占位；List 的 itemRender 未命中 `list_items` 规则时仍内联在当前 `.lh`；prefab 实例里运行时才填的内容（头像、道具格、文本）静态 `.lh` 中为空壳，由脚本运行时生成；点击事件、Tab 选中态、红点等交互逻辑不在范围内。
- 全屏背景默认按节点 bbox 拉伸；若切图比设计稿窄（留白）或需 `y=-160` 偏移，用 `--bg-color` 补底色或手工把该 Image 的 `y/width/height` 写进 `rules/bg_rules.json`（`{切图名:{y,w,h}}`，该 Image 以自然尺寸摆放）。
- 设计稿里 `raw` 未导出的图层（蓝图/组件内部层）无法生成，只能靠 preview 对比发现。
- 补图只做按名查找+拷贝，不生成/不切图；素材目录也没有的（如 `img_gg_bjtu`/`bg_com_mb` 这类新版整屏背景、`图层 919`/`图层 573`/`图层 80` 这类整屏拼合位图）只能靠美术重新出图或设计稿切片，会在清单里提醒；生成时这些层被跳过，界面由组件/预制体拼装，整屏背景目前只能沿用工程里旧版切图。
- 散件平铺且整板宽 > 820 的稿（疑为多屏并排但没有任何画板组、也没有整屏位图）目前按一块处理会右溢出；遇到就先用 `--stop-after fetch` 看 `boardSize`，把需要的画板在蓝湖里单独导出/裁剪后再跑。
- 离线渲染里 List 的预览行是同一模板重复（首行文案/序号），真实内容由 `ItemListRenderHandler` 运行时填；不要把它当错位。列表项已是 prefab（如 `LimitGiftItem`）时，静态渲染里看到的是 prefab 模板空壳（道具格/文案运行时才填），与设计稿整行位图的 `mean_abs_diff` 会偏高（限时活动 16.3 → 25.4），不代表结构错；结构以 `.lh` 与标准答案逐节点比对为准。

## 分享给同事

1. 整个 `~/.workbuddy/skills/laya-ui-from-lanhu/` 目录打包，或直接 `git clone` 本仓库到 `~/.workbuddy/skills/laya-ui-from-lanhu`（也可做成 WorkBuddy 插件包）。目录自包含：脚本 + `rules/grid_db.json` + `vendor/lanhu-mcp` 源码。
2. 同事侧首次：解压到自己的 `~/.workbuddy/skills/` → `python scripts/bootstrap.py --install --project "<项目>" --out-dir "<目录名>" --asset-search "<美术资源UI目录>"` → 调 `lanhu_login` 登录蓝湖 → 打开 LayaAir IDE 3.3+ 并启用 AI/MCP。用户配置在各自机器的 `~/.laya-ui-from-lanhu/config.json`，不进仓库。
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
  scripts/  bootstrap.py user_config.py lanhu_api.py fetch_raw.py to_specs.py laya_mcp.py build_lh.py render_check.py pipeline.py
  rules/    grid_db.json（九宫格经验库；可选 bg_rules.json / bootstrap.json）
  vendor/   lanhu-mcp/（蓝湖 MCP fork 源码，用于自动安装与登录）
```
