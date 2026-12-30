---
name: laya-ui-from-lanhu
description: 把蓝湖（lanhuapp.com）设计稿链接转成 LayaAir 3.x 的 .lh 皮肤并落盘到工程。分工：脚本只做确定性的活——拉取设计稿原始数据、解析 720×1280 画板、查工程 atlas/素材库、九宫格、缺图清单、扫工程现有 .lh 自动生成「项目事实」（公共 prefab 用法、脚本组件、真实 overrides 样例）、通过 LayaAir IDE MCP 落盘校验、离线渲染并排对比；**组件选型与装配判断由模型来做**（哪些层该换成公共 prefab、哪些按钮挂 Reddot.ts、两态页签的选中态、占位文本填不填），脚本给出默认建议并逐条记账（specs.decisions.md）供模型复核推翻，模型可直接改 specs.json 后重建。当用户贴出蓝湖链接要求"帮我转成 lh / 生成 UI / 还原这个界面"，或问某个 .lh 里的按钮/进度条/头像/prefab 是不是没用对时使用；转换时脚本按几何规则把视觉上同属一体的层自动收进 Box 组（格/卡/气泡/底栏），1:1 还原落盘后由模型用 `regroup.py` 对着渲染大纲从视觉上重新分组、语义命名，并把同规格规则排列的组转成 `List`。需要 Node（lanhu-mcp 登录用）和已打开并启用 AI/MCP 的 LayaAir IDE 3.3+。
agent_created: true
---

# 蓝湖设计稿 → LayaAir `.lh` 皮肤

## 动态 UI 交付（本地开发版）

本地开发版由 Git 提交同步，跳过下文自动更新，避免覆盖尚未发布的改动。无需求文档时直接完成 UI，不向用户索要文档。用户若附需求或口头说明，先摘出显示条件、交互、数据量和互斥状态，标记来源。画板中未出现的业务不能凭经验补造。
每次转换后读 specs.dynamic.md 和 specs.decisions.md，逐屏核对多画板与同类行。相同槽位的数值差异作为数据，互斥状态合并进同一模板并默认只显示一态。结合列表单项和多项模拟图检查状态重置、外部叠层与重复区域。参考字段不等于已绑定业务，禁止复制 runtime UUID。没有同名页面时用同类模块辅助判断，无法证实的功能写入待确认项。
交付时附动态报告和实际验证范围。说明已复用组件、状态、缺图、未决项。将脚本模拟、人工视觉复核与 IDE 实测分别说明。若改过 specs 节点，重新检查公开字段、名称唯一性及动态报告。

## 用途与边界

输入：一条蓝湖设计稿链接（`https://lanhuapp.com/web/#/item/project/...?tid=...&pid=...&image_id=...` 或带 `child=` 的 detailDetach 链接）。
输出：`<项目>/assets/pages/<UI导出目录名>/<ViewName>.lh`（每个 720×1280 画板一份），外加决策记录、缺切图清单与渲染对比图。

只生成 `.lh` 皮肤，不写游戏逻辑 TS。切图**不从设计稿自动导出**：工程 atlas 没有的图层，先去「缺失图片搜索路径」（美术资源目录）里按名查找，命中且开启补图时拷到 `<项目>/assets/atlas/<与导出目录同名>/`；两处都没有的统一写进缺图清单并在控制台/清单里醒目提醒用户找美术补图。

## 自动更新（v1.6.22：模型检查并执行，脚本不写死）

本技能发布在公开仓库 `https://github.com/talentyao/laya-ui-from-lanhu`（Release tag `vX.Y.Z`），**本目录的 `VERSION` 是本地版本唯一事实源**。更新由模型按下面步骤判断和执行，**不要写/调用更新脚本，也不要让脚本在业务入口里联网**：每段对话首次启用本技能时、跑 `pipeline.py` 之前检查一次（同一对话只查一次；离线/失败不重试、不阻塞主流程；用户说「别更新 / 离线」就不查）。

1. **本地事实**：读 `<技能目录>/VERSION`（如 `1.6.22`）；`git -C <技能目录> status --porcelain` 是否有未提交改动；是否有 `.git` 且 `git -C <技能目录> rev-parse --show-toplevel` 就是本目录（= git clone，否则是压缩包/拷贝安装）。
2. **最新版本**：取 `https://api.github.com/repos/talentyao/laya-ui-from-lanhu/releases/latest` 的 `tag_name`（去前导 `v`）；API 限流/不可达时退 `git ls-remote --tags --refs https://github.com/talentyao/laya-ui-from-lanhu.git` 取数字段最高的 tag。按数字段比较（`1.6.9` < `1.6.22`）；**最新 ≤ 本地** → 什么都不做，汇报里也不必提。
3. **有新版本才更新**（先看本地状态，别覆盖别人的改动）：
   - **git clone + 工作树干净 + 当前分支能快进到 `origin/main`**：`git -C <技能目录> fetch origin --tags` → `git -C <技能目录> merge --ff-only origin/main`（Windows 上 git 报 `schannel … failed to receive handshake` 时加 `-c http.proxy="$HTTPS_PROXY" -c http.sslBackend=openssl`，即 `git -c http.proxy="$HTTPS_PROXY" -c http.sslBackend=openssl -C <技能目录> fetch origin --tags`）；合并后读 `VERSION` 核对已到新版本。
   - **压缩包/拷贝安装 + 无本地改动**（没有 `.git`）：先备份 `cp -r <技能目录> ~/.laya-ui-from-lanhu/backup-v<旧版本>`，再下载 `https://github.com/talentyao/laya-ui-from-lanhu/archive/refs/tags/v<新版本>.tar.gz` 解到临时目录，把顶层目录内容覆盖进 `<技能目录>`（用户配置在 `~/.laya-ui-from-lanhu/`，不在技能目录内，不受影响）。
   - **工作树有未提交改动 / 本地领先远端 / detached HEAD / 快进失败**：**不动任何文件**，告诉用户「本技能目录有本地改动（或不在主分支），自动更新已跳过」，给出手动更新方式（`git -C <技能目录> pull --ff-only` 或重新下载 Release 覆盖）。
4. **更新后验收**：`python -m compileall -q <技能目录>/scripts`（时间允许再跑 `python -W ignore -m unittest discover -s <技能目录>/tests`）；失败就回滚（git：`git -C <技能目录> reset --hard <更新前 HEAD>`；压缩包：从备份拷回）。回滚后照旧用旧版继续干活，并把原因告诉用户。
5. **汇报**：更新成功说一句 `技能已从 v<旧> 更新到 v<新>（git 快进 / 覆盖安装）` 即可；已是最新不提；跳过或失败说清原因。更新完直接接着做用户的设计稿，不用请示。

## 完整流程（v1.6.28：没有跳过开关，大模型必须参与，含 List 区域静态模拟校验）

**v1.3 起的功能一个不少，且都是流程必经**：`pipeline.py` 固定跑全套 `fetch_raw → to_specs（含 auto_group 视觉分组 + 图片拉伸优先/变形走九宫格）→ build_lh（落盘校正 + IDE VALID 校验）→ render_check（离线渲染 + 并排对比图 + MAE + placeholder/label_overflow）→ list_check（List 区域：模拟只放 1 个 / N 个静态 item + 扫描画在 List 之上的非联动层，出 `list_check.md` + `list_NN_<listName>.png`）`，并排图与校验数字都产出。**不提供 `--no-check` / `--no-fit` 之类的跳过开关**——这些本就是完整流程的一部分，脚本层面都很快（5 屏约十几秒）。

**大模型必须参与（v1.6.9 重申，本 skill 不是纯脚本）**：脚本只做确定性事实（拉稿/解析/查图/几何/九宫格/落盘/渲染）；**结构语义判断必须由模型做**。每单跑完 `pipeline.py` 后、汇报前，模型至少做这四件（限时，不回到逐像素长尾）：
1. 读 `specs.decisions.md` 与 `regroup.py outline` 的大纲，对着各屏 `check_NN_side.png` 扫一遍**结构**问题：该成 List 的散排/嵌套没成（如 View01 两卡两表叠套）、List 不该成的（多层叠加）、公共 prefab/图标行选型、层级/命名；
2. 程序识别不了的（异形 item、嵌套 List 区域重叠、item 互为包含）**由模型判断并动手**：写 `regroup.py` 计划（rename/group/ungroup/to_list）`apply` 回 `specs.json`，或直接改 `specs.json` 后 `build_lh.py` + `render_check.py` 重建（脚本规则认不出不是理由，模型兜底）；
3. **List 区域必须逐区校验**（v1.6.9）：读 `list_check.md` 并打开每张 `list_NN_<listName>.png`（三栏：设计稿同区域 / 模拟只放 1 个 item / 模拟 N 项静态铺开）——「只放 1 个 item」那栏 List 矩形内若还残留设计稿内容（名次徽章 2/3、名次数字 4/5 这类根层小层），就是**不随 List 联动的静态内容**，运行时滚动/换数据必露馅，必须处理（吸进 item、或整块重组为一个 List）；对 `list_check.md` 列出的嫌疑层逐个判：散落图标/文字=不联动要修；整块固定底栏/浮动提示气泡压住滚动区（如 View01「未上榜」自排名栏、View06 提示气泡 `grp_com_tipsak`）=可接受的固定层，在汇报里写明即可；**选中态高亮框（`img_com_djxz`/`img_zz_rwxz`）不算可接受叠加层（v1.6.12）**——它属于 item 内部状态，必须并进 item 模板最上层（见 4e）；同时反向看**该成 List 的网格/行没成**（v1.6.11 起规则网格 `promote_grids` 会自动成 `gridList`：4×2 加成格、3×1 选择卡等；仍没成的交给模型判）。判定结论写进汇报，必要时直接改 `specs.json` 重建；
4. 规则缺口回写脚本/单测（如 v1.6.8 的叠套同行合并、v1.6.9 的行内动态层吸进 item），下次自动识别。
> 「出完就收工」= 不做像素级逐屏手改/全量回归，**不等于跳过模型结构复核**。

**出完就收工（实际使用默认，最重要，别拖时间）**：`pipeline.py` 跑完（脚本已自动产出 `check_sheet.png` / `check_NN_side.png` / `specs.missing.md` / `specs.decisions.md` / 校验数字）→ **必须把对比图展示给人**（`present_files`：`check_sheet.png` + 各屏 `check_NN_side.png`，方便主人一眼定位问题；这是汇报的一部分，不可省）→ **然后直接汇报结果即结束**。**不要**自动进入逐屏放大（裁剪/拼图/算像素差）、逐图层对位分析、为几像素偏差手改 `specs.json` 再重编重渲染、全量引用复核、跑全套单测/发版之类的收尾长尾——这些正是出完 `.lh` 后耗时最大的部分，实际使用中不需要。只有 ① `INVALID` / `placeholder>0` / `label_overflow>0`，或 ② 画面明显结构错（缺整块、按钮飞出屏、黑屏）才排查；排查也只看对应屏，不逐屏做。

**dev 模式（仅开发/打磨本技能时用，方便自己发现问题）**：环境变量 `LAYA_UI_DEV=1`（或主人明说「dev 模式 / 调技能 / 排查脚本」）时，才在出完 `.lh` 后自动展开长尾复核：逐屏放大 `check_NN_side.png`、扫像素差找偏移、手改 `specs.json` 验证规则、重跑 build/render、全量 verify_refs/单测做回归。dev 模式下发现的问题沉淀进 CHANGELOG/单测/规则，**不要**把 dev 里的额外耗时带回默认流程。

`specs.json` 仍是唯一意图树：`--reddot`、prefab 装错这类**结构性**错误顺手改；几像素偏移**默认不改**，交给人。

## 工作方式（最重要）：脚本出事实，模型做判断

设计稿 → `.lh` 没有唯一解：同一个界面，不同开发对「哪里用公共 prefab、哪里沿用切图、哪个按钮带红点、文本占位填不填」会有不同取舍。本技能**不把取舍写死成规则**，而是：

| 层 | 谁做 | 内容 |
|---|---|---|
| 确定性事实 | 脚本 | raw-tree 解析、atlas/素材库查图、九宫格（`grid_db.json` + 切图 `.meta` 的 `sizeGrid`）、缺图分类、补图导入 |
| 项目通用做法 | 脚本现扫工程 | `project_facts.py` 扫 `assets/pages/**/*.lh`：脚本组件 `_$comp` 的 uuid/scriptPath、Button 挂 Button.ts/Reddot.ts 的真实皮肤清单、各公共 prefab 的 uuid / 内部子节点 id / 使用次数 / **真实实例 overrides 样例**。写进 `<work>/project_facts.md`（摘要）+ `project_facts.json` |
| 默认底稿 | 脚本 | `to_specs.py` 把设计稿转成 `specs.json`（Image/Label/Box/List/Button + 明确的装配：如顶部条→`HomeHeadResourceView`、`<底图>`+`<底图>$bar` 成对→`PanelProgressBar`），并在 **`specs.decisions.md`** 里逐条写明「装了什么、依据是什么、哪些是推断（选中态/整图页签/红点先例）」 |
| 自动分组底稿 | 脚本 | `to_specs.py` 末尾 `auto_group`：底板吸收散层 → 格/卡组、整块托盘拆成独立格、相交 Box 合并、操作行带成组；`tidy` 按阅读顺序排组、浮层（气泡等）垫后。`--no-group` 关闭 |
| **视觉重分组** | **模型** | 1:1 落盘渲染后：`regroup.py outline` 看大纲 + 对 `check_NN_side.png` 判断视觉分组 → 写 plan（`rename/group/ungroup/to_list`）→ `regroup.py apply` 改 `specs.json` → 重跑 3–4（赶时间可跳过，只用脚本 auto_group 底稿） |
| **装配判断 / 复核** | **模型** | 读 `preview.png` / `project_facts.md` / `specs.decisions.md`，对照设计稿检查并**直接改 `specs.json`**（或加 `--reddot` 等参数重跑），再 `build_lh` + `render_check` 看并排图，确认与设计稿一致/符合工程习惯；修不动的细节记进汇报交给人 |

模型必须真正复核的几件事（脚本只给默认值/提示，不替你做主）：

1. **公共 prefab 选型（重点是 `assets/pages/common/` 下的通用组件）**：`project_facts.md` 里列了工程在用的 prefab（`IconItem` 道具格、`SkinItem`、`CommonDialogView`、`CommonHeadItem`、`PanelProgressBar`、`CommonTopResItem`、`HomeHeadResourceView`、`Button1/Button2`、`CostIconText`、`SpineItem`、`HeroHeadItem`…）及真实用法。设计稿里的整格图标/头像/弹窗/进度条/整行礼包，优先按工程惯例换成对应 prefab；`rules/prefab_rules.json` 只是已确认的「设计稿哪几层组合 = 哪个 prefab」分派线索，没覆盖到的由模型看 `facts` 自己决定并写进 `specs.json`。已内置的自动装配（`specs.decisions.md` 逐条记账，可推翻）：

   | 设计稿特征 | 默认装配 | 实例写法（人类惯例） |
   |---|---|---|
   | `btn_com_huangs`（金色主按钮）/ `btn_com_lans`（蓝色次按钮）皮肤 | **`pages/common/Button1.lh` / `Button2.lh` 共用预制体实例**（v1.6.14 纠正 v1.6.13：共用 Button1/2 必须保留；其内部 `btn` 子节点是工程共用 prefab 的固有节点，不是我们生成的重复包装） | `x/y`=按钮中心、`anchorX/Y=0.5`、尺寸与 prefab 根(200×73)相同就不写 `width/height`；文字吸收进 `_$child:[{"_$override":"5wbpev2p","label":"一键上阵","labelSize":28,"labelColors":"#a25e1b,#a25e1b,#a25e1b"}]`；**外层实例名由模型语义命名**（如 `btnCancel`/`btnConfirm`/`btnClaim`），不要再生成 `btn_*` 包装 Box；红点加 `props._comp:[Reddot.ts]`（`--reddot btn_com_huangs`） |
   | 奖励/道具格 ≈102×102（格内=道具图+数量，横/纵等距 ≥2 格） | `List listAward`，`itemRender` 直接是 `IconItem` 实例 | item 只有 `{"name":"IconItem","x":0,"y":0}`（空壳，运行时填）；`repeatX`=列数、`spaceX`=列距−102。入场动画变体才用 `IconTweenItem`（工程 13 处） |
   | **独立单格（不在 List 里）：`img_mp_huang` 底框 + 右下角纯数字数量文本（恰好这两层、≈102×102）**（v1.6.19） | `pages/common/IconItem.lh` 实例 | `x/y`=格子左上角、不写宽高（用 prefab 根 102×102）；实例名随场景语义（如 `rewardBox`/`itemBox`）；空壳，运行时按 itemId 填图标+数量。**框里还有具体道具图 / 概率百分比等第三层的不算**（概率公示 item=`img_mp_huang`+`imgIcon`+`25%` 是已实例化的展示格）；只有底框没数量文本的（时装自选格）也不算；80% 缩放的 82×82 带 tick/高亮状态层的（主界面奖励格）不自动换，由模型判 |
   | **itemRender 模板或散放 Box 与已有 item 模板结构完全一致**（同尺寸同层同属性；**同屏、跨屏都算**，v1.6.21） | **直接共用那份 item 预制体**（先登记者为准：A 屏已建 `XxxItem.lh`，B 屏同结构的 List 模板 / 散放 Box 都指向它；如 `topAwardBox` = `FashionGalaProbItem`、`AttrDescView.rowList` = `FashionGalaSkillDescItem`） | 不新建 `XxxItem2.lh`、不复制节点：同构 List 模板标 `_alias`（该屏不建重复 item .lh，`List.itemTemplate` 指向别处那份）；同构散放 Box 标 `_itemAlias`（落成 `_$prefab` 实例，x/y/w/h=原 Box 矩形、名字保留场景语义名）；结构签名包含子层类型/相对位置/尺寸/文本/皮肤，差一项都不共用 |
   | ≥3 颗等距 `img_com_star`（≤64px，中心同一行） | `pages/hero/item/HeroStarListItem.lh` | 见第 5 条（`starList` + `dcze8sc4` override） |
   | 小货币图标 20~56px + 紧跟右侧的数量文本（`10万/54万`、`1200`） | `pages/common/CostIconText.lh` | `name=costItem`、`x=图标左`、`y=图标中心−20`；overrides `icon.skin`（命中切图时）、`decLb.text/fontSize/color` |
   | 头像、头像框、圆形头像（`CommonHeadItem` 先例：`headItem`） | 由 `bind` 规则吸收周围头像层 | 列表内直接作 `itemRender` |
   | 顶部资源条（`顶部` 693×124 / `元宝资源`+`铜钱资源` 散层） | `HomeHeadResourceView` / `CommonTopResItem` | 见 `prefab_rules.json` |
   | 弹窗底框、`<底图>`+`<底图>$bar`、整行礼包（`组 1` 550×153）、进度条 | `CommonDialogView` / `PanelProgressBar` / `LimitGiftItem` | 同上 |

   **`itemRender` 模板不默认挂 `Reddot.ts`**（工程事实：红点挂在具体按钮/图标上，不在模板根上）；要挂就自己写进 `props._comp`。通用 prefab 的运行时内容（`IconItem` 图标、`Button1` 文案、`SkinItem` spine）静态 `.lh` 里是空壳/设计稿占位，`render_check` 看到的占位壳差异不算错。
2. **脚本组件**：所有 `btn_` 切图生成 `Button` 时自动挂 `Button.ts`（组件 uuid 取自项目事实）。**`Reddot.ts` 不按名字猜**——`specs.decisions.md` 会标出「工程里同皮肤按钮有红点先例 ×n」；由模型决定哪些按钮要红点：重跑时加 `--reddot 层名或切图基名,...`，或直接改 `specs.json` 里对应 Button 的 `props._comp` 追加 `{"_$type":"<Reddot.ts 的 uuid>","scriptPath":"../src/script/prefab/Reddot.ts","text":""}`。红点也可能挂在 Box/Image 上（工程事实 `reddot_on_plain_nodes` 有先例）。
3. **两态/多态按钮与整图页签（按官方经典 UI 规范）**：`stateNum` 必须等于皮肤真实态数（1/2/3），两态皮肤竖直等比切分，上半 up、下半 down，选中态对应 `labelColors` 下标 2（down）。设计稿把两态竖排整图（如 120×204）当一层导出、或只露出局部高度（如 120×94）时，一律规范到**单态尺寸 `120×102` 并底对齐**，`stateNum=2`；整张两层导出标 `selected:true`，局部露出则由 preview 像素比判定当前态。多态按钮上的设计稿文字应吸收进 `Button.label` + `labelColors`/`labelSize`（未选 `#676989`，选中 `#fffdfa` 或设计稿字色），不再叠独立 Label；普通多态按钮的选中态由 preview 像素比对给出（`how` 列写明），模型看 `check_side.png` 确认。**被等比缩放的多态按钮（v1.6.27）**：如两态页签切图 120×204、设计稿节点缩到 104×87——只比 `自然高/节点高`(2.34) 会漏判成单态、把两态压成重影；按 `自然高×(节点宽/切图宽)/节点高`=2.03 判 stateNum=2，节点尺寸保持设计稿值，渲染时按状态切分再缩到节点尺寸。
   **单态按钮（stateNum=1）上的设计稿文字同样属于按钮（v1.6.10）**：文字中心在按钮矩形正中 → `Button.label`（`labelColors` 取设计稿字色三连）；文字偏在按钮可见内容区（如切图带透明留白把节点矩形撑高 60、文字居药丸中：View01 `btn_bjxt_hynv02` 172×120@-60 的「积分排名」）→ 吸成 **Button 的子 Label**（设计稿坐标、anchor 0.5，随按钮移动；工程先例 `ChatItem.jtQzBtn`、`ConquestView.btnStory` 等 36 处 Button 带子节点），严禁留成按钮外同级独立 `txt`（会被按钮切图盖住、不随按钮走）。`render_check` 也画 Button 的子节点；`build_lh.py` 子 Label 走通用 children 写回。
4. **prefab 里的设计值**：静态 `.lh` 里 prefab 实例的运行时内容（进度条 skin/已完成宽度、文本 `15/20`、标题、头像贴图）默认按设计稿填进 `overrides` 方便开发时预览；这靠实例节点的 `_$child: [{"_$override": <prefab 子节点 id>, ...props}]` 表达。想清空某处（让运行时自己填）就删掉对应 override。
5. **多颗星星统一用 `HeroStarListItem`**：工程 30+ 处星条（`project_facts.md` 可查）都用 `pages/hero/item/HeroStarListItem.lh`（内部 `listStar` 是 `List`，`_$id=dcze8sc4`，`img_com_star` 48×48），而不是散排多张星图或把不等星数合并成重复 List。做法是实例带 `anchorX/Y=0.5`、`width/height`（星数总宽/48）、`scaleX/Y`（单星设计尺寸÷48），并用 `_$child` override `dcze8sc4` 设 `repeatX`（星数）、`spaceX`（步长/scale−48）、`width`；升星弹窗惯用名 `curStarList`/`nextStarList`，其余 `starList`。设计稿不等星数的两组（如 4 星 / 5 星）必须是两个独立实例，不能合并成一个 List 重复。
6. **复杂列表项抽成独立 `.lh` + `List`**：底框+星级+多行描述这类复杂行（如天赋/技能效果说明，参考 `pages/lingqi/item/LingqiSkillItem.lh`、`LingqiSkillEffItem.lh` 与 `pages/lingqi/view/LingqiSkillView.lh`）不要逐行静态铺开：先建独立 item `.lh`（运行时字段标 `_$var:true`，底框用九宫格，星条用 `HeroStarListItem`，描述用 `wordWrap+fitContent=height`），再在视图里用 `List`（`repeatX/Y`、`spaceY`、`scrollType:2`、挂 `ItemListRenderHandler.ts`）且 `itemTemplate._$ref` 指向该 item 的 prefab 实例（带 `width/height`）。固定行高取能容纳最多文本行的折中值，逐行不同文本/星数由运行时 `array` 填。
7. **组件名只用 ASCII 标识符**（`^[A-Za-z_][A-Za-z0-9_]*$`，Laya 代码里直接 `view.xxx` 取节点，中文/全角符号没法当属性名）：`to_specs.py` 会先清洗——中文名的 Image/Button 用切图的 ASCII 基名（如 `底`→`img_com_yqqhd`），Label 用 `txt`、容器用 `box` 等兜底占位名、同级重名 `_2`，改名明细写在 `specs.decisions.md`「节点名 ASCII 化」。**模型复核时把这些占位名改成贴切的英文语义名**（参考工程习惯：`card01`、`titleBox`、`skillBox`、`bottomBox`、`txt_name`、`txt_default`、`txt_atk/hp/pdef`、`txt_skillName`、`txt_bonusTitle`、`cardLeft/cardRight`、`skinBonusBox`、`bonusContent`），保留设计稿文本在 `props.text` 里、`name` 不动中文。
8. **从视觉上重新分组、语义命名与 item 化（1:1 还原之后做）**：`auto_group` 只按几何给出第一版分组，名字是 `grp_*`/`box_*` 占位。落盘并看过 `check_NN_side.png` 之后，模型做一次语义重分组：
   - **脏 bounds 画板组（v1.6.26）**：Sketch 画板组 `bounds` 被撑成整板（如 2220×1280）时，按子层递归紧包围盒 `_tight_box` 定内容范围；紧内容在整屏 ±48px 且自身面积 ≥1.5 倍 → 仍认作一屏，屏幕矩形右下角对齐整屏（左/上溢出裁掉）。出稿后先核对整板预览的分段块数（`preview.png` 按列亮度找非背景段）确认主体 UI 数与产物屏数一致，别只信脚本报的 artboards。
   - **整屏底图半幅美术（v1.6.25）**：设计稿整画布位图（如 720×1280）在素材库只有切好的上半幅 jpg（同宽较矮、无 alpha）时照常取用：`canvas_half_fit` 判整画布（≥0.96 画布）且同宽较矮（或同高较窄 ≤0.9 倍）→ 节点按**原图自然尺寸顶对齐**落盘（不拉伸到整画布）；阈值 `geometry.search_fit.full_canvas`；atlas 已有或素材库新拷都认（`--copy-found` 后 `.jpg` 也在 `assets/atlas/<out>/`）。
   - **画板组负原点（v1.6.25）**：画板组 `left/top < 0`（越过整板左/上边界，如 left=-12、宽 732）时，整板预览与游戏屏幕都从 0 起 → origin 夹到 0、子节点坐标 = 整板绝对坐标，越界部分为负坐标自然溢出被裁；不再整体右移 12px。
   - **写死点与模型判断边界（v1.6.24：规则全部集中 `rules/`，脚本只读规则）**：业务常量/正则/阈值/文案/平台参数都在 `rules/*.json`，`ts_config.apply_rules(rules_dir)` 一次热加载（内置 `rules/` 打底，`--rules <dir>` 同名文件**顶层键**部分覆盖）；脚本内不再写死项目 uuid/字体/平台地址/尺寸区间，规则缺项就跳过并记账：
     - `naming.json`（切图名清理/ASCII 化/占位名/保留名/模板名 `itemRender`/item 复用命名/`button_prefix`/占位文案/文本默认字号颜色）
     - `geometry.json`（画板尺寸与标准画板区间、`layout`/`grid`/`lists`/`build`/`regroup` 全部几何阈值）
     - `styles.json`（按钮 `stateNum` 2/3 态推断、标签默认字号颜色与子 Label 名）、`render.json`（兜底字体、画布底色、prefab 展开深度/显示名、占位文案、`FontClip` 数字表、溢出容差、List 校验绘制类型）
     - `scripts.json`（`ItemListRenderHandler`/`Button`/`Reddot` 组件 uuid+scriptPath、扫描正则）、`classify.json`（缺失分类正则/文案/排序/阈值/`missing.md` 图例）
     - `asset_rules.json`（目录顺序/前缀/搜索偏好/默认 raw、found、work 目录/缓存）、`lanhu.json`（蓝湖 URL/cookie/UA、画板组与散件屏识别阈值/命名）、`prefab_rules.json`（公共 prefab 分派与检测阈值）、`name_alias.json`（乱名/占位层别名）、`grid_db.json`（九宫格经验）、`bootstrap.json`（MCP 端点/依赖/安装命令）
     - 语义命名、List 区域判定、固定叠加层是否可接受仍由模型看 `specs.decisions.md` / `list_check.md` 写 plan 或复核结论。
   - **命名契约（v1.6.13，硬规则，别退化）**：语义名**只由模型给**——`.lh` 文件名用 PascalCase 语义名（`--names "组 254=BreakThroughRankAwardView,…"`，禁用 `View01/View02` 这类编号名，第一版就是 `BreakThroughBuffSelectView.lh` 这些）；节点名走 `regroup_plan.json`（如 `footerBar`/`buffBonusBox`/`cellCritUp`/`card01`/`selectBonusBox`）。`to_specs.py` 只做 ASCII 清洗 + **结构性层级整理**（`polish_tree`：空 Box 删、只有一个孩子的纯 Box 组塌缩、Root 唯一纯 Box 外壳拆掉；`--no-tidy` 可关），**不再按文案/皮肤猜语义名**（v1.6.14 同时澄清：`polish_tree` 的「单孩子纯 Box 组塌缩」只针对脚本自己生成的纯 Box 容器，**不动工程共用的 Button1/Button2 等 prefab 内部结构**）（曾产出 `txt_rank`/`txt_attrValue`/`box_color`/`txt_num` 这类满屏同构的「假可读」名，比占位名更读不出结构）；占位名节点登记在 `specs.decisions.md`「待语义命名」清单（路径 + 类型 + 文案/切图线索），看到清单就必须写 plan 改名（`itemRender` 是模板保留名，不改）。
   - `python scripts/regroup.py outline --specs <work>/specs.json --only XxxView --out <work>/outline.md`：每屏大纲（类型/名/相对父坐标/绝对 bbox/文本/切图），对照渲染图看哪些层视觉上是一体；
   - 写 `<work>/regroup_plan.json`：`{"views":[{"file":"XxxView.lh","ops":[...]}]}`。op：`rename{target,name,in?}`（语义名，如 `cellCritUp`/`card01`/`footerBar`/`tipBox`/`buffGridBox`；`in`=父作用域，解决同级同名）；`group{name,members}`（松散兄弟收进新 Box，按原 z 序）；`ungroup{target}`（拆 Box 孩子提级）；`to_list{name,members,item_name?}`（同规格 ±6px 且规则排列的多个兄弟 → `List` + itemRender 模板，挂 `ItemListRenderHandler.ts`）；
   - `python scripts/regroup.py apply --specs <work>/specs.json --plan <work>/regroup_plan.json` → 重跑 3–4（dev 模式长尾复核也走这套）。**分组只改树与命名、不改坐标**；`regroup_plan.json` 落盘保存、可重放（重跑 `to_specs` 后再 apply 一次即可，差异应只剩你改的东西）；拿不准的同类组只 `group` 不 `to_list`（转 List 前确认成员同尺寸、同子结构，如 4×2 的格组、三张选项卡）。

### v1.6.23 模型可手写的三类结构（落盘 + 渲染已支持，脚本暂不自动识别）

> 都是「脚本按图层类型兜底会做错」的场景，出现在 `specs.json` 里直接改节点即可（改完照常 `build_lh` + `render_check`）。

1. **位图数字条 → `FontClip`（不是 `Image`）**：切图本身是 `0-9` 十个字形横排的条（如 `atlas/rank/img_phb_sz01.png` 320×36），设计稿里却只截一个 30×34 的数字层。按 `Image` 落盘会把整条 `0123456789` 压进 30px 变花字。改成 `{"type":"FontClip","props":{"name":"fcRank","x":..,"y":..,"width":63,"height":36,"interval":50,"skin":"atlas/rank/img_phb_sz01.png","sheet":"0123456789","spaceX":0,"spaceY":0,"align":"center","value":"4"}}`——写法照抄工程已有 FontClip（`Act10006RankItem.fcRank` / `RankMyItem.fcRank`：宽 63×36、`interval:50`、`sheet:"0123456789"`、`align:"center"`；`value` 按设计稿里显示的字符填，运行时用 `value`/`skin` 切名次）。`render_check` 会按 `sheet` 把条切成字形格、居中画 `value`。
2. **item 模板的状态变体控件 → `Prefab` 实例带 `"visible": false`**：设计稿多行卡片各是一种行状态（可领取=黄按钮 Button1 / 前往=蓝按钮 Button2 / 已领取=印章图），一个 `itemRender` 只能放一份模板时，把**默认态**控件保持可见，其余状态控件以 `visible:false` 一起并进模板，运行时按行数据切显隐（例：`btnAction` 可见 + `btnGo`(Button2, visible:false) + `imgClaimed`(visible:false)）。`build_lh` 会把 prefab 实例的 `visible` 写进 `.lh`（`active/visible` 缺省即可见）；**v1.6.28 起普通节点（Image/Label/Box/Button…）同样落盘 `props.visible`**：`false` → `visible:false`、`true` → 去掉已有 `visible:false`、不写不动——模板里并入的第二种状态层（免费购买文案、折扣角标、已售罄/未解锁遮罩、已领取印章…）默认隐藏，静态只呈现默认态；`render_check` 跳过 `visible:false` 的节点。
3. **大背景缺图 → 根节点 `bgColor` 兜底**：`bg_*` 整屏底图在 atlas/素材库都没有时，根节点写 `"bgColor": "#rrggbb"`（取设计稿 preview 里非图案区域的底色，如榜类页 `#f7fffe`），避免渲染成黑底；汇报里仍要把缺的底图列进缺图清单，**不要**拿素材库里尺寸对不上的同名半截图充数。

### 改 `specs.json` 的格式速查

`specs.json` 就是 `build_lh.py` 的输入（`[{index, file, tree}, ...]`），可直接编辑：

```jsonc
// 普通节点
{"type": "Button", "props": {"name":"btn_x","x":..,"y":..,"width":..,"height":..,"skin":"atlas/..png",
  "stateNum":2,"selected":true,"label":"","labelSize":24,"labelColors":"#56596b,#56596b,#56596b",
  "_comp":[{"_$type":"<Button.ts uuid>","scriptPath":"../src/script/Button.ts"}]}}
// prefab 实例
{"type": "Prefab", "prefab": "<uuid>", "prefab_path": "pages/common/PanelProgressBar.lh",
 "props": {"name":"bar","x":11,"y":115,"width":100,"height":18},
 "overrides": [{"_$override":"<子节点id>","skin":"atlas/bag/progress_bbdj_di.png","width":100,"height":18,"useSourceSize":false}, ...]}
```

`_$override` 的 id 来自 prefab 自身 `.lh`（`project_facts.md` 展开里有，或看 `<项目>/assets/<prefab>.lh`）。改完只要重跑第 3、4 步，不用重跑 `to_specs`。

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

## 流水线（分步，脚本都在 `scripts/` 下）

先确认 `--out-dir` 与 View 命名：PascalCase 且以 `View` 结尾；单画板 `--name XxxView`，多画板 `--names "画板名A=XxxView,画板名B=YyyView"`（画板名以 `fetch_raw` 打印为准；带尾空格的画板名与去空格后同名画板并存时——如「官职晋升 」「官职晋升」——写成两个键 `"官职晋升 =A,官职晋升=B"`，先按原名精确命中再退回 trim/clean；多个画板映射到同一 View 名时后面的自动加 `_2`）。

| 步骤 | 命令 | 产物 |
|---|---|---|
| 0 项目事实 | `project_facts.py --project <P> --out <work> [--refresh] [--only 关键字] [--detail N]` | `<work>/project_facts.md`（项目惯例摘要）、`project_facts.json`。扫一次缓存于 `~/.laya-ui-from-lanhu/cache/`；改了工程后可 `--refresh` |
| 1 取数 | `fetch_raw.py "<URL>" --out <work>` | `raw-tree.json`、`meta.json`、`preview.png` |
| 2 底稿 | `to_specs.py --raw <work> --names "..." [--reddot a,b] [--refresh-facts] [--no-group] [--asset-search <dir> --copy-found --found-dir atlas/<目录>] [--cover-missing]` | `specs.json`（含自动几何分组）、`specs.decisions.md`（含「自动分组」「preview 裁切占位」节）、`specs.missing.json/.md` |
| 3 落盘 | `build_lh.py --specs <work>/specs.json --out-dir pages/... [--allow-placeholder]` | `<项目>/assets/pages/.../<View>.lh`（VALID 校验）；specs 引用 `_pv/` 占位图时默认 **exit 4 拦截**（纯对照预览加 `--allow-placeholder`） |
| 4 自检 | `render_check.py --specs <work>/specs.json --out-dir pages/...` | `<work>/check_NN_side.png`（左设计稿 右 .lh 渲染）、`check_sheet.png`；每屏统计含 `placeholder`（交付必须 0） |
| 5 复核 | **模型**：读 `project_facts.md` + `specs.decisions.md` + 看 `check_sheet.png`，改 `specs.json`（或 `--reddot` 重跑 2），重复 3–4 | 决策落实、并排图对齐、`label_overflow=0` |
| 6 视觉重分组 | **模型**：`regroup.py outline` → 写 `regroup_plan.json` → `regroup.py apply` → 重跑 3–4 | 语义化命名、按视觉重新分组、同类组 `to_list`；plan 落盘可重放 |

`pipeline.py "<URL>"` 是 1→4 的一条命令快捷方式（可选 `--project --out-dir --asset-search --copy-found/--no-copy-found --cover-missing --work --bg-color --no-grid --suffix --stop-after fetch|specs`），适合常规稿先跑通再复核；**交付前仍要做第 5 步**。

没给 `image_id/child` 的链接：`fetch_raw.py "<URL>" --list [--keyword 邮件]` 列出设计稿 id，再用 `--image-id <id>` 或带 `image_id` 的链接。

## 底稿规则（`to_specs.py`，确定性部分；判断部分见上）

- **画板识别**（`lanhu_api.py`）：设计稿常见三种组织（可混用）——① 多画板：`board.visible` 下若干 ~720×1280 的 `layerSection/groupLayer/group` 各是一屏（宽 650~920）；② 散件平铺：整块 board 即一屏；没有画板组、或画板组之外还有 ≥6 个且超过画板组数 2 倍的可见顶层图层 → 按整板 1 个画板；③ 多屏里某屏无画板组而是散件：顶层出现 ≥650×1200 且中心不在任何画板组内的位图 → 补「散件屏@<x>(<位图名>)」。顶层浮层（弹窗/按钮/整屏位图）按「中心点到画板矩形的曼哈顿距离 ≤160px」归属最近一屏，保持 z 序叠在画板组上方。**被撑大的画板组**（组内嵌了别的画板整组，bbox 远大于 720×1280，如过关斩将2 的 `组 7` 2921×1607）：中心虽落在邻屏范围内，但按自身 left/top 仍单独建一屏（720×1280），不并进邻屏；**跨屏嵌套副本**：某屏图层树里出现与另一屏顶层屏组同 bbox（±12px）的成组图层（`layers` 非空）一律剔除，避免 `组 10` 里混进 `组 7` 主界面（只认出成组图层，屏内整屏背景位图不剔）。坐标方言 `bounds > flat > _orgBounds`；PS 位图层打 `pixel` 标记。宽 >720 的屏组不硬裁（`组 277` 720×1572 仍整组一屏）。
- **坐标**：raw 是画板内绝对坐标；Image/Box/List 取左上角，Label 取 bbox 中心 + `anchorX/Y=0.5`；容器 Box 用自身矩形，自身矩形明显畸大（Sketch 编组 bounds 写成整板，如 5198×2584）或子层越界时退回子节点递归包围盒（面积比 >2.5 倍即视为畸大）；子节点相对父。**与画板矩形完全无交集的顶层编组**（别的屏的弹窗被塞进本画板图层树）丢弃并在输出里注明。**空/零尺寸容器**（无子节点或宽/高 ≤0，如 `组 271 拷贝` 0×0）不参与 extent、不进节点树（否则会在 `collect(cx,cy)` 落成孤儿节点污染外层坐标）。
- **公共 prefab 自动装配**（`rules/prefab_rules.json` 的 `buttons/star_row/cost/icon_item/bind/list_items`；prefab 的 uuid 从 `<assets>/<prefab>.meta` 读，缺 meta 跳过）：`btn_com_huangs/btn_com_lans` → `Button1/Button2`（文字吸收进 `btn.label` override、`anchor 0.5`）；小图标+紧邻数量 → `CostIconText`；≥3 颗等距 `img_com_star` → `HeroStarListItem`（按单星中心分行聚类，`scale`=单星÷48、`spaceX`=步长÷scale−48）；≈102×102 奖励格等距排列 → `List listAward` + `IconItem` itemRender；**独立单格语义识别（v1.6.19，`ts_build.icon_itemize`，整个单位树后序遍历）**：Box ≈102×102 且**恰好两层**=铺满格子的 `img_mp_huang` 底框 + 右下角（bbox 中心 ≥0.6w/≥0.6h）纯数量文本（`^\d+(\.\d+)?[万亿]?$`）→ 整格换成 `IconItem` 实例（x/y=原 Box 左上角、不写宽高）；三层及以上（框+道具图+概率%）、只有框、带状态遮罩的都不命中 → 概率公示展示格保持静态 Box / itemRender（模型复核确认）。阈值/底框名/文案正则在 `prefab_rules.json` 的 `icon_item.frame/count_re/pos`；**item 模板共用（v1.6.21，`ts_build.plan_item_reuse`，`to_specs.main` 里全部画板建完后统一跑）**：给每个 item 的子层算结构签名 `_spec_sig`（名字无关，只看类型/相对位置/尺寸/文本/皮肤/组件），键 =「item 宽高 + 子层签名元组」。① 按画板顺序登记所有 `List.itemRender` 模板：键首次出现 → 命名 `<UnitStem>Item`/`Item2…` 写 `_itemName`；键已出现（**同屏别的 List 或别的屏**，先登记者为准）→ 模板标 `_alias:<已有 item 名>`，该屏不再建重复 item `.lh`，`build_lh` 直接把它的 `List.itemTemplate` 指向别处那份；② 整棵树里任何非保护的普通 Box 命中已登记键 → 换 `{"type":"Prefab","_itemAlias":<item 名>,"props":{name,x,y,width,height}}`，`build_lh._resolve_item_refs` 在 item 建完后解析成 `_$prefab` 实例。不生成 `Item2/Item3` 重复预制体、不跨屏复制节点（如 `topAwardBox` = `FashionGalaProbItem`、`AttrDescView.rowList` = `FashionGalaSkillDescItem`）。顶部/元宝资源/`组 1` 行模板 → `HomeHeadResourceView`/`CommonTopResItem`/`LimitGiftItem`。`bind` 类（弹窗等）吸收周围层时：被吸收层名允许带数字后缀（`img_com_djkbqygb1/2/3` 都归 `CommonDialogView`，按 `clean_name+数字` 全匹配）；prefab 实例落位按该组**全部成员（触发/匹配/吸收）的 z 序最低者**（否则触发层在底层时整个 prefab 会被画到列表/内容之上盖住它们）。
- **类型**：`text`→Label；`container`→Box；`image/unknown/shape`→名字清洗查 `assets/atlas/**`→Image；**`btn_` 开头且 ≥40×30 → Button**（`stateNum` 按「切图自然高÷节点高」或「切图自然高×(节点宽/切图宽)÷节点高」推断，±0.25 内取 2/3——后者管被设计稿等比缩放的两态页签，如 120×204 切图配 104×87 节点；竖排两态页签整图/局部露出均规范到单态尺寸贴底、官方 `stateNum=2`；多态按钮选中态由 preview 像素比判定，按钮范围内文本吸收为 `Button.label`+`labelColors`）；否则查素材目录→命中可 `--copy-found` 导入；都没有进缺图清单。
- **顺序**：Sketch 从上到下 → `.lh` children 逆序（下层在前）。
- **List**：① 兄弟容器（同名去尾数字）≥2 且排列规则（纵/横向等高等距对齐，或网格）→ List + `ItemListRenderHandler.ts`；② **平铺散层等距行**（每行压成 ~550×153 位图、按钮/次数/价格散落同层）：同基名同尺寸同 x 等距 y ≥3 行 → 以第 1 行建 `itemRender`（±12px 内的按钮/文本收进模板），`repeatY=行数`、`spaceY=行距-行高`；行模板命中 `list_items`（`组 1` 550×153 → `LimitGiftItem.lh`）时 `itemRender` 直接用该 prefab 实例并填文本 overrides。不规则布局保持静态 Box。平铺行细节：伴生层（同行按钮/文本/底框）必须**整层落在行带内**（左右 ±10、上下 ±6）才收进模板，组去重按面积大到小（带底框的整行优先，行锚点被占用则丢弃另一组）；非 anchors 的 `flat_extra`（其它行的伴生层）不生成独立节点，只留第 1 行模板 + 列表。①的兄弟容器同组还要求**同尺寸**（宽高各自 ±max(6px,10%)）：同名归并会把 `组 288`（单格 104×107）和 `组 11`（整块双格槽 233×103）算成一组生成错位网格并吞掉灰槽，不同尺寸不成 List。
- **文本**：字号/颜色取 raw `textStyle`（缺省 24 / `#ffffff`）。单行：`fitContent=yes` + `align=center` + `valign=middle` + 中心锚点。**设计稿已给显式换行（`\r`/`\n`）→ 硬换行**：不设 `wordWrap`，`fitContent=yes`、`align` 取设计稿（与工程 `lockLb「开服00天\n解锁」` 等 11 处人类写法一致）——设了 `wordWrap` 引擎会按框宽二次折行（`20-10` 在工程字体 `subset.TTF` 下宽 71px > 框宽 69px，会被拆行撑高溢出格子）。无换行但框高 > 字号×1.75 → `wordWrap + fitContent=height + align:left/center`。**`leading` 是额外行间距**（引擎行推进 = 行高 + leading；CSS `lineHeight = leading + fontSize`），设计稿/PSD 的 leading 是行距 → 换算 `round(psd_leading) - 字号`，>0 才写（26 号字 + 行距 28 → `leading:2`）。
- **自动分组（`auto_group`，`--no-group` 关闭）**：转换末尾把视觉上同属一体的兄弟层收进 `Box`（名 `grp_<基名>`），记在 `specs.decisions.md`「自动分组」节、控制台 `group=N`：
  - A 底板吸收：`Image`（面积 ≤ 画布 15%）吸收压在其上的散层（文本/小图/小 Box，与其相交且自身面积更小）；只允许**最上层**盖住它的底板吸收（被气泡底压住的格子文字归气泡，不被格子吸走）；
  - B1 单孩子 Box 壳塌缩（孩子贴 0,0 且同尺寸）用孩子替换；B2 散装托盘（Box 孩子全是自动小组、互不相交、面积比 ≤1.6）拆开提级——设计稿用一个容器装了多格（`组 11` 233×103 装两格）时还原成独立格组（跨层靠全局 `AUTO_NODE_IDS` 追踪）；
  - C1 相交 Box 合并（相交 ≥ 较小者 60% 且 `min(面积比) ≥ 0.5`，防小卡片被大容器吞并）；C2 操作行带：散层上下/左右间隙 ≤12 连成块、块内含 Button/Prefab 才成组（底栏「剩余次数+取消+确认」；标题+分割线不收）；
  - D 单行 List 合成网格：同一父容器里同规格的单行 List（同 x、同宽、同列数、同列距、同 itemRender 模板）上下等距排列 → 合成一个网格 List（`repeatY`=行数、`spaceY`=行距−格高）；行间夹着别的兄弟（标题/按钮等）不合并，包含整体的底框不算夹。设计稿把每行单独编组（`组 11217`）或一行散一层时会拆成 `listAward` + `listAward_2`，此步合成工程惯例的一个 `4×2` 面板（`激活战令` `rowList→itemRender→listAward r4x2 spaceY=7`）；
  - `tidy`：自动小组按阅读顺序（`round(y/8), x`）排列，压在别的兄弟之上的浮层组（气泡等）垫最后；屏外残层先裁（`extent` 下沿 ≥1280 或整体在屏上方 → 丢，`组 277` 720×1572 → 720×1280）。
- **切图名规范化**：去尾空格、` 拷贝 N`、`*NN%`、括号缩放描述；模糊兜底去 `缩放NN/透明度到NN%/选中/改色`、尾数字（`img_mp_huang1→img_mp_huang`、`btn_zjm_zc选中→btn_zjm_zc`）；不误配不同款式（`img_llbk_dz1` 不配 `dz4`）。
- **缺失图片搜索与补图**：atlas 找不到时按名（精确→模糊）在 `asset_search`（递归 `.png/.jpg/.jpeg/.webp`，同名优先 切片库 > 通用 > 按钮 > 图标）找；命中且 `copy_found` 开 → 拷到 `<项目>/assets/atlas/<导出目录同名>/`，skin 写 `atlas/<同名>/<文件名>`；**同名尺寸守卫（防误配）**：命中候选要验图片尺寸和设计稿节点对不对得上——同尺寸 ±20%、等比放大 1.4~4.5（@2x/@3x/@4x 切片）、`btn_` 宽≈节点宽且高为节点高的 2/3/4 倍（竖排多态按钮）；对不上的（如 720×1279 背景层「聊天」配到 4568×2591 聊天界面拼图）不导入不拷贝，按缺图算，`specs.missing.md` 单列「ℹ️ 素材目录有同名图但尺寸/比例对不上，已拒绝（疑似误配）」、控制台 `!! …已拒绝`；`specs.missing.md` 分类：缺素材/位图、疑似漏切图、整屏拼合位图/拼合截图位图、预制体占位、动态/预制体、动态/非规范、空图层、空容器；顶部「⚠️ 需要补图」两组：① 要美术补切图 ② 设计稿给的是整屏/拼合截图需向美术确认底图。**`--cover-missing`（默认关）**：atlas 和素材目录都没有的位图（整屏拼合图、PSD 像素层 `图层 1266`/`白色块`/`bg_*` 等）不跳过，改从整板 `preview.png` 按 (画板原点+节点坐标) 裁出、存 `<项目>/assets/<found-dir>/_pv/_pv_<名>_<W>x<H>_<md5前8>.png` 并生成 Image（裁剪限制在画板矩形内；`covered` 写进 `missing.json`，`missing.md` 单列「已用 preview 裁切兜底」，`decisions.md` 记「preview 裁切占位」）。**裁出来的是设计稿最终画面（字/头像/按钮都烤在图里），只用于视觉对照/占位，不可直接上线**；这是设计稿资源新旧/扁平化不齐时让并排图可读的兜底，正式交付要美术补切图后去掉开关重跑。**占位图不许留在工程里**：不带 `--cover-missing` 重跑 `to_specs` 会自动删掉 `assets/<found-dir>/_pv/`（控制台 `清理上次 --cover-missing 留下的 preview 占位图: N 张`）；`build_lh` 发现 specs 引用 `_pv/` 默认 exit 4 拦截（只做对照预览显式加 `--allow-placeholder`，落盘后仍会再提示一次）；`render_check` 每屏统计 `placeholder` 数，**交付版本必须 `placeholder=0`、且 `assets/atlas/<导出目录>/` 下没有 `_pv/` 目录**。
- **透明留白素材 / 文件名带空格**：切图四周有透明留白、内容区才是设计稿图层（如卡牌名字底 `img_wjsz_szkpmzd.png` 162×245 只有底部 160×60 有像素，图层 160×60）：尺寸守卫按 alpha 外接框放行（`_bbox_fit`），摆放 = 整张按自然尺寸放、内容区左上对齐节点 (x,y)（`162×245@178,906`；素材库导入与已在 atlas 两条路径同逻辑，幂等；`decisions.md` 记 `整张素材 …`）。门控：确有留白 + 内容区尺寸与节点 ±20% + 整张与节点宽高比差 ≥10%（普通不透明图、宽高比一致的带留白图不触发，不抢九宫格拉伸）。切图文件名手滑多打的空格（`img_zqmj_kpxz .png`）索引按规整名再登记一份，图层名带尾空格也命中，skin 保留真实文件名。
- **乱名层别名**（`rules/name_alias.json`，图层名 + 尺寸双匹配）：`底`(720×107)→`img_com_yqqhd`、`返回按钮`(78×52)→`btn_com_fh`、`组 266`(288×89)→`img_phb_mq01b`、`全服奖励`(100×107)→`btn_phb_qfujl` 等；整屏/拼合截图位图的游戏内登记也在该文件。
- **纯色块** `纯色：e1eef5` → `Box{bgColor:"#e1eef5"}`。
- **九宫格**：切图被拉伸/压缩（节点尺寸 ≠ 自然尺寸）时写 `sizeGrid`：先查 `rules/grid_db.json`（工程统计的 301 种），没有则读切图 `.meta` 的 `importer.sizeGrid`（如 `progress_bbdj_di.png` 7,7,7,7）。**公共 prefab 实例的 image overrides 同样适用（v1.6.18）**：`PanelProgressBar` 这类 prefab 内部 `bgImg`/`pbImg` 自身没有默认九宫格，被设计稿拉宽时 overrides 必须带 `sizeGrid`（`_stretch_grid`：`grid_db` 优先、`.meta` 兜底），否则引擎硬拉伸、端头圆角/尖角/描边变形；`CommonDialogView` 的 `imgBg` 在 prefab 自带的不用重复写。
- **图片尺寸规则（v1.6.5，主人定案，唯一规则）**
- **List 使用规则（v1.6.7，主人定案——做 UI 不只看设计稿，还要看实际动态应用）**：
  1. List 主要用于**滚动**（长列表/可变条数）；
  2. 也可用于**多个动态同类型资源**的排版（如星级行 `starList`）；
  3. **List 区域严禁有多层叠加**：候选 List 矩形内压着不属于该组的兄弟层（如两星卡之间的箭头）→ 滚动不会联动，**拒绝成 List**（`拒绝成 List(区域叠加)`），退回普通 Box；
  4. **item 高度可以不一致**：判据 = item 主图是不是同一张（整宽底图同名）+ 连续排布（同宽同左、不重叠、间隔一致 0..24px）→ 变高纵向 List（`find_vstack_groups`/`make_vlist`，模板取首项，`spaceY`=间隔，控制台 `变高[85,137,…]`）；
  4b. **同一行多层叠套 → 合成一个 item（v1.6.8）**：外层行容器（行底+排名）里套着内层容器（头像/名字/积分），两组容器行数相同、行距一致（行高可不同）、内层每行整个落在该行外层 bbox 内 → 合并成「一行一个 container」再成一个 List（`merge_contained_stacks`，raw 上层在前：内层 children 放前 + 外层 children）；禁止出两个区域重叠、item 互为包含的 List（View01 原 rowList+rowList_2 → 现单 `rowList img_jbxt_klsdi r1x5 594x604 spaceY=6`）。
  4d. **单个 item 模板要合并设计稿各 item 的状态特性（v1.6.11）**：设计稿里同一 List 的 item 长得不一样，只是告知开发「这个 item 会有这些状态」——`merge_row_variants` 做 itemRender 时合并：同槽位同类变体（徽章 `img_phb_mq01→02/03`、状态章 `img_ggzj_wdd→ywch`、名次文本 `4→5`）只记账不重复加节点；模板没有的独有状态元素（徽章图 vs 名次数字 `4`；`领取` 按钮 vs `未达成/已完成` 章）并进模板且放绘制最上层（raw 列表最前，放末尾会被行底图盖住）；调色/调整层忽略。
  4e. **规则网格大胆优先成 `gridList`（v1.6.11，`promote_grids`；v1.6.12 高亮框并进 item）**：同层 ≥3 个尺寸相近（max(8,12%)）的 Box 格子排成等距网格（行内列距 max(4,6%)、列对齐、行距一致；单行 ≥3 列、多行每行等列）→ 一个 `gridList`（`repeatX/Y`=列/行，`spaceX/Y`=格心距−格尺寸，模板取中位尺寸最靠左上那格并合并各格状态特性）；**选中态高亮框/光效外壳也是 item 内部状态特性（不是压在 List 上的叠加层）**：wrap 外壳（Box 2~3 孩子含 ≥50% 面积的同族子 Box）整块移除、不作叠加层，其边框/光效子节点按「wrap 原点 − 格子原点」平移后 append 进模板 children **最后（最上层，盖在卡片/角标之上、随 item 状态显隐）**；只有真正浮动的外部提示气泡等（与网格区交集 ≤30%）才保留为叠加层并放到 List 之后画在上层；被 >30% 压住不算网格。实测 View06：4×2 加成格 `gridList_2 494.5x223`、3×1 选择卡 `gridList 521x165`（高亮框 `img_zz_rwxz` @−14,−13 进模板，`View06Item.lh` 7 节点 / `View06Item2.lh` 10 节点）；View03 `buffGridList` 选中框 `img_com_djxz` @(−10,−7) 进模板 `grp_mp_zi2`（`View03Item.lh` 8 节点）。
  4c. **行内动态内容必须吸进 item（v1.6.9）**：整层落在合并行 bbox 内的根层小层（名次徽章 `img_phb_mq01/02/03缩放*`、名次数字 `4`/`5`、角标，面积 ≤ 1/4 画布）是「按行数据变化」的 item 内容，不是独立静态层 → `absorb_inside_rows` 插进该行 children 最前（raw 上层在前），不再作为根层出节点；模板只留首行那份（其余行是同槽位数据变体，记在 `specs.decisions.md` 的 List 区域一节：`行内动态层吸进 item`）。留在根层 = 静态图看着对、一滚动/换数据就露馅（View01 只剩 1 项时下面还漂着徽章 2/3 和数字 4）。
  5. **itemRender 必须单独抽成独立 `.lh`**（工程惯例：`<View基名>Item.lh` 与 view 同目录，`List.itemTemplate = {_$ref: item 实例, _$tmpl: "itemRender"}`，View 里 List 的孩子是 item prefab 实例而不是内联 Box）——`build_lh.py` 自动把 specs 里的内联 Box itemRender 先建成独立 item `.lh`、读 `.meta` uuid 再实例化到 List 里；**结构完全一致（同尺寸同层同相对位置同文本/皮肤）的 item 模板只留一份，同屏与跨屏都共用**（v1.6.21：`plan_item_reuse` 在全部画板建完后统一登记，先登记者为准；别的屏同构的 `List.itemRender` 标 `_alias`、同构的散放 Box 标 `_itemAlias`，`build_lh` 解析成同一份 item 预制体实例；典型如概率公示 `topAwardBox` 与 `normalRewardList` 的 item 共用 `FashionGalaProbItem.lh`、`AttrDescView.rowList` 与 `SkillDescView.rowList` 共用 `FashionGalaSkillDescItem.lh`，不复制节点、不新建 `ProbItem2.lh`）；结构不同的（多一层角标、少一行文字、改尺寸、文案不同）不共用，各自保留；
  6. 做成 List 的区域是**动态部分，不要求 MAE 下降/与设计稿逐像素一致**（render_check 静态按模板重复仅为近似）；**非动态部分仍必须与设计稿一致**。
- **List 区域校验（v1.6.9，`list_check.py`，pipeline 必跑）**：不模拟运行时滚动，做两件确定性检查，判定交模型/人——
  1. **静态模拟 1 个 / N 个 item**：对每个 List 用离线渲染出三栏并排图 `list_NN_<listName>.png`（左=设计稿同区域、中=把该 List 的 `repeatX/Y` 改成 1×1 只放 1 个 item、右=按设计稿数量静态铺开）。判读：中间那栏 List 矩形内除第 1 项外若还有东西（残留的徽章/数字/图标/文字），说明设计稿把 item 内容留在 List 外面了 → 不联动内容，必须吸进 item 或重新划分 List 区域；右栏看 item 模板是否覆盖整行/整格。
  2. **非联动叠加层扫描**：在 `specs.json` 里找「画在 List 之上（z 更高）、矩形与 List 区域相交 >24px²、又不属于该 List」的绘制节点 → 列入 `list_check.md` 的「嫌疑层」（含 rect 与覆盖率）。层画在 List 之下属背景（正常）；画在上面才是可疑。嫌疑层分两类：整块固定底栏/浮动提示气泡 = 设计稿有意（可接受，汇报写明，如 View01 `img_phb_kls` 未上榜栏、View06 `grp_com_tipsak` 提示气泡）；散落的小图标/文本 = 不联动内容，要修。**选中态高亮框不算可接受叠加层（v1.6.12）**：它属于 item 内部状态，叠在 List 上滚动时只有一格带框/框不随项走 → 必须并进 item 模板最上层（规则 4e）。
  - 实测沉淀：View01 三个名次徽章吸进 item 后「只放 1 项」模拟只剩首行徽章 ✔（v1.6.11 起模板还合并名次数字 `4`/状态章 `img_ggzj_wdd`）；View03 脚本原把中列 2 格串成纵向 `rowList` 是误判，模型复核后重组为 `buffGridList`（4 列×2 行，6 项数据；v1.6.12 选中框 `img_com_djxz` 并进模板 `grp_mp_zi2` @−10,−7，`list_check` OK）✔；View06 BUFF 4×2 格与 3×1 选择卡已由 `promote_grids` 自动成 `gridList_2`/`gridList`（v1.6.11；v1.6.12 高亮框 `img_zz_rwxz` @−14,−13 并进模板，两个网格 `list_check` 均 OK）✔；View04/05 优先级 5 行（下拉展开浮层盖住第 3~5 行）仍记入复核结论待规则化。
- **落盘校正**：IDE `createPrefab` 会把 Image 尺寸回退自然尺寸、Box/List 宽高重算、半像素取整、根加边距——`build_lh.py` 按 spec 逐节点写回（幂等），prefab 实例走 `instantiatePrefab` 并写回 `_$child` overrides、`_$comp` 脚本、Button `selected`；清残留临时 `Root*`。

## 验收与汇报（每次生成完必须给）

- `build_lh.py` 输出 `VALID`/`INVALID`；`render_check.py` 每屏给 MAE / `placeholder` / `label_overflow`，并已生成 `check_sheet.png` / `check_NN_side.png`——汇报里给出路径和数字即可；**默认不逐屏放大复核**，数字全绿且无缺图告警就直接交付（用户要看细节或数字异常时再查那几屏）。
- `specs.decisions.md` 由脚本自动生成，汇报里一句话说明自动装配情况即可，不用逐条展开复核。
- `render_check.py` 每屏输出的 `placeholder=0` 是交付硬门槛：`_pv/` 是 `--cover-missing` 的 preview 裁切占位图，只要 `.lh` 还引用它就说明交付的是对照版而不是正式版（不带开关重跑 `to_specs` 会自动清 `_pv/` 并去掉引用，再重建）。
- 缺切图：`to_specs` 控制台 `!! 提醒：以下 N 个图层名在工程 atlas 和素材目录都找不到…` 必须转告用户（含哪些是整屏/拼合截图位图）；汇报表格给 文件、节点数、VALID、缺图 top、已知差异（如 raw 没导出的动态层、整屏位图）。
- `render_check.py` 按引擎语义画文本、用工程默认字体（`settings/PlayerSettings.json` 的 `2D.defaultFont` → 如 `assets/subset.TTF`，找不到才退回 msyh）：文本框 = 锚点换算后的框，`align`/`valign` 取真实值（默认 left/top），仅 `wordWrap:true` 才按框宽逐字折行，行推进 = 字体行高 + leading；`stat["label_overflow"]` 是固定尺寸框放不下的 Label 数，**应当为 0**，不为 0 先修文本属性（多数是误设 `wordWrap` 或 `leading`）；`fitContent:"yes"` 的 Label（引擎自适应宽高、不会溢出）与 prefab 内部默认占位文案（运行时由代码填）不计入。
- 渲染里 prefab 内部留给运行时的默认占位（`Label`/`label`/`Title`）不画；但被 overrides 填了设计值的会画出来。prefab 实例尺寸 ≠ prefab 根尺寸时（如 `CommonDialogView` 实例被拉高），渲染按子节点自身 `left/right/top/bottom/centerX/centerY` 约束重算位置（`imgBg` 四边 0 拉伸、`imgClose` bottom 贴底、标题 centerX 居中），再递归到子层。

## 已知限制（遇到如实说）

- `.lh` 只是静态皮肤：点击事件、页面跳转、列表数据、红点显隐逻辑都不生成；prefab 里运行时才有的内容（如 `IconItem` 的道具图标、`HomeHeadResourceView` 的头像/货币）静态 `.lh` 里是空壳（`HomeHeadResourceView` 渲染成占位块属正常）。
- 设计稿导出成整张位图的层（`组 29` 整行、整屏 `图层 N`、头像+框烤在一张图等）若不拆开就只能按图或按动态层处理：raw 里没有单独子层的，脚本变不出来，要么按事实换成 prefab（外观由运行时填），要么在清单里提示向美术要切图。`--cover-missing` 只是把这类层从 preview 裁出来占位，**不是**实现。
- 设计稿比工程素材新时（同名切图在 atlas 里是旧版样式、或切图自然尺寸比设计稿小一截，如「官职_cut」的 `img_gz_jlpt`、`bg_gz_jdwgback`），脚本按名字复用旧切图/按自然尺寸贴靠，画面会与设计稿有差——以 `missing.md` 与并排图为准报给美术换图，不要改切图尺寸去凑。
- 全屏背景默认按节点 bbox 拉伸；切图比设计稿窄或需 `y=-160` 时用 `--bg-color` 或 `rules/bg_rules.json`。
- 散件平铺且整板宽 >820 的稿（疑多屏并排无画板组）按一块会右溢出：先 `--stop-after fetch` 看 `boardSize`，让设计在蓝湖里单独导出。
- 业务 prefab（`SkinItem` 立绘、`BreakThroughBuffItem` 行、`BreakThroughComboBox` 下拉等，非 `assets/pages/common`）不在自动装配规则里：脚本会把它们展开成通用切图静态节点（画面大致对，但人类版是轻量 prefab 实例）；要按工程习惯装配，由模型读 `project_facts.md` 后在 `specs.json` 里改成 `Prefab` 节点。
- 离线渲染里 List 预览行是模板重复（真实内容运行时填）；列表项是 prefab 时看到的是模板空壳，MAE 会偏高，结构以 `.lh` 与标准答案比对为准。
- raw 坐标里 `pixel:true` 层的 bbox 只能参考：用 preview 实测校正自然尺寸贴靠；校正后仍与设计稿有差的以 `check_side.png` 与 IDE 预览为准手工改 `specs.json`。
- 离线渲染是近似（同字体、同排版规则，不模拟滤镜/mask/粗斜体/抗锯齿，prefab 运行时内容不画）：**与 IDE 预览会有像素级差异，最终以 IDE 预览为准**；它的定位是秒级草稿、结构/分组对比和溢出、缺图告警。
- 自动分组只按几何（相交/相邻/尺寸），不懂语义：拼合截图位图与真实多件的取舍、同类组要不要转 List、语义命名，留给第 6 步模型视觉重分组。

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
