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
