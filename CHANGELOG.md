# Changelog

格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

## [1.7.0] - 2026-12-30

### 动态 UI 与开发交付

- 仅提供蓝湖链接即可生成 UI。需求文档可选，生成过程不依赖后端代码。
- 识别符合布局条件的商品网格、嵌套奖励列表和编号选择行，提取独立 Item 模板。保留免费、价格、折扣、售罄、已领取及选中等状态，无法可靠识别时保留原结构供复核。
- 新增动态复核摘要和样例状态预览。支持单独检查已有 `.lh`，按需阅读参考文档，合并多画板重复提示。
- 修正缩放列表、锚点约束和重叠区域的离线检查。样例预览独立于静态误差统计，实际数据和交互仍需业务代码绑定。

### LayaAir IDE 场景隔离

- 每份预制体在独立临时场景中创建，清理保存时产生的新实例后恢复原场景，再关闭临时场景。内层模板优先构建。
- 构建时可能短暂切换场景。请在 LayaAir 3.3 的编辑模式运行，构建期间避免切换场景。此功能使用 IDE 内部场景登记表，其他版本需单独验证。

### 验证范围

- 124 项离线测试通过。五批连续生成共 25 份预制体，IDE 校验全部通过，15 组列表模板引用正确。
- 最终隔离方案覆盖最后两批共 10 份文件。原场景跟踪对象和撤销记录均未增加，未发现残留 Root 或临时场景。长期内存表现和游戏运行时交互仍需持续验证。

## [1.6.28] - 2026-12-29

`props.visible` 对任意节点类型生效——模板里并入的「另一种状态 / 可选角标」可以默认隐藏。此前只有 prefab 实例会写 `visible`，普通节点（Image/Label/Box…）写 `props.visible:false` 被忽略，隐藏层全被画出来叠在卡面上。

### Added

- **通用隐藏态**（`build_lh.Fixer.fix` 非 prefab 分支）：与 v1.6.23 的 prefab 分支对齐——`visible:false` 落盘 `visible:false`；`visible:true` 去掉已有 `visible:false`（缺省即可见）；未声明不动。适用于 specs 里任何节点（付费/免费态文案、折扣角标、已售罄/未解锁遮罩、已领取印章、「前往」按钮等）：模板静态只呈现默认态，其余状态层默认隐藏，运行时按数据切换。
- 离线单测 `TestGenericVisible`：Image 遮罩默认隐藏 → `visible:true` 回写可见；Label 可选角标同样受控；未声明 `visible` 不改动已有隐藏态。

### 验证

- 离线单测 94→**95 例**全过。
- 摘星秘藏02 七屏实跑：商店卡由「免费/折扣/已售罄/未解锁各状态图层全部叠画」改为单模板多态（默认紫卡金框+消耗 100，其余状态层默认隐藏）；7 个 View + 7 个 item 全部 VALID，`label_overflow=0`、`placeholder=0`；渲染对照 MAE 原始→复核后：拍脸图 114.87→13.25、商店 93.09→16.92、召唤达标02 31.81→14.00、召唤达标 85.67→13.09、每日任务 106.50→13.30、排行奖励 51.73→19.68、登云排行 52.52→15.16。

## [1.6.27] - 2026-12-25

战马共鸣（武将共鸣）实跑暴露的按钮缺陷：**被等比缩放的两态页签被判成单态，渲染出上下两态重影**。

### Fixed

- **多态按钮推断加「自然尺寸 vs 节点尺寸等比折算」候选比例**（`ts_build._button_state`）：旧逻辑只比 `切图自然高 / 节点高`（如 `btn_gm` 切图 120×204、设计稿节点缩到 104×87 → 204/87=2.34 落不进 2±0.25 → 判单态，整张 120×204 压进 104×87，上下两态叠在一起）。新增候选 `切图自然高 × (节点宽/切图宽) / 节点高`（=204×104/(120×87)=2.03≈2），原候选保留（未缩放的短露头页签仍走 `whole_sheet/short_tab` 规范）；选中/未选仍由 preview 像素比对给出。
- 决策记录 `how` 文案：多态未选态写明「切图自然尺寸与节点尺寸的比例≈N 个状态（竖排整图按状态切分、按节点尺寸缩放绘制），preview 比对为未选态」；单态写「按切图自然尺寸/节点尺寸比例推断 stateNum（单态）」。

### 验证

- 战马共鸣 `heroHorseReso_v1626`：`btn_gm`/`btn_zhaunwgm` 由 stateNum=1 → 2（未选），`btn_zhanmgm` 仍 2(selected)；底栏截图 武将共鸣/专武共鸣 暗态、战马共鸣 亮态，与设计稿一致；MAE 25.31→25.10；4 个 `.lh` VALID，`label_overflow=0`、`placeholder=0`。
- 离线单测 92→**94 例**全过（新增 `TestScaledMultiStateButton`：缩放两态、单态、未缩放整图两态三条）。

## [1.6.26] - 2026-12-25

秘境冲榜补漏：整板三屏只出了两屏。根因是 Sketch 里第三屏画板组「排行奖励」的 `bounds` 是脏数据（被撑成整板 2220×1280），`is_artboard_layer` 按尺寸判掉，落到 `outside` 后又因 `left=0 ≈ 秘境排行 left=-12`（差 12 ≤ match_tol）被当成重复屏丢掉。

### Fixed

- **脏 bounds 画板组识别**（`lanhu_api._tight_box` / `_stretched_screen` + `_collect`）：组类型 + ≥ `stretched_min_layers` 个子层 + 自身 bounds 面积 ≥ 紧包围盒 `stretched_own_area_ratio`（1.5）倍 + 紧包围盒尺寸在整屏 ±`stretched_pad_w/h`（48px）内 → 仍认作一屏；屏幕矩形按紧包围盒**右下角对齐整屏**（多出的左侧溢出像负原点一样被屏幕裁掉），子节点坐标 = 整板绝对坐标 − 屏幕左上角。嵌套脏组（`内容`、`1` 也是 2220×1280）由 `extent` 既有「容器取子层包围盒」逻辑兜住。
- 规则：`rules/lanhu.json` → `detect.stretched_pad_w / stretched_pad_h / stretched_own_area_ratio`。

### 验证

- 秘境冲榜 `mojinRank_v1626`：识别 3 屏 `特惠礼包`(1500) / `排行奖励`(750) / `秘境排行`(0)，`排行奖励` 子节点 `imgTopBg x=0`、`rankPanel x=17`；产物 7 个 `.lh`（三屏 + 4 个 item：`MojinRankRewardItem.lh` 新增）IDE 全部 VALID。
- 终稿 MAE：GiftView **10.82**、RewardView **24.33**、RankView **12.69**；`list_check`：Gift `listTask` OK；Reward `listRank` 嫌疑 7 层 = 固定自排名行 `myRankBar`（含其内 `rewardList`）+ 表头；`rewardList` OK；Rank `listRank` 嫌疑 8 层 = `myRankBar` + 表头，均为固定层可接受。
- Reward 屏遗留（非结构问题）：`拆分`/`组 1` 缺图导致顶部英雄立绘缺失；奖励格是共用 `IconItem` prefab（运行时按数据填），行徽章默认行模板只画金 1 态。
- 回归：`compileall` 通过，离线单测 91→**92 例**全过。

## [1.6.25] - 2026-12-25

秘境冲榜（特惠礼包 / 秘境排行两屏）实跑发现的两处坐标/素材门禁缺陷：**整屏底图只有半幅美术时被尺寸门禁误拒**、**画板组越过整板左边界时子节点整体右移**。都按通用规则修在脚本层（阈值外置 rules），并用同一稿回归。

### Fixed

- **整屏底图「半幅美术」误拒**（`ts_assets.canvas_half_fit` + `geometry.search_fit.full_canvas`）：设计稿图层常是整画布位图（如 720×1280），素材库里只有切好的上半幅 jpg（同宽或同高、较短、无 alpha，如 `切片库/bg_mjcb_tgdb.jpg` 720×594、`bg_mjcbcb_back.jpg` 720×531）。原先 `fits()` 按尺寸/比例拒绝、`bbox_fit` 又只认带 alpha 的留白 → 两屏主视觉被判缺图、整屏黑底。现整画布图层（≥0.96 画布）允许同宽较矮（或同高较窄、≤0.9 倍）的候选，取用后**按原图自然尺寸顶对齐摆放不拉伸**（`ts_build._lookup_image_skin` 的 `cvfit` 分支，atlas 已有 / 素材库新拷两条路径都认）；过大拼图（4568×2591）与非整画布图层仍拒。
- **画板组越过整板左/上边界 → 子节点整体偏移**（`lanhu_api._collect`）：画板组 `left/top < 0`（如「秘境排行」left=-12、宽 732 盖住整板 -12..720，整板预览与游戏屏幕都从 0 起）时，origin 按 0 对齐（`ox = max(0, left)`），节点坐标 = 整板绝对坐标，越界部分保留为负坐标自然溢出被裁。原先按 left=-12 求相对坐标，子节点全体 +12 右移、右缘丢 12px，`render_check` 的参考图裁切也随之错位 12px。

### Changed

- `rules/geometry.json` → `search_fit.full_canvas`：`node_min_frac 0.96 / width_tol 0.03 / height_tol 0.03 / shorter_max 0.9`；`ts_build` 自 `ts_assets` 引入 `canvas_half_fit` 复用同一判定。
- `tests/test_offline.py`：新增 `TestRaw.test_negative_artboard_origin_clamped`、`TestFullCanvasBg.test_half_canvas_art_accepted_and_sized`（共 91 例）。

### 验证

- 秘境冲榜 `mojinRank_v1625c`：5 个 `.lh` IDE VALID；补图 2 张（`atlas/mojinRank/bg_mjcb_tgdb.jpg`、`bg_mjcbcb_back.jpg`）；缺图由 5 → 3（`拆分`、`组 1`、`渐变底` 需美术）；自动稿 MAE：GiftView 110.0 → 61.53（底图 720×594 不拉伸后叠真彩底，再加模型补丁 `bgColor #f5fffe`、item 状态互斥 `visible:false`、名次 `FontClip`、语义命名）→ **10.82**；RankView 85.14 → **12.69**（补丁：`#f7fffe`、自身名次 `fcMyRank`、未上榜提示默认隐藏、语义命名）；`list_check`：`listTask` OK，`listRank` 嫌疑 8 层均为固定表头 `tableHeader` 与底部自排名行 `myRankBar`（设计稿即叠在滚动区上的固定层，可接受）。
- 回归：`compileall` 通过，离线单测 90→**91 例**全过。

## [1.6.24] - 2026-12-24

继续推进「脚本不写死项目规则」：把散落在 `scripts/` 里的业务常量 / 正则 / 阈值 / 文案 / 平台参数全部收进 `rules/*.json`，脚本只保留算法与通用兜底；`to_specs.py --rules <dir>` 经 `ts_config.apply_rules()` 一次性热加载全部规则（内置 `rules/` 打底、同名文件顶层键部分覆盖）。行为零变化：原有 86 例单测全过、各入口 `--help` 冒烟正常。

### Added

- 新建规则文件（均带 `_doc` 说明，`--rules <dir>` 可整体或部分覆盖）：
  - `rules/naming.json`：切图名清理正则、ASCII 化与类型兜底名、占位(junk)名正则、保留名、`template_name`、`item_reuse` 命名（`View`/`Item` 后缀与第 N 个格式）、`button_prefix`、占位文案 `placeholder_texts`、`text_node` 默认字号/颜色/折行高度比、`status_desc`、`fuzzy`、`effect_re`、`vbase`、`group_stem_prefixes`、`view_names`、`dedup`。
  - `rules/geometry.json`：画板尺寸与标准画板匹配区间、`extent`/`same_slot`/`compat`/`multistate`/`size_mismatch_ratio`、`bbox_fit`（透明留白对齐）、`search_fit`（素材尺寸拟合）、`button_selected`/`button_label`、`layout`（auto_group 吸收/塌缩/合并/操作行带阈值）、`grid`（promote_grids 网格与叠加层阈值）、`lists`（找 List/变高 List/嵌套合并/行变体阈值）、`build`（按钮/文本/List 落位与检测容差）、`regroup`（重分组工具尺寸/成行量化）。
  - `rules/styles.json`：按钮 `stateNum` 2/3 态推断（比例/纵横比/高宽容差/短表容差）、默认字号与字色、标签默认值、子 Label 名。
  - `rules/scripts.json`：`ItemListRenderHandler.ts` / `Button.ts` / `Reddot.ts` 组件 uuid+scriptPath、`fact_script_patterns`、`scan_patterns`。
  - `rules/classify.json`：图层名/默认名/纯色/中文正则、缺失分类文案与排序、整屏/大图阈值、`missing.md` 图例 `notes`。
  - `rules/render.json`：兜底字体候选、渲染画布底色、prefab 展开深度与显示名表、占位文案、`FontClip` 默认数字表、字号/颜色默认值、溢出容差、List 校验绘制类型/最小交集面积/标签条高。
  - `rules/lanhu.json`：蓝湖 base URL/Referer/cookie 路径/UA、画板组与整屏图层识别区间、散件屏/浮层归属阈值、跳过图层名与前缀、散件屏命名格式。
  - `rules/asset_rules.json` 增补：`atlas_rank_fallback`/`search_rank_fallback`、`search_exts`、`default_raw`、`default_found_dir`、`cover_pv_dir`/`cover_pv_prefix`、`facts_skip_dirs`/`meta_scan_skip_dirs`、`facts_cache_dir`/`facts_cache_key_len`、`default_work_dir`。
  - `rules/prefab_rules.json` 增补：`progress` 槽位/字号/描边/`label_pad`、`common_head`/`star_row`/`cost`/`icon_item`/`common_dialog` 检测阈值与子节点名。
  - `rules/bootstrap.json` 增补：`laya_url`、`mcp_json`、`cookie_file`、`install_dir`、`fallback_dirs`、`python_deps`/`required_deps`、`npm_install_cmd`/`npm_build_cmd`、`mcp_names`。
- `ts_config.py` 成为唯一规则入口：`_merged()`（内置打底 + 自定义目录顶层键覆盖）、`apply_rules(rules_dir)` 一次性重载到模块全局、`rx()` 正则编译缓存；新增全局 `NAMING/GEOM/STYLES/RENDER/SCRIPT_RULES/CLASSIFY/LANHU`。
- 单测 +3（89 例）：`TestRulesExternalized`——规则文件与必需键齐全；脚本里不再出现业务 uuid / 字体路径 / 平台域名等写死字面量（`regroup.py` 不再带组件副本、`render_check.py` 不再写死画板与占位表）；临时 rules 目录部分覆盖后 `apply_rules` 热生效且未覆盖键保留内置值。

### Changed

- `ts_names/ts_assets/ts_geom/ts_layout/ts_lists/ts_build`：全部阈值/正则/名字/文案/uuid 改为读 `C.NAMING/GEOM/STYLES/CLASSIFY/SCRIPT_RULES/ASSET_RULES`，不再各自持有 `ITEM_LIST_COMP`/`BUTTON_SCRIPT` 等副本；`ICON_ITEM_DEFAULT` 常量删除。
- `to_specs.py`：`setup_config` 改调 `C.apply_rules(args.rules)`；`--raw` 默认由 `ASSET_RULES.default_raw` 决定；画板匹配区间与默认尺寸读 `GEOM.canvas_match`/`CANVAS_W/H`；分类常量改读 `C.ACTIONABLE/C.CONFIRM_ONLY/C.MISSING_ORDER`；`missing.md` 图例读 `CLASSIFY.notes`。
- `render_check.py` / `list_check.py`：渲染参数与绘制类型读 `render.json`；`regroup.py` 模板名/尺寸阈值读 `naming.json`/`geometry.json`；`project_facts.py` 的扫描正则/skip 目录/缓存目录读 `scripts.json`/`asset_rules.json`；`lanhu_api.py`/`fetch_raw.py` 读 `lanhu.json` 与 `asset_rules.json`；`build_lh.py` 的 Label 默认值与 item 命名读 `naming.json`；`bootstrap.py`/`laya_mcp.py`/`pipeline.py` 的入口地址、依赖与默认工作目录读 `bootstrap.json`/`asset_rules.json`。
- `SKILL.md`「写死点与模型判断边界」更新为完整规则文件清单；`README.md` 目录树与版本表、`SKILL.md` 目录树与单测例数同步；`VERSION` 升 1.6.24。

### 验证

- `python -m unittest discover -s tests -p "test_*.py"`：89 例全过（原 86 例零回归 + 3 例新契约）。
- `python -m compileall -q scripts tests` 通过；render_check/regroup/list_check/project_facts/to_specs/build_lh/bootstrap/fetch_raw/pipeline/user_config `--help` 冒烟均正常退出。

## [1.6.23] - 2026-12-24

秘境冲榜稿（`image_id=5b2b42a7-…`）模型复核时撞到的三类结构，脚本侧原来要么落错、要么画不出：位图数字条被当普通 `Image` 压成花字、找不到办法把「另一种行状态」的按钮并进 item 模板、整屏大背景缺图时渲染黑底。本版把这三类做成**模型可手写、落盘与渲染都支持**的能力（自动识别未做，仍由模型对着渲染图判断并改 `specs.json`）。

### Added

- **`FontClip` 支持（`render_check.py`）**：`render_lh` 新增 `FontClip` 分支——按 `sheet`（默认 `"0123456789"`）把 `skin` 位图条等分成字形格，按 `value` 逐字取格、按 `align` 在 `width` 内居中/左/右排，字高取节点 `height`×纵向缩放；`skin` 同时支持 `atlas/...` 路径与 `res://uuid`；缺图照旧进 `missing`。`build_lh` 经 IDE `scene.createNode("FontClip", props)` 直接落盘（秘境冲榜实测保存 `interval/sheet/value/align/spaceX/spaceY/skin` 完整、`Laya_ValidateLayaAsset` VALID；注意 `skin` 与 `Image` 一样保存为 `atlas/...` 路径）。
- **prefab 实例 `visible`（`build_lh.py`）**：`EDITOR_CODE` 的 prefab 分支加 `if (p.visible !== undefined) n.props.visible = p.visible;`；`Fixer` prefab 分支写回 `visible:false`（`visible:true`/未写时移除，保持缺省即可见）。用于 item 模板里并入的隐藏状态控件（Button2「前往」按钮 `visible:false`）。
- **根节点 `bgColor` 渲染（`render_check.py`）**：`render_lh` 起始画布由固定黑底改为按 `d_lh["bgColor"]` 铺底色（`build_lh` 原本就会写回根 `bgColor`）。
- `SKILL.md` 新增「v1.6.23 模型可手写的三类结构」节（写在「改 specs.json 的格式速查」之前）：位图数字条→`FontClip`（照抄 `Act10006RankItem.fcRank` 属性）、item 模板状态变体控件→`visible:false`、整屏大背景缺图→根 `bgColor` 取设计稿底色且不拿截断同名图充数；`VERSION`/`README`/`SKILL.md` 标题升到 1.6.23。

### 实测（秘境冲榜两屏，模型复核重建 `assets/pages/mojinRank`）

- `MojinRankItem.lh`：`img_phb_sz01`（原 30×34 Image）→ `FontClip fcRank`（63×36、value `4`）；`myRankBar` 内 `img_phb_sz02` → `fcMyRank`（value `5`）；离线渲染 `fontclip=4`（2 屏 × 模板+实例展开），名次数字由花字恢复为清晰 `4`/`5`。
- `MojinRankGiftItem.lh`：模板 `actionArea` 新增 `btnGo`（`Button2.lh`，label「前往」，`visible:false`），`imgClaimed` 设 `visible:false`，默认态 `btnAction`（Button1「免费领取」）可见——三行不再叠在一起显示「免费领取 + 已领取」。
- 两屏根 `bgColor` 分别写 `#f5fffe`/`#f7fffe` 后 MAE：Gift **109.99 → 34.78**、Rank **85.13 → 37.72**（剩余差异主要是 5 张缺图：两张整屏底图、`拆分`、`组 1`、`渐变底`）。
- 单测 84 → 86 例：`TestV1623RuntimeSupport.test_fixer_prefab_visible_variant`（false 落盘/true 移除）、`test_render_bgcolor_and_fontclip`（320×36 假数字条：`value="3"` 取第 3 格并居中、隐藏态不画、底色按 `bgColor`）。

## [1.6.22] - 2026-12-24

新增**技能自动更新**——按主人要求「更新交给大模型来做，不要用脚本写死」：更新检查/比较/应用全部由模型按 `SKILL.md` 的步骤执行，**不加任何更新脚本、入口脚本不做网络副作用**（脚本仍只出确定性事实）。仓库根新增 `VERSION` 作为本地版本唯一事实源。

### Added

- `VERSION`：单行 `1.6.22`，本地版本事实源（`CHANGELOG` 最新段 / `README` 徽标 / `SKILL.md` 标题与之一致，由离线单测守门）。
- `SKILL.md` 新增「自动更新（v1.6.22：模型检查并执行，脚本不写死）」节（放在完整流程之前）：每段对话首次启用技能时模型做一次检查——读 `VERSION` → 查 `releases/latest` 的 `tag_name`（API 不可用时退 `git ls-remote --tags` 取最高 semver tag）→ 按数字段比版本；有新版本才更新：git clone 且工作树干净可快进 → `git fetch origin --tags && git merge --ff-only origin/main`（Windows git 报 schannel 握手失败时加 `-c http.proxy="$HTTPS_PROXY" -c http.sslBackend=openssl`）；压缩包安装且无本地改动 → 下载 `archive/refs/tags/v<新版>.tar.gz` 解到临时目录覆盖（覆盖前备份到 `~/.laya-ui-from-lanhu/backup-v<旧版>`）；工作树有未提交改动 / 本地领先 / detached HEAD → 不动文件并告知用户；更新后 `compileall` 自检、失败回滚；离线或检查失败不重试、不阻塞主流程；用户说别更新就不查。用户配置 `~/.laya-ui-from-lanhu/` 在技能目录之外，更新不影响。
- `README.md`：特性列表加自动更新一条、安装节补「更新技能」说明、版本表补 v1.6.19–v1.6.22 行；`SKILL.md` 标题升到 v1.6.22、目录示例补 `VERSION`、单测例数 79→84。

### 设计取舍（为什么不是脚本）

- 更新要判断「要不要更新、当前目录是 git clone 还是压缩包、有没有本地改动、网络/代理能不能通、失败要不要回滚」——都是看现场再决定的事；写成后台脚本既要在每个入口埋钩子又容易覆盖用户的未提交改动（本仓库本身就是主人的开发工作树，经常有未提交的改动）。交给模型按事实判断更稳，脚本侧只保留「`VERSION` 写清本地版本」这一件确定性事实。
- 未引入任何自动联网/自动改文件的代码路径：`pipeline.py` 等脚本的行为与 v1.6.21 完全一致（仅文档与 `VERSION` 新增）。

### 测试

- `tests/test_offline.py` 新增 `TestVersionAndUpdateContract`：`VERSION` 为 `X.Y.Z` 且与 `CHANGELOG` 最新段标题、`README` 「当前版本 **vX**」、`SKILL.md` 版本标注一致；`SKILL.md` 的自动更新节含 `releases/latest`、`merge --ff-only`、`archive/refs/tags` 与「未提交改动不覆盖」约定；`scripts/` 下不存在更新脚本（`self_update.py` / `auto_update.py`），入口脚本也不 import 它们——守住「更新由模型做、不写死进脚本」。

## [1.6.21] - 2026-12-24

把 v1.6.20 的「同屏 item 模板共用」放宽为 **同屏 + 跨屏（同一批画板）都共用**：结构完全一致的 item 模板只留一份，先登记者为准。来源：主人指出「如果是同结构的 xxxItem 跨屏也是可以共用的」。

### Changed

- `ts_build.reuse_item_templates`（单屏后序、产 `itemRef:序号`）→ **`ts_build.plan_item_reuse(units, stats_list)`**（批次级，在 `to_specs.main` 所有画板建完后统一跑；`reuse_item_templates` 保留为单屏便捷包装，旧 specs 里的 `itemRef` 仍被 `build_lh` 识别）。两遍：
  - **第一遍·登记模板**：按画板顺序取每个 `List` 的内联 `itemRender`，键 = `(宽, 高, 子层 _spec_sig 元组)`。键首次出现 → 命名 `<UnitStem>Item`/`Item2…`（与 build_lh 原自动命名一致）写在模板 Box `_itemName`；键已出现（**同屏别的 List，或别的屏的模板**）→ 模板 Box 标 `_alias:<已有 item 名>`，本屏不再建重复 `item .lh`。记账规则 `item_alias(共用 item 模板)`，`decisions.md` 的 prefab 列写 `<AItem>.lh`。
  - **第二遍·改写散放 Box**：模板 Box 及其全部后代、祖先、List 自身保护；其余普通 Box 命中已登记键 → `{"type":"Prefab","_itemAlias":<item 名>,"props":{name,x,y,width,height}}`，记账规则 `item_reuse(结构一致)`（`prefab` 列直接写被共用的 item 名，不再是占位描述）。
- `build_lh._extract_item_units`：返回 `(units, links)`；模板带 `_itemName` 用该名落盘（跨屏唯一）；带 `_alias` 的模板不进 units，记进 `links`（含 List 的 `_iw/_ih`）。item 全部建完后：`links` → 把对应 `List.children` 设成被共用 item 的 prefab 实例（`itemTemplate` 随之指向它）；`_resolve_item_refs` 增加 `_itemAlias` 分支（按名查表），`itemRef` 分支保留；引用找不到模板一律 `exit 3` 报错。
- `to_specs.py`：`build_unit` 不再单独调用复用；`main` 建完全部 unit 后调 `plan_item_reuse(out, stats_all)`，打印 `[reuse] <屏> <List> -> <Item>.lh（itemRender 结构一致，共用模板）`，并重算 `TOTAL prefab`。
- `SKILL.md`（标题 v1.6.21、装配表、底稿规则第 5 条、自动装配段）、`tests/test_offline.py`：`test_reuse_item_template_same_structure` 改断言 `_itemAlias/_itemName`；新增 `test_reuse_item_template_across_screens`（A 屏两同构 List 只留第一份并命名 `FashionGalaProbItem`；B 屏同构 List 标 `_alias`、同构散放 Box 标 `_itemAlias`、不同结构 Box 原样；C 屏文案不同 → 自己 `FashionGalaAwardItem`、另一形状 → `FashionGalaAwardItem2`；记账条数与规则名断言）。

### 实测（时装盛典稿，全新 `to_specs` + 构建到临时目录）

- `to_specs`：`TOTAL … prefab=25`（v1.6.20 为 20），`item_reuse/item_alias` 共 6 处：
  - `AttrDescView.rowList` → `FashionGalaSkillDescItem.lh`（跨屏：与 `SkillDescView.rowList` 模板同构）
  - `ProbView.rowList_2/3/4` → `FashionGalaProbItem.lh`（同屏：4 个竖列只留 1 份模板）
  - `SelectView.rowList_2` → `FashionGalaSelectItem.lh`（同屏）
  - `ProbView.box_01`（散放「自选大奖」格）→ `FashionGalaProbItem`（`_itemAlias`）
- 构建到临时目录 `pages/fashionGalaTmp`：只落 **4 个 item `.lh`**（SkillDescItem / ProbItem / SelectItem / GiftItem，原 8 个：AttrDescItem、ProbItem2/3/4、SelectItem2 都不再生成），6 条 `[reuse]` 解析成功，9 View + 4 Item 全部 `VALID`（`built=9 invalid=0`）；抽查落盘：`AttrDescView.rowList` 的 `itemTemplate` 指向 uuid `c45ad7c7…`（=SkillDescItem）、`ProbView` 4 个 List 全指 `988d6f60…`（=ProbItem）、`SelectView` 2 个 List 全指 `fa28c973…`、`box_01` 节点 `_$prefab=988d6f60…` 102×125。临时目录已删；正式产物 `assets/pages/fashionGala`（人工复核版）未动。
- 离线单测：新增 1 例，全套 **82 例通过**。

## [1.6.20] - 2026-12-24

新增**「同屏 item 模板共用」**：同一屏里散放的静态 Box，只要和本屏某个 `List` 的 `itemRender` 模板**结构完全一致**（同尺寸、同层数、同相对位置、同文案/皮肤），就不再单独铺一份静态层，直接引用该屏刚建的 item 预制体。来源：时装盛典稿概率公示屏的「自选大奖」`topAwardBox`（102×125 = `img_mp_huang` 底框 + `imgIcon` 道具图 + `txtRate` "25%"）与下方普通奖励 `normalRewardList` 的 item 一模一样，主人指出应直接共用 `FashionGalaProbItem.lh`，不要复制节点或另起 `ProbItem2.lh`。

### Added

- `ts_build._spec_sig(n)`：节点结构签名（递归元组）= `(类型, ((属性 k,v)…), (子签名…))`；属性只取 `_SIG_PROP_KEYS`（x/y/width/height/anchor/center/scale、skin、text/fontSize/color/align/valign/fitContent/wordWrap/bold/leading、sizeGrid、stateNum/selected、visible、repeatX/Y/spaceX/Y/scrollType），**不比节点名**；prefab 节点改比 `(prefab uuid, overrides JSON)`，带 `_comp` 的比 `_comp JSON`。
- `ts_build.reuse_item_templates(nodes, stats, ctx)`（`to_specs.build_unit` 在 `icon_itemize` 之后调用）：先收集本屏所有 `List` 的内联 `itemRender` Box（含其祖先与 List 自身标 `protected`，不被改写），按 `(item 宽, item 高, 子层签名元组)` 建索引（同签名取序号最小者）；再后序遍历整棵树，任何非保护的普通 Box 命中同一索引 → 换成 `{"type":"Prefab","itemRef":<第几个 item，0 起>,"props":{name,x,y,width,height}}`（保留原实例名与矩形），并记 `specs.decisions.md`（规则 `item_reuse(同屏结构一致)`）。
- `build_lh._resolve_item_refs`：item 预制体 `_extract_item_units` 增加 `_ord`，建完读 `.meta` 拿到 uuid 后登记 `(父 unit, ord) → (uuid, prefab_path, 名)`；主循环前把 spec 里所有 `itemRef` 解析成 `{"type":"Prefab","prefab":uuid,"prefab_path":…,"props":{name,x,y,width,height}}`，打印 `[reuse] <View> <节点> -> <Item>（同屏 item 模板共用）`；找不到对应 item 直接报错退出（exit 3），不静默降级成空节点。
- `SKILL.md`：装配表新增一行「散放 Box 与本屏某个 List 的 itemRender 结构完全一致 → 直接共用该屏 item 预制体」；底稿规则第 5 条与公共 prefab 自动装配段同步；`tests/test_offline.py` 新增 `test_reuse_item_template_same_structure`（正例：根层 `topAwardBox`、容器内嵌套 `innerAwardBox` 均打 `itemRef:0`；反例：概率文案不同 `30%`、多一层角标、尺寸不同均保持原 Box；模板自身与 List 不被改）。

### 实测（时装盛典稿）

- 全新 `to_specs`（`work3`，未人工改过）：`TOTAL … prefab=20`（v1.6.19 为 19），`item_reuse` 只命中 1 处——`FashionGalaProbView` 根下 `node_01`(102×125 @309,306)→ 该屏 `rowList` 的 item；其余 8 屏无命中、无误伤。临时输出目录验证：`[reuse] FashionGalaProbView.lh node_01 -> FashionGalaProbItem`，`validate VALID`。
- 正式产物（已复核 `work/specs.json`）：把 `FashionGalaProbView.topAwardBox` 换成 `itemRef:0` 后 `build_lh --only 5` → `[reuse] FashionGalaProbView.lh topAwardBox -> FashionGalaProbItem（同屏 item 模板共用）`，`FashionGalaProbView.lh OK nodes=12`（原 18，少了重复的 3 个静态子层）`VALID`；落盘 `topAwardBox` 节点 `_$prefab = fb7ea2e8-…`（与 `normalRewardList` 的 `itemTemplate` 同一个 `FashionGalaProbItem.lh`），尺寸/坐标 309,306,102,125 保留。
- `render_check`：ProbView `prefab` 2→3，`mean_abs_diff` 7.31 不变、`label_overflow=0`、`placeholder=0`；`list_check` `normalRewardList` 仍 OK、嫌疑 0。全套离线单测 **81 例通过**（原 80）。

## [1.6.19] - 2026-12-24

新增**「道具空壳格」语义识别**：`img_mp_huang` 底框 + 右下角纯数字数量文本的单格（≈102×102）自动换成公共 `pages/common/IconItem.lh` 实例。来源：时装盛典稿里 恭喜获得 `rewardBox`、盛典礼包行 item 里的道具格，脚本原先铺成「Image 框 + Label 数量」两层静态节点，而工程 281 处同款格子都是 `IconItem`（空壳，运行时按 itemId 填图标+数量）。

### Added

- `ts_build.icon_itemize(nodes, stats, ctx)`（在 `to_specs.build_unit` 的 `convert_children` 之后对整棵单位树后序遍历）：命中条件缺一不可——Box 尺寸 ≈102×102（`icon_item.w/h ± tol`）；**恰好两层**：① 铺满格子的底框 Image，切图基名 == `icon_item.frame`（默认 `img_mp_huang`）；② 右下角 Label（bbox 中心 ≥ `pos` = 0.6w/0.6h），文案匹配 `count_re`（默认 `^\d+(\.\d+)?[万亿]?$`）。命中后整格换成 `{"type":"Prefab","prefab":<IconItem uuid>,"prefab_path":"pages/common/IconItem.lh","props":{"name":"IconItem","x":格子左上x,"y":格子左上y}}`（不写宽高，用 prefab 根 102×102），并记入 `specs.decisions.md`（规则 `icon_item(语义格)`）。
- `rules/prefab_rules.json` 的 `icon_item` 增加 `name/frame/count_re/pos/why_semantic`；`SKILL.md` 装配表与底稿规则同步。

### 明确不命中（模型复核反例）

- 概率公示 item = `img_mp_huang` + `imgIcon`(具体道具图) + `txtRate`("25%")：三层、文案是概率不是数量 → 是已实例化的展示格，保持静态 Box / itemRender。
- 时装自选格：只有底框没有数量文本。
- 主界面底部奖励格：80% 缩放的 82×82，且带 tick/灰罩/红点等状态层（模型自行判断是否换）。

### 实测（时装盛典稿，9 屏）

- 全新 `to_specs`：prefab 计数 17→19，只命中 2 处——`FashionGalaAwardView` 根下 `rewardBox`(309,589)、`FashionGalaGiftView/giftList/itemRender` 的 `itemBox`(15,51)；概率公示 `topAwardBox`/`normalRewardList` item、时装自选 `fashionList` item、主界面 `awardSlot01..05` 均未被误伤。
- 重建 `AwardView`（4 节点）/`GiftItem`（10 节点）VALID；`render_check`：Award MAE 17.18→18.18、Gift 21.15→23.37（格子静态变空壳，属预期的运行时填充位），`label_overflow=0`、`placeholder=0`；`list_check` 5 个 List 仍全 OK、嫌疑 0。

## [1.6.18] - 2026-12-24

修复公共 prefab 实例的 **image overrides 漏写九宫格** 导致的拉伸形变：`PanelProgressBar`（进度条）的 `bgImg` / `pbImg` 在设计稿里被拉宽时，overrides 只写了 `skin / width / height / useSourceSize=false`，没写 `sizeGrid`，引擎按原图硬拉伸——端头尖角/圆角/描边被拉扁（邀请好友稿进度条 `progress_yqhy_di` 56×18 拉到 664×18 的实测反馈）。

### Fixed

- `ts_build.py` 新增 `_stretch_grid(ctx, skin, w, h)`：切图目标尺寸 ≠ 自然尺寸时取九宫格——`rules/grid_db.json`（经验库优先）→ 切图 `.meta` 的 `importer.sizeGrid`（兜底），与普通 Image 节点 `_image_props` 同一套规则（`--no-grid` 时都不套，尺寸一致/无记录时不写）。
- `ts_build.find_progress_binds`：`bgImg` 与 `pbImg` 两条 override 命中 `_stretch_grid` 就写 `"sizeGrid"`（实测 `"8,27,8,27,0"`）。`pbPl` 只是 Panel 定位不涉及贴图。
- 排查同类路径：`CommonDialogView.lh` 的 `imgBg` 在 prefab 自身已带 `sizeGrid: 223,0,175,0,0`，`override_bg` 只改宽高不会丢；`CostIconText` 图标 override 用设计稿尺寸=切图尺寸不拉伸。本次只有 `PanelProgressBar` 漏了。

### 实测（邀请好友稿）

- 重跑 `to_specs`：`bar` 实例 overrides 的 `bgImg(6t23zwld)` / `pbImg(ttqq6c00)` 均带 `sizeGrid: 8,27,8,27,0`；`build_lh` 重建 3 个 `.lh` 全部 VALID（`InviteFriendItem` 46 节点 / `InviteFriendItem2` 2 节点 / `InviteFriendView` 13 节点）；`render_check` MAE 16.16 → 16.13，`label_overflow=0`、`placeholder=0`；`list_check` 仍为 1 个 List、嫌疑 1（固定底栏）。

### 测试

- `test_progress_pair_to_panel_progress_bar`：测试切图补写 `.meta` `importer.sizeGrid: [6,10,6,6,0]`，断言 `bgImg` / `pbImg` 两条 override 都带 `"sizeGrid": "6,10,6,6,0"`（旧版无此键 → 直接失败）；全量 79 例通过。

## [1.6.17] - 2026-12-24

修复 v1.6.11 `merge_row_variants` 在**变高 List**（技能说明行，高 85~165）上的重复合并：把随行高上下挪位置的同一批层当成「独有状态元素」重复并进 item 模板，item 里出现 `grp_*_2/_3` 嵌套、重叠文案和根层残留星条（时装天赋详情两屏渲染几乎空白）。

### Fixed

- `ts_lists.merge_row_variants` 第二轮新增「同一元素判定」：同基名同类的图片/容器（`img_com_ejklsctd`/`img_wj_tfysd`/`img_wj_tfyshw`/`星` 等）与同字号同对齐的文本（左对齐看左缘、居中看中心、同槽位或水平位置差 ≤10px；颜色可不同——首行高亮绿 `#069549` vs 后续行灰 `#62626C`）都记为同槽位**数据变体**（写进 decisions 变体清单），不再作为独有状态元素追加进模板。真正独有的状态元素（如名次数字 vs 徽章、领取按钮 vs 状态章）不受影响。
- 实测时装稿 `FashionSkillDetailView` / `FashionAttrDetailView`：item 模板从 32 节点（嵌套重复、两个重叠文案）恢复为 9 节点（行底 + 内框 + 星条 prefab + 星数/说明两段文案），`并入 0 个独有状态元素`；`render_check` 详情两屏 MAE 34.1 → 30.97，5 个视图全部 VALID，`list_check` 2 个 List、嫌疑 0。

### 兼容

- `bt_cc03_v1613` 7 屏 `specs.json` 与修复前逐字节一致；单测 79 例全过（新增 `test_variable_height_rows_do_not_duplicate_template_nodes`；测试收尾：把重叠的竖排两态页签用例合并为普通层/`pixel:true` 双分支 1 例 `test_multistate_tab_short_row_normalized`，命名契约静态守卫从只看 `to_specs.py` 扩到扫整个 `scripts/`）。

## [1.6.16] - 2026-12-24

`to_specs.py` 从 3629 行单文件拆成 **7 个按职责分层的 `ts_*` 模块 + 精简入口**，并把 5 个最难读的长函数拆成阶段函数；**行为零变化**（真实工程 `specs.json` 逐字节一致、端到端 MAE 不变）。同时修掉一个跨画板 `id()` 复用导致的输出不确定隐患。

### Changed

- **模块拆分（入口兼容）**：`scripts/to_specs.py` 只保留 CLI、阶段编排与 re-export（3629 → 421 行），实现按职责分到：
  - `ts_config.py`（187 行）：规则加载（`load_asset_rules` / `load_alias` / `load_prefab_rules` / `load_rules`）+ **唯一可变配置源**（`ALIAS_CFG` / `ASSET_RULES` / `ATLAS_ORDER` / `AUTO_GROUP` / `AUTO_NODE_IDS` / `MISSING_PREFIX` / `PREFAB_CFG` / `SURFACE_MAX_FRAC`），`--rules` 覆盖由 `to_specs.setup_config` 写回本模块，其余模块统一 `import ts_config as C` 经 `C.X` 读写；
  - `ts_names.py`（213 行）：ASCII 清洗、占位名登记、`polish_tree`；
  - `ts_assets.py`（258 行）：`Atlas` 索引与素材检索 `SearchIndex`；
  - `ts_geom.py`（363 行）：几何/判定纯函数（`_rect`/`_rarea`/`_vkind`/`_size_mismatch`/按钮选中检测等）；
  - `ts_layout.py`（664 行）：自动分组 `auto_group` 与网格提升 `promote_grids`；
  - `ts_lists.py`（597 行）：List 区识别与 item 变体合并（`find_groups`/`find_vstack_groups`/`find_flat_rows`/`merge_contained_stacks`/`merge_row_variants`）；
  - `ts_build.py`（1126 行）：节点构造、prefab 绑定、List 合成。
  外部 `import to_specs` 的符号全部保持同一对象（`Atlas`/`_size_mismatch`/`promote_grids`/`load_asset_rules`/`make_node`…），既有调用方与测试不用改。
- **长函数缩短（只拆阶段、不改逻辑）**：
  - `main`：331 → 47 行，拆出 `parse_args` / `setup_config` / `build_context` / `check_view_names` / `build_unit` / `write_decisions` / `write_missing_md` / `print_missing_report`；
  - `auto_group`：278 → 27 行（`_ag_surface_absorb` / `_ag_collapse` / `_ag_dissolve` / `_ag_merge_grid_lists` / `_ag_merge_overlap` / `_ag_band_leaves`）+ `promote_grids`：231 → 27 行（`_pg_collect` / `_pg_fam` / `_pg_rows_runs` / `_pg_cands` / `_pg_emit`）；
  - `make_node`：278 → 31 行（`_solid_color_node` / `_text_node` / `_lookup_image_skin` / `_image_props` / `_button_state` / `_button_label` / `_button_decision` / `_button_from_image` / `_image_node`）；
  - `convert_children`：130 → 17 行（`_prefab_and_merge` / `_interleave_nodes` / `_collect_list_groups` / `_emit_nodes`）。

### Fixed

- **`AUTO_NODE_IDS` 跨画板 `id()` 复用导致输出不确定**：该集合存 `id(node)`，上一画板节点释放后地址被下一画板新节点复用，`tidy()` 排序会误判为自动分组节点，`BreakThroughBuffPresetView.lh` 的 `txt_2` 与 `grp_jbxt_klsdi_2` 顺序随机互换。改为 `build_unit` 开头 `C.AUTO_NODE_IDS.clear()`，每画板独立；连续 3 次运行 `specs.json` 逐字节一致（`make_naming_plan.py` 中该屏路径映射同步更新）。

### 准确度 / 效率保障

- 拆分分 4 个阶段（拆分 → `main` 重构 → `ts_layout` 重构 → `ts_build` 重构）逐步验证，每阶段用 `bt_cc03_v1613` 真实 raw-tree 重跑 `to_specs` 并与基线 `cmp`：`specs.json` 逐字节一致、日志一致。
- 端到端 `run_v1613.sh` 全绿：`built=7 invalid=0`、12 `.lh` VALID、`label_overflow=0`、`placeholder=0`，MAE 11.43 / 11.67 / 16.18 / 13.78 / 13.75 / 14.63 / 39.21（与 v1.6.15 完全一致）；`list_check` 5 个 List、嫌疑 2（固定栏 + 提示气泡，可接受）。
- 单测 79 例全过（新增 `TestModuleSplit` 4 例：模块与 re-export 契约、可变配置单源、入口与长函数长度上限防反弹、每画板清理 `AUTO_NODE_IDS`；并把 v1.6.15「无写死业务名」扫描从只看 `to_specs.py` 扩到全部 `scripts/*.py`，防止旧业务名从子模块溜回来）。
- `SKILL.md` / `README.md` 同步 v1.6.16（模块结构与「改哪类逻辑去哪个模块」速查）。

## [1.6.15] - 2026-12-24

代码体检：**把项目专属写死点从脚本挪到 rules 配置，语义判断继续交模型；同时去掉重复/死代码并加固 IDE 构建**（准确度与效率不降）。

### Changed

- **配置驱动（减少写死）**：新增 `rules/asset_rules.json`（`atlas_order` 目录优先级、`missing_prefix`、`asset_search_pref`、`icon_exclude_prefix`、`surface_max_frac`）；`to_specs.py` 新增 `load_asset_rules()`，`--rules <dir>` 可整体覆盖（原先只在导入时读技能自带 rules）。脚本默认只保留通用值，项目专属目录顺序/前缀/阈值全在配置里。
- **删除业务名 fallback**：`head_cluster` 的 `img_zjm_txk2` / `img_mp_*` / `img_wj_head*`、`star_row` 的 `img_com_star`、`classify_missing` 的 `img_wj_/img_com_/btn_` 白名单等代码内硬编码全部移除（规则文件 `rules/prefab_rules.json` / `rules/asset_rules.json` 已有对应项）；规则缺项时跳过装配并记账，不让旧游戏名在别的项目里幽灵生效。
- **单源公共函数**：`scripts/common.py` 提供 `default_project()`，替换 `to_specs.py` / `render_check.py` / `build_lh.py` / `pipeline.py` 中 4 份逐字重复的 `_default_project`。
- **死代码清理**：删除未被调用（含测试）的 `_reddot_comp`；`_size_mismatch` 被 2 个单测直接调用，保留。

### Fixed

- `build_lh.py` 新增 `SCENE_GUARD_CODE`：构建前检测 IDE `activeScene` 是否停在 prefab 编辑模式（如 `pages/common/Button1.lh`），若是则自动 `closeScene` 并切回普通空白场景，避免「不能将预制体加入自身」导致整批 BUILD FAIL（v1.6.14 实测踩坑）。

### 准确度 / 效率保障

- 单测 75 例全过（新增 `TestConfigDriven` 4 例：`load_asset_rules` 覆盖、无业务名 fallback、`default_project` 单源、`build_lh` 场景守卫）。
- 实测 `jun02/skilltest/bt_cc03_v1613` 全流水线重跑：12 `.lh` VALID；MAE 11.43 / 11.67 / 16.18 / 13.78 / 13.75 / 14.63 / 39.21；`label_overflow=0`、`placeholder=0`；`list_check` 5 个 List、嫌疑 2（固定栏 + 提示气泡，可接受）——与 v1.6.14 完全一致，零回归。
- `SKILL.md` / `README.md` 同步 v1.6.15，并写明「写死点与模型判断边界」。

## [1.6.14] - 2026-12-24

纠正 [1.6.13] 对共用 `Button1/Button2` prefab 的误判：**共用 Button1/2 必须保留**（主人：「Button1/2 被我理解为 box 只有一个节点的模式，是我理解错误导致的，还是改回来」）。

### Fixed

- `rules/prefab_rules.json` 的 `buttons` 两条恢复 `prefab: "pages/common/Button1.lh"` / `"pages/common/Button2.lh"` + `label_child: "btn"`；`btn_com_huangs` / `btn_com_lans` 重新装配为共用 prefab 实例（中心 anchor 0.5、设计稿文字写进 `btn.label` override、`--reddot` 挂 `_$comp`）。
- 区分两件事：① 工程共用的 `Button1/Button2` 预制体根 Box 下唯一子节点 `btn` 是**工程固有结构**，所有界面共用，不拆不改；② `polish_tree` 的「单孩子纯 Box 组塌缩」只作用于脚本自己生成的纯 Box 容器（以及删空 Box、Root 唯一纯 Box 外壳拆掉），不会碰 prefab 实例。
- 避免与 prefab 内部 `btn` 重名的做法：**外层实例名由模型语义命名**（`btnCancel` / `btnConfirm` / `btnClaim` / `btnConfirm` …），通过 `regroup_plan.json` 落地；不再另造 `btn_*` 包装 Box。
- 测试恢复 `test_button_skin_to_button1_prefab`；`TestNamingContract.test_common_button_rules_keep_shared_prefab` 断言共用 prefab 规则不被再次撤销；单测 71 例全过。
- 实测 `jun02/skilltest/bt_cc03_v1613`（`regroup_plan.json` 160 ops，路径表随 prefab 吸收更新）：12 个 `.lh` VALID；MAE 11.43 / 11.67 / 16.18 / 13.78 / 13.75 / 14.63 / 39.21；`label_overflow=0`、`placeholder=0`；`list_check` 5 个 List、嫌疑 2（固定栏 + 提示气泡，可接受）。
- 排障记录：IDE 若正打开 `pages/common/Button1.lh` 预制体编辑场景，`build_lh` 实例化 Button1 会报「不能将预制体加入自身」；需先 `closeScene` 该预制体场景并切回空白场景再构建。
- `SKILL.md` / `README.md` 同步到 v1.6.14，并在 [1.6.13] 节标注按钮 plain 改动已被撤销。

## [1.6.13] - 2026-12-24

> 注：本节「通用按钮不再包 Button1/Button2 prefab、改 `plain: true`」的做法已在 [1.6.14] 撤销——共用 Button1/2 必须保留。

主人评审意见落地：**只有一个孩子的纯 Box 组不单独成组**、**按钮不再包 `btn` 包装预制体**、**命名可读性回到第一版做法（模型语义命名）**。

### Changed

- **命名交回模型（撤掉 v1.6.13 草稿里的脚本猜名）**：`to_specs.py` 不再按文案/皮肤把占位名改写成 `txt_rank` / `txt_attrValue` / `box_color` / `txt_num` 这类满屏同构的「假可读」名（结构读不出来，比占位名更差）。只保留 `sanitize_names` ASCII 清洗，并把仍是占位名的节点（`txt`、`txt_3`、`box_284`、`grp_273`、`a6aab9`、`i215` …）连同**路径 + 类型 + 文案/切图线索**登记进 `specs.decisions.md`「待语义命名（脚本不猜名字；交模型）」。语义名由模型看 `regroup.py outline` 后写 `regroup_plan.json`、`regroup.py apply` 落地（第一版做法：`footerBar` / `buffBonusBox` / `cellCritUp` / `card01` / `selectBonusBox` …）。
- **层级整理 `polish_tree`（只动结构、不改名；`--no-tidy` 可关）**：① 空 Box（无孩子且无 bgColor/skin/graphics）删除；② 只有一个孩子的纯 Box 组塌缩——孩子提级、坐标加组偏移、绝对位置不变；③ 视图 Root 唯一的纯 Box 外壳拆掉（孩子提级到 Root）。记账进 decisions.md「层级整理（脚本自动，v1.6.13；只动结构、不改名）」。
- **通用按钮皮肤不再包 `Button1/Button2` prefab**：`rules/prefab_rules.json` 的 `buttons` 两条改 `plain: true` → `btn_com_huangs` / `btn_com_lans` 直接生成单态 `Button`（`stateNum=1`、`skin` 对应切图、挂 `Button.ts`、文字居中→`Button.label/labelSize/labelColors`、偏在可见内容区→子 Label；`--reddot` 仍可追加 `Reddot.ts`）。去掉预制体根 Box 下唯一子节点 `btn` 的重复命名与多余包装层。
- `.lh` 文件名同步回第一版语义名（`--names "组 254=BreakThroughRankAwardView,组 278=BreakThroughRewardView,组 277 拷贝=BreakThroughBuffRelpaceView,组 10 拷贝=BreakThroughBuffPresetOpenView,组 10=BreakThroughBuffPresetView,散件屏@2300(组 277)=BreakThroughBuffSelectView,组 7=BreakThroughView"`）。

### 实测（`jun02/skilltest/bt_cc03_v1613/`）

- `to_specs`：`img=137 label=118(折行12) box=35 list=5 button=13 prefab=9 grid=46 group=91 pxfit=1`；待命名 130 个（View01 15 / View02 4 / View03 27 / View04 21 / View05 12 / View06 15 / View07 36）；层级整理 3 处 Root 纯 Box 外壳拆掉（`box_8`×2、`box_277`）。
- 模型 `regroup_plan.json`：161 条 `rename`（View01~06 全量语义命名；View06 沿用第一版词表 `footerBar`/`img_panelBg`/`buffBonusBox`/`buffTitleBox`/`txtBuffTitle`/`buffGridBox`/`tipBox`/`txtTipTitle`/`txtTipBonus`/`selectBonusBox`/`txtSelectTitle`，新增 `cardGrid`/`cardBody`/`cardItem`/`cardBadge`/`txtCardBonus` 等）。
- View03 复核补丁 `patch_v1613_view03b.py`（语义名版）：4×2 `buffGridList`（rel(9,140) 527×282，模板 107×132），选中框 `img_cardSelected` 并进模板 `cardItem` (−10,−7)，当前加成值 `txtCurrentValue` 挂回 `currentBonusCard`（Label 锚点 0.5/0.5 → 相对 (49.5,132)，abs 左上 (304,464)）。
- 交付 12 个 `.lh` 全 VALID：`BreakThroughRankAwardView` / `Reward` / `BuffRelpace` / `BuffPresetOpen` / `BuffPreset` / `BuffSelect` / `BreakThroughView` + 5 个 Item（`BreakThroughBuffSelectItem`、`BreakThroughBuffSelectItem2` 等）。旧 `View01~07*.lh` 已从工程输出目录清除。
- `render_check` MAE：11.43 / 10.70 / 16.18 / 13.46 / 13.40 / 14.63 / 37.28；`label_overflow=0`、`placeholder=0`。
- `list_check`：5 个 List，嫌疑 2（`rankList` 固定栏 `img_selfRankBg`/`txtSelfTag`；`buffGridList` 提示气泡 `img_tipBg`/`txtTipTitle`/`txtTipBonus`）——均为固定层可接受；`stageList`/`buffGridList(View03)`/`cardGrid` OK。
- 单测 69 例全过：新增 `test_tidy_collapse_single_child_pure_box`、`test_junk_names_flagged_not_guessed`、`TestNamingContract`（按钮规则必须 `plain` 无 prefab；`to_specs` 不得再有 `_label_role`/`_box_new_name` 猜名）；`test_button_skin_to_button1_prefab` → `test_button_skin_plain_button_not_prefab`；容器边界用例改断言 Root 纯 Box 外壳拆掉、孩子提级到 Root。

## [1.6.12] - 2026-12-24

纠正 v1.6.11 对选中态高亮框的处理：**高亮框属于 item 内部的状态特性**，不得作为压在 List 上的叠加层（「List 区域严禁多层叠加」）。

### Fixed

- **选中态高亮框并进 item 模板，不再是 List 上的叠加层**（主人纠正：v1.6.11「首张高亮框拆壳只留边框叠在 List 上」明显不符合「List 区域严禁多层叠加」，高亮选中也属于 item 内部特性）：
  - `to_specs.py` `promote_grids`：wrap 外壳（`grp_zz_rwxz` 这类包着格子 + 边框的盒子）**不再记作 overlay**；把 wrap 里除格子本身外的边框/光效子节点按「wrap 原点 − 格子原点」平移（新增 `_shift_spec`：深拷贝规格节点并平移 `props.x/y`）后 append 到模板 children **最后**（= 绘制最上层，盖在卡片/角标之上，运行时按选中态显隐）；wrap 外壳整块从兄弟节点移除（`mem_ids` 同时排除格子与 wrap）。
  - 记账：`并入 N 个独有元素（…、高亮框名）`、`选中态高亮框并进模板（随 item 状态显隐，不压在 List 上）`、`stats["lists"]` 追加「选中态高亮框并入 item: …」。
  - 仍保留为叠加层的只有真正浮动的外部提示（气泡 `grp_com_tipsak` 等，与网格区交集 ≤30%），挪到 List 之后画在上层，`list_check` 列为嫌疑层由模型判可接受。
  - 实测 `jun02/skilltest/bt_cc03_v1612`（从 v1611 复制 raw，重跑 to_specs + View03 复核补丁 + build_lh + render_check + list_check）：
    - View06 `gridList r3x1 521x165`：高亮框 `img_zz_rwxz` 169×188@(−14,−13) 并入模板最上层（`View06Item.lh` 7 节点），wrap 外壳 `grp_zz_rwxz` 整块移除；`gridList_2 r4x2` 模板并入 3 个独有元素（`txt_暴击率`、`grp_sd_ptm_缩放80%`、`txt_20-10解锁`），`View06Item2.lh` 10 节点。
    - View03 `buffGridList r4x2`（复核补丁换成 `patch_v1612_view03.py`）：选中框 `img_com_djxz` 从 `box_275→grp_com_djxz` 平移（−10,−7）后插进模板 `grp_mp_zi2` 的 `grp_sd_ptm1_80` 之前（角标/图标之上、文本之下），`box_275_3` 外壳整块移除，`txt_3000` 提为 `box_273_2` 子节点；`View03Item.lh` 8 节点。
    - 12 个 `.lh` 全 VALID；render_check MAE 11.43 / 11.67 / 16.18 / 13.78 / 13.75 / 14.63 / 39.21（View03/View06 是动态区，按模板重复渲染时每格都画出选中态框，不看 MAE）。
    - `list_check`：View03 `buffGridList` **OK**（原 `img_com_djxz` 叠加嫌疑消失）、View06 `gridList` **OK**（原 `img_zz_rwxz` 叠加嫌疑消失）、View06 `gridList_2` 仍 REVIEW 3 层（提示气泡 `img_com_tipsak`/`txt_3`/`txt_15`，固定提示、可接受）、View01 `rowList` REVIEW 2 层（固定栏 `img_phb_kls`/`txt`，可接受）、View02 OK → 「List 5 个，嫌疑 2 个」均为可接受固定层。
    - 模拟图确认：`list_03_buffGridList.png` / `list_06_gridList.png` 的「只放 1 个 item」与「N 项静态」每项都自带高亮框叠在卡片上、角标在其上（高亮框随 item 复制，不再是全局一层）。
- 单测 67 例全过（`test_promote_grids_4x2_and_3x1` 更新：3×1 输出 `["gridList","txt_title"]` 无外壳兄弟、item children `["img_card","box_in","img_hl"]`、`img_hl` −14,−13 169×188、记账含「选中态高亮框并进模板」「选中态高亮框并入 item」）。
- `SKILL.md` / `README.md`：4e 改为「高亮框/光效外壳 = 选中态 → 边框子节点并进 item 模板最上层、外壳整块移除、不得作叠加层」；List 区域校验嫌疑层分类同步（选中高亮框不再算可接受固定层，必须并进 item）；版本 v1.6.12。

## [1.6.11] - 2026-12-24

> 注：本节「高亮框拆壳只留边框叠在 List 上 / 外壳作叠加层」的做法已在 [1.6.12] 纠正——高亮框属于 item 内部状态特性，应并进模板、不作叠加层。

List 的单个 item 模板要合并设计稿多个 item 的**状态特性**；规则网格（4x2 / 3x1）大胆优先成 `gridList`。

### Added

- `to_specs.py` `merge_row_variants(tpl_children, other_items, tb, stats, list_label)`（`make_list`/`make_vlist` 共用）：设计稿同一 List 里各 item 长得不一样，只是告诉开发「这个 item 会有这些状态」——做单个 item 模板（itemRender）时合并各 item 的特性：
  - **同槽位同类变体**（`img_phb_mq01缩放70%`→`02/03` 皮肤、`img_ggzj_wdd`→`ywch` 状态章、名次文本 `4`→`5`（同字号同色））不重复加节点，只记入 decisions `同槽位变体 …`（运行时换 skin/text）；
  - 模板没有的**独有状态元素**（同槽位不同元素：名次徽章图 vs 名次数字 `4`；`领取` 按钮 vs `未达成/已完成` 状态章）并进模板（`并入 N 个独有状态元素（…）`）；设计稿调色/调整层（色相/饱和度/曲线/色阶…）不是状态元素，忽略；
  - 并入的 extras 放在 raw 列表**最前**（=绘制最上层）——放末尾会被行底图 `img_jbxt_klsdi` 盖住，单 item 模拟图里徽章与名次数字整块消失；`others` 改为「除模板节点自身外的全部 item」（网格模板不一定是首格）。
- `to_specs.py` `promote_grids`（`convert_children` 末尾，`auto_group` 之后）：**规格层的规则网格 → `gridList`**（`repeatX=列数 repeatY=行数`，`spaceX/Y` 按格心距，`x/y`=网格左上）：
  - 同层 ≥3 个尺寸相近的 Box 格子/卡片排成规则网格：尺寸容差 `max(8, 12%)`（角标/光效让格子 bbox 差几像素）；行内列距 `max(4, 6%)`、列对齐 `±max(8, 5% 列距)`、行距一致；单行 ≥3 列，多行每行等列；
  - 模板取「中位尺寸里最靠左上」的一格（避免被光效撑大的格子当模板），`_merge_spec_variants` 合并其余格子的状态特性（同槽位皮肤/文本变体只记账——`img_ggzj_kd02→img_mp_zi`、`20-10解锁→暴击率` 等；独有元素如角标 `grp_sd_ptm_80` 并入模板）；
  - **高亮框拆壳**：外层 Box（2~3 孩子、含 1 个 ≥50% 面积的子 Box，且子 Box 的归一名也是同层某个 Box 的名字族——防把卡片自身「底图+内容 Box」误拆）→ 子 Box 当格子，外壳只留边框当叠加层；
  - 网格上的**叠加层**（外壳/提示气泡，与网格区交集 ≤30% 网格局面积）保留为兄弟并**挪到 List 之后画在上层**（否则高亮框被卡片盖住只剩暗边）；>30% 压住就不算网格；同屏多个网格自动 `gridList` / `gridList_2`（`stats["_grid_names"]` 页内去重）；
  - decisions 记 `网格 r4x2 合并 8 个格子的状态特性：并入 N 个独有元素（…）；同槽位变体 …` 与 `叠加层保留: …`。
- `build_lh.py` 无需改：`View06Item.lh` / `View06Item2.lh` 两个 item 自动建出并实例化。

### Changed

- 实测 breakThroughAI（`jun02/skilltest/bt_cc03_v170`，重跑 to_specs + View03 复核补丁 + build + render_check + list_check）：
  - View01 `rowList r1x5`：模板并入名次数字 `4`（徽章图 `img_phb_mq01` 在上、`4` 叠在上层可见），`mq02/03`、`4→5` 只记变体；单 item 模拟图不再「露馅」；MAE 11.43。
  - View02 `rowList r1x4`：模板并入 `img_ggzj_wdd` 状态章，`img_ggzj_ywch` 记变体；单 item 模拟里 `领取` 按钮 + `未达成` 章都在；MAE 11.67。
  - View06（散件屏@2300）：`box_12` → **`gridList_2 r4x2 494.5x223`**（8 个加成格：空槽「20-10 解锁」与已镶嵌「图标+暴击率+角标 3」合并成一个模板，提示气泡 `grp_com_tipsak` 保留为上层叠加层）；`box_273_2` → **`gridList r3x1 521x165`**（3 张选择卡，首张高亮框 `grp_zz_rwxz` 拆壳只留边框叠在 List 上）；新出 `View06Item.lh`（7 节点）/`View06Item2.lh`（9 节点）；12 个 `.lh` 全 VALID，View06 MAE 14.33（未做成 List 时为 14.20，静态按模板重复渲染、个别格状态与设计稿不同属正常；View07 未动仍 39.21）。
  - `list_check`：View06 两个网格进表（`gridList r3x1` / `gridList_2 r4x2`，嫌疑层为气泡/高亮框，属可接受固定浮动层）。
- 单测 67 例（新增 `test_merge_row_variants_merges_states`、`test_promote_grids_4x2_and_3x1`；`test_row_scoped_badges_absorbed_into_item` 更新：名次数字 `4` 现在并进 item 模板、只在 List 内不在根层）。
- `SKILL.md` / `README.md`：List 使用规则新增 4d「单个 item 模板合并各 item 状态特性」、4e「规则网格大胆优先成 gridList」；「List 区域校验」实测沉淀更新 View06 已由 `promote_grids` 自动成网格。

## [1.6.10] - 2026-12-24

按钮上的设计稿文字必须跟着按钮走（单态按钮也吸收）。

### Changed

- `to_specs.py` 按钮文字吸收从「仅 `stateNum>=2` 多态 → `Button.label`」扩到单态（主人反馈 View01 底栏「积分排名」留成独立 `txt` 被按钮切图盖住、不随按钮走）：
  - 文字中心在按钮节点矩形正中（±6px）→ `Button.label` + `labelSize` + `labelColors = 字色×3`（`sn>=2` 分支保持未选 `#676989`/选中 `#fffdfa` 规则不变）；
  - 不居中（切图带透明留白把节点矩形撑高：`btn_bjxt_hynv02` 172×120@-60，可见药丸只有下半 60；或文字居中于药丸）→ 吸成 **Button 的子 Label**（设计稿相对坐标、`anchorX/Y=0.5`、`fitContent=yes`，工程先例 `ChatItem.jtQzBtn`/`ConquestView.btnStory` 等 36 处 Button 带子节点）；`decisions.md` 记「吸收按钮上的设计稿文本「X」→ Button 子 Label（…随按钮移动）」。
- `render_check.py`：Button 画出普通子节点（`_$child` 里的 Label/Image/Box/Button），子 Label 跟着按钮画；`build_lh.py` 子 Label 走通用 children 写回（IDE `VALID`）。
- 实测 breakThroughAI View01：`box_285` = `grp_bj_nvdizh{img_bj_nvdizh, txt「排名奖励」(未选页签文案，不在按钮上)}` + `btn_bjxt_hynv02{Button 172×120@-60, 子 Label txt_label「积分排名」26px #a25e1b @86,89.5 anchor 0.5}` → 渲染底栏黄色药丸上出现「积分排名」，与设计稿一致；View01 MAE 11.51→11.39；10 个 `.lh` 全 VALID。
- 单测 65 例（新增 `test_button_text_follows_button`：透明留白单态按钮→子 Label、居中单态按钮→`Button.label`、两级都不留同级独立文本）。

## [1.6.9] - 2026-12-24

List 区域校验：静态模拟 1 个 / N 个 item + 非联动层扫描；行内动态内容吸进 item。

### Added

- `to_specs.py`：`absorb_inside_rows()`——合并行（带 `_merge_key` 的 container）之外、整层落在某行 bbox（±2px）内的根层非容器小层（面积 ≤ 1/4 画布；名次徽章 `img_phb_mq01/02/03缩放*`、名次数字 `4`/`5` 等）是**行内动态内容**，插进该行 `children` 最前成为 item 的一部分，不再留在根层当静态层（模板只留首行那份，其余行是同槽位数据变体）。留在根层的旧行为：静态图像素对得上，但只放 1 项/滚动/换数据时徽章 2/3、数字 4 漂在原位露馅。`specs.decisions.md` 新增「List 区域（n）」一节 + `行内动态层吸进 item: …` 记账。
- `scripts/list_check.py`（pipeline 在 `render_check` 之后必跑）：对每个 List 离线渲染三栏并排图 `list_NN_<listName>.png`（设计稿同区域 / 把 `repeatX,Y` 改 1×1 只放 1 个 item / 按设计稿数量静态铺开）+ 几何扫描「画在 List 之上（z 更高）、与 List 矩形相交 >24px²、又不属于该 List」的非联动叠加层 → `list_check.md` 逐 List 一行（区域/排布/item 尺寸/嫌疑层 rect 与覆盖率/结论）。层在 List 之下属背景正常；叠在上面才可疑（固定底栏、选中高亮框可接受，散落图标文字必须修）。`--strict` 有嫌疑时 exit 5，默认只报告。
- `pipeline.py`：接入 `list_check.py`，产物多打印 `List 校验: <work>/list_check.md`。
- 单测 64 例（新增 `test_row_scoped_badges_absorbed_into_item`、`test_list_check_unlinked_overlay_and_sim`）。

### Changed

- `SKILL.md`：模型必做增至四条——第 3 条「List 区域必须逐区校验」（读 `list_check.md` + 三栏模拟图判不联动残留，判嫌疑层两类，反向查该成未成的网格/行）；List 规则新增 4c「行内动态内容必须吸进 item」与「List 区域校验（v1.6.9）」说明。
- 实测 breakThroughAI（清空 `pages/breakThroughAI` 后完整重跑）：10 个 `.lh` 全 VALID；View01 `rowList r1x5 594x604` 模板含 `img_phb_mq01`（徽章 02/03、数字 4 不再留在根层），单 item 模拟无残留；模型复核发现 View03 原「中列 2 格纵向 List」是误判 → 重组为 `buffGridList`（4×2，item 107×132，spaceX=33 spaceY=18，选中框 `img_com_djxz` 单独叠第 1 格，`txt_3000` 提出），`View03Item.lh` 7 节点 VALID；遗留嫌疑层：View01 `img_phb_kls`+`txt`（未上榜固定栏）、View03 `img_com_djxz`（选中框）均为可接受固定层；View04/05 优先级 5 行、View06 BUFF 4×2 格 = 该成未成，记入复核结论待规则化。

## [1.6.8] - 2026-12-24

嵌套同行合并且重申「大模型必须参与流程」：

### Changed

- `to_specs.py` 新增 `merge_contained_stacks()`：两组纵向等距叠套的 container（外层行背景「组 253…」+ 内层玩家信息「组 284…」，行数相同、行距一致 122、内层每行整个落在该行外层 bbox 内）→ 合并成一行一个 container（raw 上层在前：内层 children + 外层 children），主循环用合并后节点替换。View01 由「rowList + rowList_2 两块区域重叠、item 互为包含」变为**单个 `rowList img_jbxt_klsdi r1x5 594x604 spaceY=6`**，item 含行底/分隔线/积分/名字/headItem。
- `build_lh.py` item 抽取随之为 View01 单 item：`View01Item.lh`（12 节点 VALID）；`View01Item2.lh` 不再产生。
- `SKILL.md`：新增「大模型必须参与（本 skill 不是纯脚本）」——脚本出确定性事实，模型做结构语义复核（读 outline/decisions/对比图，识别该成/不该成 List、prefab 选型、层级命名）；程序规则认不出的由模型用 `regroup.py` 或直接改 `specs.json` 兜底并重建，规则缺口回写脚本+单测。「出完就收工」不等于跳过模型结构复核。
- 实测 breakThroughAI：47s，10 个 `.lh`（7 View + 3 Item）全 VALID；View01 单 List；MAE 不变 10.73 / 12.10 / 13.53 / 13.78 / 13.75 / 12.65 / 39.21。

## [1.6.7] - 2026-12-24

List 使用规则按主人定案重做（做 UI 不只看设计稿贴不贴合，还要看实际动态应用）：

### Changed

- `to_specs.py`：List 区严禁多层叠加——候选 List 矩形内有非组内兄弟层（如 FashionStarUpView 两卡之间的箭头 `img_wj_xiayjjt`）→ 拒绝成 List（日志 `拒绝成 List(区域叠加)`），退回普通 Box 组（`box_04`/`box_04_2`）。
- `to_specs.py`：变高纵向 List——`find_vstack_groups()` 按「同宽同左、不重叠、相邻间隔一致 0..24px、主图（整宽底图）同名」识别多个 container；`make_vlist()` 生成垂直 List（模板取首项、`spaceY`=间隔、`repeatY`=项数）。天赋详情两屏的 7 个星级条（主图 `img_com_ejklsctd` 宽 576，高 85/85/85/137/85/165/165，间隔 7）→ `rowList r1x7 576x849 变高[85,85,85,137,85,165,165] spaceY=7`。
- `build_lh.py`：**itemRender 抽成独立 `.lh`**（工程惯例，参考 `Act10010Item.lh` / `LingqiSkillItem.lh` 等）：先把内联 Box itemRender 建成同目录 `<View基名>Item.lh`（多 List 依次 `Item2`…），fix 后读 `.lh.meta` uuid 并校验 VALID，再把 View 里 List 的唯一孩子换成该 item 的 prefab 实例（`itemTemplate._$ref` 指向它）。本次产出 `FashionSkillDetailItem.lh`、`FashionAttrDetailItem.lh`（各 12 节点 VALID）。
- 规则明确：做成 List 的区域是动态部分，**不看 MAE 下降**（静态渲染按模板重复，天赋两屏 MAE 24→31 属预期）；**非动态部分仍与设计稿一致**。
- 单测 62 例（新增 `test_list_rejected_when_sibling_overlaps_area`、`test_variable_height_vertical_list`）。

## [1.6.5] - 2026-12-24

图片尺寸规则改为「**拉伸优先，变形走九宫格**」（主人定案，一条规则替代 preview 像素拟合）：

### Changed

- `to_specs.py`：删除 `pixel_natural_fit()` 及其调用——图片一律按设计稿 raw bbox（x/y/宽/高）出，不再被 preview 像素误差改成切图自然尺寸。
- 拉伸会变形（节点尺寸 ≠ 切图自然尺寸）时仍自动写九宫格 `sizeGrid`（`rules/grid_db.json` 经验值优先，其次切图 `.meta` 的 `importer.sizeGrid`）。
- 保留透明留白素材的内容区 bbox 对齐（`_alpha_bbox`/`_bbox_fit`，服装卡牌名字底 `img_wjsz_szkpmzd` 同款）。
- 背景：时装 `img_zqmj_kpxz`（设计 194×384 / 工程旧图 194×278 发光框）曾被拟合回 278，且 preview 比对被卡牌遮挡污染而判错。新规则下 194×384 + `sizeGrid: 124,0,129,0,0`，卡区局部 MAE 25.47→18.79，整屏 27.83→27.41 / 26.03→25.33（其余三屏也各降 0.7 左右）。
- `SKILL.md` / `README.md`：写入「图片尺寸规则」；「出完就收工」补一条——**出完必须用 present_files 展示对比图**（`check_sheet.png` + 各屏 `check_NN_side.png`），方便主人一眼定位。
- 单测 60 例更新（`test_pixel_layer_stretches_to_design_size`、`test_ratio_mismatch_button_keeps_design_bbox`）。

## [1.6.4] - 2026-12-24

删掉 v1.6.0/v1.6.1 引入的 `--no-check` / `--no-fit`（及 `--fit` / `--check`）跳过开关：render_check、preview 像素实测摆法拟合本就是完整流程的一部分，不该开关化。

### Changed

- `pipeline.py`：移除 `--fit/--no-fit/--check/--no-check`；固定跑 `to_specs → build_lh → render_check`，产物总打印 `渲染对比` 路径。保留 `LAYA_UI_DEV=1` dev 模式提示。
- `to_specs.py`：移除 `--fit/--no-fit` 参数与 `Ctx.fit_pixel`；`pixel_natural_fit` 回无条件执行（仅按 `pixel:true`/`_size_mismatch` 自身规则）。
- `SKILL.md` / `README.md`：删掉全部快出开关说明，改为「完整流程，没有跳过开关」；长尾复核仍只在 dev 模式（`LAYA_UI_DEV=1`）做，实际使用出完汇报即结束。
- 单测 60 例：删去 `--no-fit` 断言，其余不变。

## [1.6.3] - 2026-12-24

把「出完 `.lh` 后的长尾复核/分析」收进 **dev 模式**：开发、打磨技能时用来自己发现问题；实际使用不需要、默认不做。

### Changed

- `SKILL.md`：「出完就收工」注明是**实际使用默认**；新增「**dev 模式**（`LAYA_UI_DEV=1` 或主人明说 dev/调技能/排查脚本）」才自动展开长尾复核——逐屏放大 `check_NN_side.png`、扫像素差找偏移、手改 `specs.json` 验证规则、重跑 build/render、全量 verify_refs/单测回归；dev 里发现的问题沉淀进 CHANGELOG/单测/规则，别把耗时带回默认流程。
- `pipeline.py`：读环境变量 `LAYA_UI_DEV`（`1/true/yes/on`）——开启时在产物前打印「dev 模式」复核提示；不影响任何产物/校验。默认全套功能（auto_group、regroup.py、render_check、摆法拟合、缺图守卫、`_pv/` 门禁）一律不变。

## [1.6.2] - 2026-12-24

功能不变（render_check、摆法拟合默认都在），只削「出完 `.lh` 后的长尾分析」：22 分钟里 `.lh` 几分钟就出了，后面全是逐屏放大对位、手改 specs、重编重渲染之类的复核。

### Changed

- `SKILL.md`：新增「出完就收工（最重要，别拖时间）」——`pipeline.py` 跑完（脚本已自动给 `check_sheet.png` / `check_NN_side.png` / `missing.md` / `decisions.md` / 校验数字）→ 直接汇报结束；**默认不做**逐屏裁剪放大算像素差、逐图层对位分析、为几像素改 `specs.json` 重编重渲染、全量引用复核等长尾；只有用户要求、或 `INVALID`/`placeholder>0`/`label_overflow>0`、或明显结构错（缺整块/飞出屏/黑屏）才排查对应屏。
- 验收与汇报改为给路径+数字即可，不强制逐屏放大；`decisions.md` 一句话交代即可。

## [1.6.1] - 2026-12-24

恢复默认全套：**v1.3 起的功能一个不少**（render_check 仍默认跑、像素摆法拟合仍默认做）；v1.6.0 的快出只作为显式开关保留。

### Fixed

- `pipeline.py`：默认重新跑 `render_check.py`（离线渲染 + 并排图 + MAE + placeholder/label_overflow 全在）；新增 `--no-check` 才跳过。
- `to_specs.py`：`pixel_natural_fit` 默认重新开启；新增 `--no-fit` 才关闭（保持 raw bbox）。`--fit` / `--check` 仍接受（默认值，兼容 v1.6.0 写法）。
- 默认流程回到：`fetch_raw → to_specs（含摆法拟合）→ build_lh（落盘校正 + IDE VALID）→ render_check`；`--no-fit --no-check` 才快出。
- `SKILL.md` / `README.md`：撤销「快出优先（默认）」段落，改为「默认全套校验（v1.6.1 恢复；赶时间才用快出开关）」；工作方式表恢复「视觉重分组 / 装配判断复核」为常规步骤；验收与汇报恢复每次必给（build VALID、render_check 数字、check_sheet 核对、decisions 复核、缺图清单），用开关快出时须写明跳过了哪些校验。

### Tests

- 离线单测仍 60 例：`test_pixel_layer_natural_fit_from_preview` 改回默认即拟合（`pxfit=1`），并新增 `--no-fit` 保持 raw bbox 的断言；`test_ratio_mismatch_button_natural_fit`、`test_pixel_multistate_tab_not_natural_fitted` 恢复默认调用（验证默认拟合下仍正确）。Windows + WSL Debian 各 60 例全过。

## [1.6.0] - 2026-12-23

**快出优先**：默认交付到 `.lh` 就收工，像素级校验/摆法拟合全部改为可选开关（细节对位交给人类开发者在 IDE 里微调——反正最终都要人调一版）。

### Changed

- `pipeline.py`：默认不再跑 `render_check.py`（原来 `fetch → specs → build_lh → render_check` 每稿多花十几秒～半分钟出离线渲染/并排图/MAE，且之后还要模型逐屏看图复核）；现在默认 `fetch → to_specs → build_lh`（落盘校正 + IDE `VALID` 校验保留），结束提示「快出模式：已跳过 render_check」。需要并排图/MAE 加 `--check`。
- `to_specs.py`：`pixel_natural_fit`（v1.5.1/v1.5.7 的 preview 像素实测改摆法）改为 `--fit` 才开，默认保持 raw bbox；新增 `--fit` 参数说明「精修（默认关，快出）」。`_bbox_fit`（透明留白素材按内容区对齐）仍是确定性规则，不受影响、照常生效。
- `pipeline.py` 新增 `--fit`（透传给 `to_specs.py`）与 `--check`。
- `SKILL.md`：开头新增「快出优先（默认，v1.6.0）」——默认不做 render_check / 像素拟合 / 为几像素偏差手改 specs / 逐屏放大对比；汇报只给 `.lh` 结果、缺图清单与「快出模式交付」一句；原「工作方式 / 验收与汇报」全套降级为「精修（用户要求时 `--fit --check`）」。
- `README.md`：版本行、顶部流程图与「快出优先」提示、参数表（`--fit` / `--check`）、版本要点表加 v1.6.0。

### Tests

- 离线单测仍 60 例：`test_pixel_layer_natural_fit_from_preview` 改为断言「默认保持 raw bbox、`--fit` 才校正」；`test_ratio_mismatch_button_natural_fit`、`test_pixel_multistate_tab_not_natural_fitted` 显式加 `--fit`（验证拟合开着也不会把竖排多态页签拟坏）。Windows + WSL Debian 各 60 例全过。

## [1.5.9] - 2026-12-23

给「时装」设计稿（5 屏）重出一版 UI 时暴露并修掉的三处；离线单测 57 → 60 例。

### Fixed

- **`pixel:true` 的竖排多态按钮不再做自然尺寸拟合**（`_is_multistate(nat, w, h)`：宽≈节点宽、整图高=节点高×2/3/4）：
  - 案例：时装两屏主界面底部页签 `btn_wujsz`，`pixel:true` raw `120×95@600,1185`，切图 `120×204` 是上暗下亮的竖排两态整图。v1.5.7 放宽 `pixel_natural_fit` 触发条件后被拟合到「切图自然尺寸 `120×204@600,1076`」，页签规范成单态 `120×102` 再底对齐 → y 飞到 `-97`，页签在两屏里消失。整图高 204 是两态叠加、不是显示尺寸，`_is_multistate` 为真时 `_size_mismatch` 返回 False、`pixel_natural_fit` 直接 `None`，回到官方 `stateNum=2` 竖排两态页签规范（`120×102` 底对齐 y=1178、下半亮态 selected）。
- **切图文件名里多打的空格**（`img_zqmj_kpxz .png`）：`Atlas` 与 `SearchIndex` 建索引时按规整名（`strip()` + `_norm_cands`）再登记一份键，图层名 `img_zqmj_kpxz `（尾空格）也能命中，skin 保留真实文件名 `atlas/mountsecret/img_zqmj_kpxz .png`。此前被当缺图跳过 → 主界面「未激活/使用中」卡的卡牌外发光框（金框+光线）缺失。
- **四周带透明留白的同名素材**（`_bbox_fit`，`SearchIndex.bbox_fit` / `Atlas.bbox_fit` 共用）：
  - 案例：卡牌名字底 `img_wjsz_szkpmzd.png` 整张 `162×245`，只有底部 `160×60` 有像素，设计稿图层是裁出来的 `160×60@179,1087`；旧守卫按整图尺寸比 (`162×245` vs `160×60`) 判「尺寸对不上」拒绝导入，卡牌底部只剩透明底、深色「时装名字」直接压在角色图上。
  - `fits()` 增加「alpha 外接框内容区尺寸与节点 ±20% 内 → 放行」；摆放改为**整张按自然尺寸放、内容区左上对齐节点 (x, y)**（`162×245@178,906`），`decisions.md`「像素层摆法校正」记 `整张素材 162x245@178,906（透明留白 bbox 内容区 160x60 对齐节点）`。
  - 门控：确有透明留白 + 内容区尺寸与节点 ±20% + 整张与节点宽高比差 ≥10%（不套 `_is_multistate`）——不透明普通图、宽高比一致的带留白图不触发（避免抢掉九宫格拉伸、避免把 `164×245` 角色图等改成整张摆法）。幂等：从素材库导入、以及已在 atlas（含上次 `--copy-found` 拷入）两条路径都走同一逻辑。

### Tests

- 离线单测 57 → 60 例：`test_pixel_multistate_tab_not_natural_fitted`、`test_atlas_name_with_trailing_space`、`test_transparent_padding_asset_bbox_fit`（含 `_is_multistate` / `_bbox_fit` 边界与幂等）。Windows + WSL Debian 各 60 例全过。

### Verified

- 时装 5 屏重出到 `assets/pages/fashionAI/`（`FashionMainView` / `FashionMain02View` / `FashionSkillDetailView` / `FashionAttrDetailView` / `FashionStarUpView`）：`img=96 label=77 box=48 list=1 button=6 prefab=22 grid=21 group=74 pxfit=13 skip=9`；5 个 `.lh` 全 VALID，`skins=96 · _pv/=0 · 失效=0 · placeholder=0 · label_overflow=0`。
- `render_check`：StarUp 43.71→43.45、Main02 29.07→27.83、Main 26.88→26.03、SkillDetail 24.97、AttrDetail 24.99；并排图确认两屏主界面页签回到右下角、两张卡的金色发光框与白底名字条归位、升星屏 List 项模板同样带上名字底。
- 模型复核（`specs.json` 手改一处）：`img_zqmj_kpxz` 的 preview 实测拟合选了自然尺寸 `194×278`，但设计稿是把它拉伸到整层 bbox `194×384@364,833`（卡牌外发光框与卡牌四边对齐）并垫在卡牌最底层；已在两屏 specs 里改回 `194×384@(364,833)/(162,833)` 并移到卡牌节点之前（`decision` 记 `decisions.md` 之外，脚本 `jun02/fix_fashion_specs.py`）。

## [1.5.8] - 2026-12-23

文档版：README 与当前行为对齐，并补发 GitHub Release。

### Changed

- `README.md`：新增版本行与「版本要点」表（v1.0.0 → v1.5.8 里程碑）；补齐此前只写进 CHANGELOG 的行为——素材搜索尺寸守卫与「素材目录里有、但没有导入工程」清单节、`--copy-found` 关闭时的表现、离线渲染跨平台字体兜底、`pipeline.py` / `to_specs.py` 的 `--cover-missing` 与 `build_lh.py --allow-placeholder` 参数、CI 装 `wqy-zenhei`、已知限制「已在 atlas 的图不过尺寸守卫；删图重跑不要带 `--copy-found`」。
- 本版无脚本改动，离线单测仍 57 例。

## [1.5.7] - 2026-12-23

官职「锦带吴钩」页底三张页签对照发现第三张选中卡「锦带吴钩」顶出金色高亮框、比同排两张高一截：`btn_jdwg` 的 raw bbox 不可信。

### Fixed

- **raw bbox 与素材宽高比不符的图层也做 preview 实测摆法校正**（原先只对 `pixel:true` 层，且一律跳过 `btn_`）：
  - 案例：`btn_jdwg` raw `154×131@558,1133`（图层带外发光/阴影边界被撑大），切图 `158×108` 不含效果；按 raw 拉伸纵拉 1.21 倍 → 卡片比同排高 26px、卡顶从金色高亮框（`img_zz_hdrkxz` 168×116@551,1152）里冒出来。设计稿实际是 158×108 贴底 `y=1156`。
  - `to_specs.py` 新增 `_size_mismatch(nat, w, h)`：切图与节点「宽高比」差 ≥10% 才算（等比微缩 158×108→154×105、@2x 切片、竖排多态 `btn_` 不算）；`pixel_natural_fit()` 触发条件放宽为 `pixel:true` 或 `_size_mismatch`，调用处不再一律跳过 `btn_`。
  - 拟合候选尺寸加入「等比缩放到节点宽度」（`(w, round(nh·w/nw))`）；替换当前最优要求再低 2% 才换（防抖动）。

### Tests

- 离线单测 56 → 57 例：`test_ratio_mismatch_button_natural_fit`（btn_ 层宽高比不符 → preview 实测自然尺寸贴底；`_size_mismatch` 边界）。

### Verified

- 官职 12 屏重跑：`pxfit=9 → 14`（5 屏各多校正一个 `btn_jdwg`：Fhx/Bzpz/Jdwg×3 → `raw 154×131@558,1133 → 158×108@558,1156（x:同左 y:贴底；preview 误差 拉伸 64.8 → 自然 47.1）`）；`group=89 → 94`（高亮框 `img_zz_hdrkxz` 与选中的 `btn_jdwg` 自动收成 `grp_zz_hdrkxz` 168×116，外加 `grp_com_hdjbd` 720×128@0,19 + `box_2` 720×147）。
- 12 个 `.lh` 重建全 VALID；`render_check` placeholder=0、label_overflow=0；并排图第三卡与设计稿同排对齐、金框包住整卡。MAE：JdwgClaimed 61.21→61.41、JdwgUp 59.01→59.27、Fhx 54.56→54.76、Bzpz 57.03→57.29、Jdwg 53.97→54.24（拟合 158×108 比设计稿实绘 154×105 大 4px 的残差），其余 7 屏不变。
- 单测 57 例全过。

## [1.5.6] - 2026-12-23

排查发现 CI 从 v1.3.x 起在 Linux 上一直红（本机 Windows 全过，看不出来）：`render_check.py` 的兜底字体写死 `C:\Windows\Fonts\msyh.ttc`。

### Fixed

- **离线渲染字体跨平台**：`FONT` 改为按平台取第一个存在的字体（Windows msyh/simhei → Linux wqy-zenhei / wqy-microhei / Noto CJK → macOS PingFang）；新增 `_truetype(path, size)`，字体缺失时退回 Pillow 内置字体，不再静默 `return False`（旧行为：字体加载异常被吞 → 文本不画、`label_overflow` 恒 0，`test_render_label_engine_layout_and_overflow` / `test_render_overflow_ignores_fitcontent_and_prefab_defaults` / `test_render_button_selected_label_color` 3 例在 CI 全挂）。
- `.github/workflows/ci.yml` 增加 `fonts-wqy-zenhei` 安装步骤（Linux 上渲染测试的兜底中文字体）。

### Verified

- Windows 本机 56 例全过；WSL Debian（Linux，wqy-zenhei 兜底）56 例全过（修前复现 3 例 FAIL：`label_overflow` 0≠1 ×2、选中白字像素 0 not > 20）。
- 工程含 `PlayerSettings.defaultFont` 时仍优先用工程字体，官职 12 屏渲染口径不受影响。

## [1.5.5] - 2026-12-23

主人发现 `assets/atlas/officesAI/聊天.jpg` 不该出现在工程里——素材搜索按图层名匹配，把 720×1279 的背景层「聊天」配到了素材库同名的 `效果图/L_聊天/聊天.jpg`（4568×2591 聊天界面整屏拼图），拷进 atlas 还生成了 Image。

### Fixed

- **素材搜索同名尺寸守卫（防误配）**：`SearchIndex.lookup(nm, w, h, is_btn)` 命中候选后先过 `fits()`：
  - 同尺寸 ±20% 通过（如 `img_gz_js` 130×47）；等比放大 1.4~4.5 且两轴比例一致（差 ≤0.15）通过（@2x/@3x/@4x 切片）；
  - `btn_` 前缀且宽≈节点宽（±20%）、高为节点高的 2/3/4 倍通过（竖排多态按钮，如 `btn_junx` 120×204 → 节点 120×102）；
  - 其余拒绝：不拷贝、不生成 Image，按缺图记进 `specs.missing.json`（`rejected: ["聊天.jpg 4568x2591"]`）；`specs.missing.md` 新增「ℹ️ 素材目录有同名图但尺寸/比例对不上，已拒绝（疑似误配）」节；控制台 `!! 素材目录有 N 层同名图尺寸/比例对不上已拒绝（疑似误配，未导入）`。
  - 中文名/位图层（如「聊天」）同样过守卫：不再只凭名字认图。

### Tests

- 离线单测 55 → 56 例：`test_asset_search_rejects_mismatched_size`（同名比例悬殊拒绝且不拷贝、@2x 等比通过、btn_ 竖排两态通过、btn 宽不符拒绝、`fits()` 边界）；`test_asset_search_import_and_reminder` 素材图 120×80 改为 400×200（节点 200×100 的 @2x 等比）。

### Verified

- 删除 `assets/atlas/officesAI/聊天.jpg(+.meta)` 后重跑 `to_specs`：`TOTAL artboards=12 img=214 label=73(折行1) box=67 list=32 button=27 prefab=50 grid=28 group=89 pxfit=9 cover=0 … skip=50`，控制台 `!! 素材目录有 1 层同名图尺寸/比例对不上已拒绝（疑似误配，未导入）：聊天(720x1279)`；`atlas/officesAI/` 只剩 `btn_junx.png`、`img_gz_js.png`（+meta）。
- `build_lh` 重建 12 个 `.lh` 全 `VALID`；扫描 222 处 skin 引用 `_pv/`=0、指向不存在文件=0、`聊天` 引用=0。
- `render_check`：12 屏 `placeholder=0`、`label_overflow=0`；MAE 除 `OfficesTitleFhxView` 54.56（失去误配的整屏贴图，回到真实缺图口径；v1.5.4 的 34.93 是错贴图压出来的假低分）外与 v1.5.4 一致（38.21 / 14.37 / 63.03 / 61.21 / 59.01 / — / 57.03 / 53.97 / 39.02 / 145.4 / 14.72 / 18.46）。

## [1.5.4] - 2026-12-23

主人发现 `assets/atlas/officesAI/_pv/` 的占位图不应留在工程里，且 `.lh` 仍在引用它们——`--cover-missing` 的兜底产物没有清理门禁。

### Fixed

- **占位图清理与拦截（`_pv/` 不得进交付）**：
  - `to_specs.py` 不带 `--cover-missing` 重跑时自动清掉 `assets/<found-dir>/_pv/_pv_*.png` 及其 `.meta`（空了连目录删），控制台 `清理上次 --cover-missing 留下的 preview 占位图: N 张`。
  - `build_lh.py` 新增门禁：specs 里只要有节点 `skin` 含 `/_pv/` 就 **exit 4** 拒绝落盘并列出前 8 处；只做对照预览需显式 `--allow-placeholder`（落盘后再提示一次"仅作对照预览"）。
  - `render_check.py` 每屏统计新增 `placeholder`（引用 `/_pv/` 的 Image 数），交付验收必须为 0。
  - `SKILL.md` 流水线第 3/4 步、`--cover-missing` 段、验收清单同步：交付前不带开关重跑 + `placeholder=0` + `atlas/<导出目录>/` 无 `_pv/` 目录。

### Tests

- 离线单测 54 → 55 例：`test_placeholder_skins_flagged_by_render_and_build`；`test_cover_missing_crops_preview_placeholder` 补断言：不带开关重跑后占位 png 与 `_pv/` 目录被清掉。

### Verified

- 官职稿 12 屏按交付口径重建：`TOTAL artboards=12 img=215 label=73(折行1) box=67 list=32 button=27 prefab=50 grid=28 group=89 pxfit=9 cover=0 skip=49`；12 个 `.lh` 全 `VALID`；扫描 223 处 skin 引用 `_pv/` = **0**、指向不存在文件 = **0**；`assets/atlas/officesAI/` 只剩 `btn_junx.png`、`img_gz_js.png`、`聊天.jpg`（+meta）。`render_check`：`placeholder=0` 全屏，MAE 回到「仅结构」口径（PromoteLock 38.21 / Congrats 14.37 / PassAct 63.03 / JdwgClaimed 61.21 / JdwgUp 59.01 / Fhx 34.93 / Bzpz 57.03 / Jdwg 53.97 / Promote 39.02 / Max 145.4 / MainUp 14.72 / Main 18.46）。对照用 cover 版产物另存 `jun02/skilltest/bt_80f0/specs.cover.json`、`check_sheet_cover.png`。

## [1.5.3] - 2026-12-23

官职稿 `OfficesPassActView` 反馈：`rowList → itemRender` 里出现 `listAward` + `listAward_2` 两个 4×1 的 List，应合成一个 4×2 的。

### Fixed

- **`to_specs.py` `auto_group` 新增 D 步「单行 List 合成网格」**：同一父容器里同规格的单行 List（同 x、同宽、同列数、同列距、同 itemRender 模板）上下等距排列 → 合成一个网格 List（`repeatY`=行数、`spaceY`=行距−格高、`height` 相应加长）。根因：设计稿一个奖励面板 `jl`(432×213) 里第一行 4 格散在面板里、第二行 4 格被编在 `组 11217`(432×71) 里，`find_groups` 逐层各识别出一个 4×1 List，B1 塌缩后成为并排的 `listAward` / `listAward_2`。合成条件：同模板/同列数/同列距/同宽/同 x；行距一致（±2px）且 ≥ 格高×0.8；两行之间没有别的兄弟挡着（包含整体区域的底框不算夹，标题/按钮算）；只在相邻连续段内合并。记录进 `decisions.md`「自动分组」节 `listAward 单行 List 合成网格：listAward + listAward_2 → repeatX=4 repeatY=2 spaceY=7`。

### Tests

- 离线单测 53 → 54 例：`test_single_row_lists_merge_into_grid`（正例：两行各 4 格含 `组 11217` 托盘 → 1 个 `listAward 4×2 spaceY=7`；反例：行间夹标题文字 → 保持两个单行 List）。

### Verified

- `OfficesPassActView.lh` 重建 `VALID`（nodes=13）：`List rowList r1×2 432×493 spaceY=67 → Box itemRender 432×213 → List listAward r4×2 spaceY=7 432×213 → Prefab IconItem`（两行面板共用同一模板）；其余 11 屏 specs 无差异（diff 为空），MAE 不变（PassAct 18.86）；全套 54 例通过。

## [1.5.2] - 2026-12-23

「官职_cut」12 屏（`assets/pages/officesAI/` 演练，对照人类版 `assets/pages/offices/`）暴露的三件事。

### Added

- **`to_specs.py --cover-missing`（默认关）：缺失位图从整板 `preview.png` 裁出当视觉占位**。设计稿把整屏/整块导出成一张位图（整屏拼合图 `武将官职`/`激活战令`/`锦带吴钩03`、PSD 像素层 `图层 1266/1267/1268/511/688..691`/`白色块`/`bg_com_mb`…）且 atlas 与素材目录都没有时，旧行为是跳过（屏变空白/大片错位，`OfficesMaxView` MAE 145.4）；现在按 (画板原点 + 节点坐标) 从 `preview.png` 裁剪（限制在画板矩形内，超出部分不裁，避免裁到相邻画板），存 `<项目>/assets/<found-dir>/_pv/_pv_<名>_<W>x<H>_<内容md5前8>.png` 并生成 Image。`missing.json` 记录 `covered`，`missing.md` 单列「已用 preview 裁切兜底」、`decisions.md` 记「preview 裁切占位」、控制台 `cover=N` / `TOTAL ... cover=N`。**裁出的是设计稿最终画面（字/头像/按钮已烤进图），只用于视觉对照/占位，不可直接上线**。officesAI 实测 cover=47，MAE：Max 145.4→0.82、PromoteLock 38.21→3.33、Promote 39.02→3.6、Fhx 34.93→22.78、PassAct 63.03→18.86、Main 18.46→16.03、MainUp 14.72→12.91。
- **`parse_names / resolve_view_names`：带尾空格画板名精确映射 + 同名 View 自动 `_2`**。「官职晋升 」（带尾空格）与「官职晋升」并存、且都映射到不同 View 时，旧逻辑 trim 后互相覆盖；现在原名带首尾空格时同时保留原始键（查表先原名精确命中，再退回 trim / clean），多个画板落到同一 View 名时后者自动加 `_2` 不互相覆盖。

### Fixed

- **`render_check.py` 的 `label_overflow` 误报**：`fitContent:"yes"` 的 Label（引擎自适应宽高，不会溢出）和 prefab 内部默认占位文案（`pdepth>0`，运行时由代码填）不再计入告警。官职稿 `OfficesMainUpView`（2）/`OfficesMainView`（4）的告警均为误报（前者是 253px 框在 subset.TTF 下量出 257px 的 `fitContent=yes`，后者全部来自 prefab 内部）；修正后 12 屏 `label_overflow=0`。

### Tests

- 离线单测 50 → 53 例：`test_cover_missing_crops_preview_placeholder`、`test_parse_names_exact_key_and_duplicate_view_names`、`test_render_overflow_ignores_fitcontent_and_prefab_defaults`。

### Verified

- 「官职_cut」12 画板 → `assets/pages/officesAI/Offices*View.lh` 全部 `VALID`；`TOTAL artboards=12 img=262 label=73(折行1) box=69 list=33 button=27 prefab=50 grid=28 group=98 pxfit=9 cover=47 skip=0`。
- 不加 `--cover-missing` 的结构底稿另存 `jun02/skilltest/bt_80f0/specs.strict.json`（skip=49），两套 MAE 均有记录。

## [1.5.1] - 2026-12-23

过关斩将2 主界面（`BreakThroughView.lh`）实战反馈：`img_ggzj_bjtu02`「高出很多，和效果图有差异」。

### Fixed

- **`to_specs.py` `pixel_natural_fit()`：`pixel:true` 像素层 raw bbox 不可信时按 preview 实测校正摆放**。根因：设计稿里 `img_ggzj_bjtu02` 实际是切图自然尺寸 `720×392` 贴底（`y=888`，与工程人类版 `.lh` 的 `height:392, bottom:0` 一致），但 raw 给的 bbox 是 `720×535@0,745`（底边同为 1280，被纵向拉伸 1.36 倍），标题蓝条因此高出约 140px。做法：算「拉伸到 raw bbox」与「自然尺寸 × x(同左/居中/贴右) × y(同顶/居中/贴底)」在切图不透明区对 `preview.png` 的像素误差，自然尺寸误差 < 拉伸的 80% 才改；`btn_` 开头、任一边 <80px 不参与（避免误判九宫格框/整屏底图/进度条）。记录进 `specs.decisions.md`「像素层摆法校正」节、控制台 `pxfit=N`、`TOTAL ... pxfit=1`。

### Added

- 离线单测 49 → 50 例：`test_pixel_layer_natural_fit_from_preview`。
- `SKILL.md` 底稿规则补「像素层摆法校正」、已知限制补 raw `pixel` bbox 说明；`README.md` 特性同步。

### Verified

- 增益选择稿重跑：`TOTAL artboards=7 img=131 label=121(折行12) box=38 list=2 button=6 prefab=16 grid=47 group=92 pxfit=1 ...`；`specs.json` 与上一版唯一差异：`BreakThroughView.lh /Root/img_ggzj_bjtu02` `y 745→888`、`height 535→392`。
- `BreakThroughView.lh` 重建 `VALID`（nodes=122）；离线渲染 MAE **37.19 → 30.52**，`label_overflow=0`；面板蓝条/底边与设计稿齐平。

## [1.5.0] - 2026-12-23

「过关斩将2 / 增益选择」实战暴露的三件事一起收口：① 视觉上在一起的层没有组（格/卡/气泡散着）；② 模型需要在 1:1 还原之后从视觉上重新分组、语义命名并决定哪些转 List item；③ 离线渲染和 IDE 预览不一致（IDE 里「20-10 解锁」溢出，离线图却显示正常）。核心思路仍是「脚本出事实，模型做判断」：脚本做确定性几何分组并出大纲，**视觉重分组归模型**，分组结果落在 `specs.json` 再重编译 `.lh`。

### Added

- **`to_specs.py` 自动视觉分组 `auto_group()`（`--no-group` 关闭）**：转换末尾把同属一体的兄弟层收进 `Box`（`grp_<基名>`，计入 `decisions.md`「自动分组」节、控制台 `grp=N` / `TOTAL ... group=N`）：
  - A 底板吸收：`Image`（面积 ≤ 画布 15%）吸收压在其上的散层（文本/小图/小 Box）；只允许最上层盖住它的底板吸收（气泡底 `img_com_tipsak` 压住格子的文字归气泡）。
  - B1 单孩子同尺寸 Box 壳塌缩；B2 散装托盘（孩子全是自动小组、互不相交、面积比 ≤1.6）拆开提级——`组 11` 233×103 装两格 → 两个独立格组（跨层用全局 `AUTO_NODE_IDS` + `_shift_node` 传播）。
  - C1 相交 Box 合并（相交 ≥ 较小者 60% 且 `min(面积比) ≥ 0.5`，小卡片不被大容器吞）；C2 操作行带（间隙 ≤12 连块、块内含 Button/Prefab 才成组，底栏「剩余次数+取消+确认」）。
  - `tidy()`：自动小组按阅读顺序排，压在别的兄弟之上的浮层组（气泡 `tipBox`）垫后。
  - `_off_canvas()`：`extent` 越出屏底（下沿 ≥1280 或在屏上方）的残层丢弃（`组 277` 720×1572 → 720×1280）；`extent` 容差 `max(24, 15%)` 兼容 IconItem 类容器。
- **`scripts/regroup.py`（模型复核工具：视觉重分组 / 语义命名 / item 化）**：
  - `outline --specs specs.json [--only 视图] [--out outline.md]`：每屏大纲（类型 / 名 / 相对父坐标 / 绝对 bbox / 文本 / 切图）。
  - `apply --specs specs.json --plan plan.json`：`{"views":[{"file":"X.lh","ops":[...]}]}`，op 支持 `rename{target,name,in?}`（`in`=父作用域）、`group{name,members}`、`ungroup{target}`、`to_list{name,members,item_name?}`（校验同尺寸 ±6px + 规则排列 → `List{repeatX/Y,spaceX/Y,scrollType:2,_comp:ItemListRenderHandler.ts}` + `itemRender` 模板）。
  - plan 落盘可重放：重跑 `to_specs` 后再 `apply` 一次即恢复全部语义命名与结构（增益选择实战：`footerBar / buffBonusBox / buffGridBox / cellCritUp / cellCritOwn / cellPlus / cellLock01..05 / tipBox / selectBonusBox / card01..03`）。
- **`render_check.py` 溢出告警**：`stat["label_overflow"]` 统计固定框放不下的 Label（`label_overflow` 全 0 才算通过验收）。

### Fixed

- **文本：显式换行不再 `wordWrap`**（IDE 预览「20-10 解锁」溢出的根因之一）：设计稿已给 `\r`/`\n` 的文本硬换行——`fitContent=yes`、不设 `wordWrap`、`align` 取设计稿（与工程 `lockLb「开服00天\n解锁」` 等 11 处人类 `.lh` 写法一致）。原先写成 `wordWrap + fitContent=height`，引擎按框宽 69 二次折行（`20-10` 在工程字体 `subset.TTF` 26px 下宽 71px，被拆行撑高溢出格子）。无换行但框高 > 字号×1.75 的段落仍 `wordWrap + fitContent=height`。
- **文本：`leading` 按引擎语义换算**（溢出根因之二）：引擎行推进 = 行高 + `leading`（CSS `lineHeight = leading + fontSize`），`leading` 是**额外**行间距；设计稿/PSD 的 leading 是行距 → 写 `round(psd_leading) − 字号`（26 号字行距 28 → `leading:2`），≤0 不写。原先直接写 28 等于每行多 28px。
- **`render_check.py` 与 IDE 预览不一致的三处根因**：
  - 字体：改用工程 `settings/PlayerSettings.json` 的 `2D.defaultFont`（uuid → `assets/subset.TTF`），找不到才退回 `msyh.ttc`（同 26px 行高 27 vs 35px）。
  - `draw_label` 重写为引擎排版语义：文本框 = 锚点换算后的框；`align`/`valign` 按真实值（默认 left/top，旧版一律按墨迹居中）；仅 `wordWrap:true` 才按框宽逐字贪心折行；行推进 = 字体行高 + leading。旧版不模拟 `wordWrap` → 引擎里已溢出、离线图仍显示正常（假阳性）。
  - 离线渲染定位说明：同字体、同排版规则，但不模拟滤镜/mask/粗斜体/抗锯齿与 prefab 运行时数据，最终以 IDE 预览为准。

### Changed

- `SKILL.md`：工作方式表新增「自动分组底稿（脚本）」「视觉重分组（模型）」两行；复核清单新增第 8 条（1:1 之后 `regroup.py outline → plan → apply` 的完整流程与取舍）；流水线表新增第 6 步；底稿规则补自动分组 A/B/C/tidy/off-canvas 与文本新规；已知限制补离线渲染边界与自动分组只懂几何。
- `README.md`：特性补「自动视觉分组」「模型视觉重分组」「文本折行/leading」「离线渲染按引擎语义」；CLI 段补 `regroup.py` 用法与 `--no-group`。
- 单测 45 → 49 例：新增 `test_auto_group_cells_and_tray_split`、`test_regroup_apply_plan`、`test_label_linebreak_and_leading`、`test_render_label_engine_layout_and_overflow`；旧断言按新语义更新（`test_end_to_end_specs` 显式换行不 wordWrap；渲染进度条用例取未覆盖点）。

### Verified

- 过关斩将2 / 增益选择重建：7 个 `.lh` 全 `VALID`；`TOTAL artboards=7 img=131 label=121(折行12) box=38 list=2 button=6 prefab=16 grid=47 fuzzy=35 found=0 alias=0 color=5 skip=22 group=92`；`label_overflow=0`。
- 离线渲染 MAE（v1.4.1 → 字体/排版修正后）：RankAward 13.12→11.39、Reward 12.80→12.10、BuffRelpace 14.53→13.53、BuffPresetOpen 14.95→13.78、BuffPreset 14.79→13.75、BuffSelect 13.99→12.65、BreakThrough 38.47→37.19。
- 格子文本墨迹盒（增益选择）：设计稿 x[17..84] y[6..55]，离线渲染 x[16..84] y[7..57]。
- 增益选择模型重分组后节点数：`BreakThroughBuffSelectView.lh` nodes=85，顶层 `img_bj_ptm / CommonDialogView / footerBar / img_panelBg / buffBonusBox / selectBonusBox`。
- 「解锁」文本落盘：`width:70 height:62 anchorX/Y:0.5 fitContent:"yes" align:"center" valign:"middle" leading:2`（`len → 0`，引擎实测尺寸已收进 102×103 格内）。

## [1.4.1] - 2026-12-23

「过关斩将2」设计稿实战演练（6 画板→7 屏，生成到工程 `assets/pages/breakThroughAI/`）暴露的画板识别/列表分组/渲染问题修复。用户口径：项目默认 720×1280，宽度超过 720 的必是两个独立 UI，需要拆分。

### Fixed

- **`lanhu_api.py` 画板识别**：
  - 被撑大的画板组（`组 7` 2921×1607，内含邻屏 `组 10` 整组副本）中心落在邻屏范围内时不再被当作「已在屏内」并进邻屏：判定为 stretched group（bbox 覆盖邻屏且同位置尚无屏）后仍按自身 left/top 单独建 720×1280 屏。修复前 `BreakThroughBuffPresetView` 顶层多出一个 `box_7 (-763,0 2921×1607)`。
  - 跨屏嵌套副本剔除：某屏图层树里与另一屏顶层屏组/整屏图层同 bbox（±12px）的成组图层（`layerSection/groupLayer/group` 且 `layers` 非空）直接剔除。修复 `组 10` 混进 `组 7` 主界面整组（子节点 106→31）；只认出成组图层，不误剔屏内整屏背景位图。
- **`to_specs.py` 零尺寸容器**：`_degenerate(n)`（容器无子节点或宽/高≤0，如 `组 277` 里的 `组 291 拷贝` 0×0）不参与 extent、不进节点树，避免在 `collect(cx,cy)` 落成孤儿节点污染外层坐标。
- **`to_specs.py` 弹窗吸收**：`bind` 类 prefab 吸收层名允许尾随数字（`img_com_djkbqygb1/2/3` → `CommonDialogView`）。
- **`to_specs.py` prefab 落位 z 序**：按该组全部成员（触发 + matched + absorbed）中 z 序最低者落位；此前只看 absorbed，触发层在底层时整个弹窗被画到列表之上把 rowList 盖住（排名奖励 MAE 32.64→13.12）。
- **`to_specs.py` 平铺行（`find_flat_rows`）**：伴生层必须整层落在行带内（左右 ±10、上下 ±6），不再用中心点 ±h/2 把整屏背景/弹窗周围图层吸进模板；候选组按面积大到小去重（带底框的整行优先，行锚点被占则丢弃另一组）；非 anchors 的 `flat_extra` 不再单独生成节点（否则第 2..N 行 z 序最低的成员会把整个 List 拽到底层）。
- **`to_specs.py` `find_groups` 同尺寸校验**：同名兄弟容器宽高须各自在 ±max(6px,10%) 内，否则不成 List。`组 11`（整块双格槽 233×103）与 `组 288`（单格 104×107）不再并成错位 gridList 吞掉灰槽，增益选择 BUFF 加成格对齐（MAE 16.2→14.17）。
- **`render_check.py` 约束布局**：新增 `_fit_constraints(node,pw,ph)`，prefab 实例尺寸 ≠ prefab 根尺寸时按子节点 `left/right/top/bottom/centerX/centerY` 递归重算（`CommonDialogView.imgBg` 四边 0 拉伸、`imgClose` bottom 贴底、标题居中）。

### Added

- 离线单测 2 例（共 45 例）：`test_nested_foreign_screen_group_dropped`、`test_same_name_mixed_size_containers_not_grouped`。
- `SKILL.md` 底稿规则补：stretched 画板组建屏 / 跨屏嵌套副本剔除 / 零尺寸容器 / 弹窗吸收数字后缀 / prefab 落位 z 序 / 平铺行伴生层限界与 flat_extra / `find_groups` 同尺寸 / 渲染约束布局；已知限制补「业务 prefab（SkinItem、BreakThroughBuffItem 等）不自动装配」。

### Verified

- 过关斩将2 稿（`jun02/skilltest/bt_cc03/`）：7 个 `.lh` 全 `VALID`，`TOTAL artboards=7 img=131 label=129(折行12) box=38 list=2 button=6 prefab=16 grid=47 fuzzy=35 found=0 alias=0 color=5 skip=22`。
- MAE：BreakThroughRankAwardView 13.12、BreakThroughRewardView 12.77、BreakThroughBuffRelpaceView 14.53、BreakThroughBuffPresetOpenView 14.95、BreakThroughBuffPresetView 14.79、BreakThroughBuffSelectView 14.17、BreakThroughView 38.57（主界面立绘 `SkinItem` 等业务 prefab 未装配，画面缺三个角色）。

## [1.4.0] - 2026-12-23

对照「公平竞技场2」10 画板设计稿在工程 `assets/pages/fairnessarena` 的人类手写 `.lh`，补齐 `assets/pages/common/` 公共组件的自动装配。

### Added

- **`rules/prefab_rules.json` 新增四节**：`buttons`（`btn_com_huangs`→`pages/common/Button1.lh`、`btn_com_lans`→`pages/common/Button2.lh`，`label_child: btn`）、`star_row`（`pages/hero/item/HeroStarListItem.lh`，`list_child: listStar`）、`cost`（`pages/common/CostIconText.lh`，`icon` + `decLb`）、`icon_item`（`pages/common/IconItem.lh` 102×102，`list_name: listAward`）。
- **`to_specs.py` 四类自动装配**：
  - `find_button_binds`：皮肤命中 `buttons` 的按钮 → prefab 实例，`x/y`=中心、`anchorX/Y=0.5`、与 prefab 根同尺寸不写宽高；按钮文字吸收进 `btn` 子节 override（`label/labelSize/labelColors`）；`--reddot` 命中时实例 `props._comp` 挂 `Reddot.ts`。
  - `find_star_rows`：≥3 颗等距 `img_com_star`（≤64px）按中心 y 分行聚类 → 一个 `HeroStarListItem` 实例（`scale`=单星÷48、`width`=总宽、override `dcze8sc4` 的 `repeatX/spaceX/width`）。
  - `find_cost_binds`：20~56px 小图标 + 紧邻数量文本 → `CostIconText` 实例，overrides 填 `icon.skin`（命中时）与 `decLb.text/fontSize/color`。
  - `make_list`：≈102×102 奖励/道具格等距排列 → `List listAward`，`itemRender` 直接是 `IconItem` 预制体实例（x=0,y=0 空壳）。
  - `itemRender` 模板**不再默认挂 `Reddot.ts`**（工程事实：红点挂在具体按钮/图标上，不在模板根上）。
- **`build_lh.py`**：prefab 实例写回 `props._comp`（人类写法：`Button1` 实例 `btnAct`/`btnSummon` 挂 `Reddot.ts`）。
- **`render_check.py`**：prefab 实例未写 `width/height` 时按 prefab 根尺寸计算锚点偏移（人类 `Button1` 实例只写 `x/y/anchor 0.5`）。
- **`SKILL.md`**：复核清单第 1 条改写为「公共 prefab 选型」表（按钮/奖励格/星条/消耗/头像/顶部资源条/弹窗/进度条/整行礼包 的设计稿特征 → prefab → 人类实例写法），底稿规则补「公共 prefab 自动装配」与容器包围盒口径。

### Fixed

- **`to_specs.py` `extent()`**：容器自身矩形紧贴子层时仍用自身矩形（`IconItem` 格子保持 102×102）；仅当矩形明显畸大（面积 > 子层包围盒 2.5 倍，如 Sketch 编组 bounds 写成整板 5198×2584）或子层越界时退回子节点包围盒。
- **画板级过滤**：与画板矩形完全无交集的顶层编组（别的屏的弹窗被塞进本画板图层树）直接丢弃，输出注明 `(丢弃画板外残留编组 N 个: …)`；修复 SkipTip 生成覆盖全板的巨 Box、打乱 z 序。
- `btn_` 切图生成 Button 的最小宽度阈值 40 → 30。

### Verified

- 离线单测 43 例全过（新增 7 例：Button1/Button2 皮肤装配与 `--reddot`、星条实例与 override、IconItem 奖励格、itemRender 不挂默认 Reddot、CostIconText、容器包围盒+画板外过滤、prefab 实例无宽高时的渲染锚点）。
- 公平竞技场2 稿重跑（`assets/pages/fairness_ai/` 10 个 `.lh` 全 `VALID`）：`TOTAL img=291 label=107 box=94 list=13 button=30 prefab=30 grid=39 skip=80`（v1.3.3 基线 prefab=22）；自动装配 `Button1`×5、`HeroStarListItem`×7、`CommonHeadItem`×5、`IconItem`×2、`CostIconText`×1，另有 `HomeHeadResourceView`/`CommonDialogView`/`PanelProgressBar`×8。
- MAE（v1.3.3 → v1.4.0）：Fail 14.09→15.51、Succ 15.32→16.77、Card 31.52→31.71（偏大是因为 `IconItem` 空壳/`Button1` 皮肤占位不渲染设计稿的烤死道具图）；SkipTip 29.18、Vs 22.13、Team 27.96、Awaken 38.77、Up 40.52、Info 15.37、PlayerInfo 23.34。

## [1.3.3] - 2026-12-23

组件命名只用 ASCII 标识符（代码里直接 `view.xxx` 用节点，中文/全角符号不行）。

### Added

- **`to_specs.py` 命名清洗**：输出前对每个节点的 `props.name` 做 `sanitize_names`——已是 ASCII 标识符的原样保留；中文名的 `Image`/`Button` 优先用切图 ASCII 基名（`底`→`img_com_yqqhd`、`返回按钮`→`btn_com_fh`、`全服奖励`→`btn_phb_qfujl`）；其余把非 `[A-Za-z0-9_]` 折叠成 `_`（`txt_皮肤加成(7星)`→`txt_7`、`txt_攻击：5%`→`txt_5`），为空或以数字开头用类型兜底前缀（`txt`/`box`/`img`/`btn`/`list`/`node`，`卡牌01`→`box_01`、`组 225`→`box_225`、`激活`→`box`），同级重名 `_2`。文本原文仍保留在 `props.text`。
- **`specs.decisions.md` 新增「节点名 ASCII 化」节**：逐文件列出 `原层名→占位名`，供模型复核改成贴切的英文语义名。
- **`SKILL.md` 复核清单第 7 条**：命名只用 ASCII 标识符，并给出工程语义命名参考（`card01`/`titleBox`/`txt_atk`/`cardLeft` 等）。

### Verified

- 离线单测 36 例全过（新增 `test_ascii_ident_names`：命名函数、同级去重、端到端无中文节点名 + decisions 记录；更新 3 个旧断言）。
- 时装稿 3 个视图（`FashionMainView`/`FashionMain02View`/`FashionStarUpView`）19 个中文名改为语义英文名后 IDE 校验全 `VALID`。

## [1.3.2] - 2026-12-23

蓝湖「时装」稿实战演练反哺的项目通用惯例与离线渲染修正：

### Added

- **`SKILL.md` 复核清单补 2 条**：多颗星星统一 `HeroStarListItem`（`listStar` List + `repeatX/spaceX/width` override，不等星数拆独立实例）；复杂列表项抽独立 `.lh`（参考 `LingqiSkillItem`/`LingqiSkillEffItem`）+ `List` + `ItemListRenderHandler.ts`。

### Fixed

- **`build_lh.py`**：prefab 实例支持写 `scaleX/scaleY/anchorX/anchorY/centerX/centerY`（此前只写 xy/wh，无法表达 `HeroStarListItem` 的缩放实例）。
- **`render_check.py`**：prefab 展开时把实例 scale/anchor 传给内部子节点；`List` 模板本身是叶子节点（如 `img_com_star`）时也能渲染；`spaceX/spaceY` 与模板尺寸随缩放同步。

### Verified

- 离线单测 35 例全过（新增 prefab scale + 叶子 List 模板渲染像素断言）；13 个既有抽测视图 MAE 全部不变。
- 「时装」稿 6 个 `.lh`（含独立 `FashionSkillEffItem.lh`）全 `VALID`：升星弹窗 4/5 星各为独立 `HeroStarListItem`，两个说明弹窗改为 `listSkillEff` + 独立 item。

## [1.3.1] - 2026-12-23

按 LayaAir 3.3 官方文档《经典 UI 系统 · UI 组件 / Button》修正两处按钮差距：

### Fixed

- **竖排两态页签规范尺寸**：`btn_djtub` 这类两态竖排整图（120×204）只露出局部高度（120×94）时，过去直接按节点高生成 `stateNum=2` 会把单态压扁；现在与整张两层导出（`btn_djxp` 120×204）同样规范到官方单态 `120×102`、底对齐、`stateNum=2`，当前态由 preview 像素比判定。
- **多态按钮文本吸收**：按钮矩形内的设计稿文本层（如 `装备`/`专武`）吸收进 `Button.label` + `labelSize` + `labelColors`（`up,over,down` 三值，未选 `#676989`，选中 `#fffdfa` 或设计稿字色），不再生成独立 Label 叠画；`specs.decisions.md` 的 Button 表新增 `label` 列。
- **`render_check.py`**：Button 选中态 `labelColors` 取下标 2（对应 Laya.Button 的 `state=2/down`），与图片态下标分开。
- **多画板 preview 偏移**：`detect_button_selected` 裁 `preview.png` 时补上当前画板 `origin`，此前多画板稿（如限时活动三屏）全部拿第一屏比对选中态，导致每屏都把同一个页签判为选中。
- **文本吸收顺序**：文本层先于所属 Button 遍历时也能被剔除；递归进子容器时保存/恢复 absorption 状态。

### Verified

- 离线单测 34 例全过（新增两态按钮吸收 Label、局部露出页签规范单态、选中态 label 颜色渲染像素断言）。
- 13 个 `.lh`（背包补充、限时礼包、限时活动×3、邮件×2、排行×4、签到）重跑全部 `VALID`；背包补充 `mean_abs_diff` 9.68（底部 `装备`/`专武` 与 `碎片`/`道具` 与设计稿一致）；限时活动 23.88~23.95（底部三页签选中态与文字颜色已与设计稿逐屏一致，MAE 主要是动态道具格空模板）。

## [1.3.0] - 2026-12-22

**架构调整：脚本出事实、模型做判断。** 1.2.x 把「哪些层换成公共 prefab / 哪个按钮挂红点 / 选中态」等取舍都压成了 `to_specs.py` 里的正则和启发式，每遇到新稿就加一条规则、出错再改规则，模型退化成跑流水线。本版把这些判断交回模型，脚本只保留确定性工作并如实记账。

### Added

- **`scripts/project_facts.py`（新）**：扫描 `<项目>/assets/pages/**/*.lh`（排除 skilltest）自动产出项目事实，不手写规则：
  - 脚本组件 `_$comp`：uuid / scriptPath / 挂在哪些节点类型 / 典型节点名；Button 挂 `Button.ts` 数量、**挂 `Reddot.ts` 的真实皮肤清单**（`res://` 皮肤按 `.meta` uuid 反解成切图名）、`selected:true` 皮肤、`labelColors` 分布；红点挂在 Box/Image 等非 Button 节点上的先例。
  - 公共 prefab：uuid、路径、实例数、常用节点名、作为 List itemRender 次数、**自身 `.lh` 内部子节点 id/名字/类型/几何**、**工程真实实例的 overrides 样例**（写 overrides 直接照抄）。
  - 输出 `<work>/project_facts.md`（约 20KB 摘要，`--detail N` / `--only 关键字` 调细节）+ `project_facts.json`；缓存于 `~/.laya-ui-from-lanhu/cache/`，`--refresh` 重扫。
- **`to_specs.py`**：
  - `--reddot 层名或切图基名,...`：模型复核后点名挂 `Reddot.ts`；**删掉 `REDDOT_BTN_RE` 正则**，默认一律不挂，只在 `specs.decisions.md` 标注「工程里同皮肤按钮有 Reddot 先例 ×n」。`Button.ts`/`Reddot.ts` 组件 uuid 改为从项目事实取（事实缺失才退回内置常量）。
  - **`specs.decisions.md`**：逐按钮记录 stateNum/selected 判定方法与依据、是否挂脚本、红点先例提示；逐 prefab 实例记录触发规则、吸收的层、overrides 字段。
  - `--refresh-facts`。
- **`SKILL.md` 重写**：以「工作方式：脚本出事实，模型做判断」为核心，列出分工表、模型必须复核的 4 件事、直接编辑 `specs.json` 的格式速查（Button `_comp`/`selected`、Prefab `overrides`）。

### Changed

- **`rules/prefab_rules.json` 精简**：删掉写死的 `scripts`（含红点正则）；删掉名不副实的 `icon_item_cell`（`组 29` 实际是 504×128 整行而非 102×103 格子）；`common_dialog` 的 detect 限定宽 668（避免命中非弹窗底的 `img_com_ejtk`）；其余保留为「设计稿层组合 = 哪个工程 prefab」的分派线索。
- **`to_specs.py` 进度条**：成对 `<底图>`+`<底图>$bar` → `PanelProgressBar` 实例，overrides 按工程真实写法（`BagFragmentItem`/`CorpsAidAIView`）：`bgImg` 外框尺寸；`pbPl` 内缩边 (dx,dy) + 设计稿已完成宽度；`pbImg` 内槽满宽（运行时只改 `pbPl.width`）；`pbLb` 按设计稿文本 bbox 居中并带描边/字号。
- **`to_specs.py` 九宫格**：`grid_db.json` 没有的切图读 `.meta` 的 `importer.sizeGrid` 兜底（`progress_bbdj_di`/`$bar` 7,7,7,7）。
- **`to_specs.py` Button**：两态按钮选中态用 `preview.png` 像素比对；整张竖排两态页签（如 `btn_djxp` 120×204 当一层）取单态尺寸 `120×102` 贴底并 `selected:true`。
- **`to_specs.py` 其余公共 prefab**：`CommonHeadItem`（头像框+框内头像 → overrides 改 `img_zjm_txk2`/`headImg` 贴图与位置、隐藏等级/VIP/默认框）、`CommonDialogView`（`img_com_ejtk` 宽 668 的弹窗底 → 覆盖高度/背景尺寸/标题等占位文本）、`PanelProgressBar`、列表项 `LimitGiftItem`（行内文本 overrides）。
- **`build_lh.py`**：落盘覆盖写入 prefab 实例的 `_$child` overrides、通用 `_$comp` 脚本组件、Button `selected`；修复 `_comp` 写入时的 `KeyError`。
- **`render_check.py`**：prefab 展开时 overrides 递归传到 `Panel`/`Box` 子节点并让 `Panel` 按 pbPl 宽度裁剪生效；Button 按 `selected` 取对应 state 并画 `label`；Image 支持 `useSourceSize`+scale 与 `.meta` 九宫格；Label 支持锚点/缩放。

### Verified

- 离线单测 31 例全过（新增：Button 脚本取自项目事实 + `--reddot` 才挂 + 决策记录先例提示；进度条成对 → `PanelProgressBar` overrides 断言；离线渲染 prefab overrides 递归 + Panel 裁剪像素断言）。
- 13 个 `.lh`（背包补充、限时礼包、限时活动×3、邮件×2、排行×4、签到）重跑全部 `VALID`；背包补充 `mean_abs_diff` 9.71：底部 `装备` 蓝底选中 / `专武` 白底、`碎片` 亮态贴底 / `道具` 暗态与设计稿一致；碎片格进度条为 `PanelProgressBar` 实例（九宫格 7,7,7,7、设计稿 84/100 填充、`15/20` 居中描边）与工程 `BagFragmentItem.bar` 同构。

## [1.2.1] - 2026-12-22

对齐标准答案的剩余结构差距：把工程里已实现页面挂的**公共 prefab** 自动装配到生成的 `.lh` 里（之前只按 Image 还原外观或标 `预制体占位`）。

### Added

- **`rules/prefab_rules.json`（新建）**：设计稿特征 → 工程 prefab。
  - `bind`：`顶部` 693×124 → `pages/home/HomeHeadResourceView.lh`（放 `0,0`，吸收 `顶部`）；同级同时有 `元宝资源`(h≈43)+`铜钱资源`(h≈45) → `pages/common/CommonTopResItem.lh`（放 `元宝资源` 左上角 +(1,3)，实测 `175,23 → 176,26`，吸收 `元宝资源/铜钱资源/微信关闭`）。
  - `list_items`：平铺行模板 `组 1` 550×153 → `pages/limitgift/LimitGiftItem.lh`（工程 `LimitGiftView.giftList` 的 itemRender 同款）。
  - prefab uuid 从 `<项目>/assets/<prefab>.meta` 读取；缺 `.meta` 时整条规则不生效，退回原占位/内联处理。
- **`to_specs.py`**：`load_prefab_rules / Ctx.prefab_uuid / find_prefab_binds / make_prefab_node / list_item_rule`。`convert_children` 先按 `bind` 吸收触发层与相关散层，再做容器分组与平铺行识别（生成 `Prefab` 节点，子节点不写入 spec）；`make_flat_list` 命中 `list_items` 时 `itemRender` 生成带 `width/height` 的 prefab 实例（`list_item_rule` 兼容 `norm_base` 去尾数字后的基名，同时用模板原始层名再比一次）；统计新增 `prefab=N`（= `.lh` 里实际序列化的 prefab 实例数，列表项算 1 个）。
- **`build_lh.py`**：spec 里 `prefab` 节点走 `scene.instantiatePrefab(uuid, {name}, parent)` + `addNode` + 设 `x/y`（列表项再加 `width/height`）+ `syncNode`；`Fixer.fix` 对 prefab 实例只校 `name/x/y/宽高覆盖`，不再抛「prefab 实例装配尚未启用」。
- **`render_check.py`**：prefab 实例按 `<assets>/**/*.meta` 的 uuid 反查 `.lh` 递归展开渲染（`res://` 贴图同样按 uuid 解析，嵌套 prefab、`visible:false`、`scaleX/Y`、`anchorX/Y` 支持；List 模板是 prefab 时按实例宽高重复）；prefab 内运行时占位默认文案（`Label`/`label`/`Title`）不画；找不到 prefab 时保留黄色 `<uuid>` 占位框。
- 离线单测 28 例（新增：顶部/资源条 prefab bind、平铺行 itemRender 用 prefab、缺 `.meta` 时规则跳过）。

### Verified

落盘结构对照工程标准答案逐键一致：

| 生成文件 | 节点 | 生成结果 | 标准答案 |
|---|---|---|---|
| `LimitActivity{Daily,Weekly,Monthly}View.lh` | 顶部 | `{"_$prefab":"23292c02-…","name":"CommonTopResItem","x":176,"y":26}` | `LimitGiftView.lh` 同名同坐标同 uuid |
| 同上 | 中间列表 | `组_54 > List rowList (x13,y246,550×793, r1×5, spaceY7)`，itemRender `{"_$prefab":"b08a99a2-…","name":"LimitGiftItem","width":550,"height":153}` | `LimitGiftView.giftList (x152,y338,550×830,r1×6,spaceY7)`，itemRender 同 uuid |
| `BagSupplementTestView.lh`、`MailAwardView.lh`、`RankMainView.lh`、`RankEmptyView.lh`、`SignWelfareView.lh` | 顶部 | `{"_$prefab":"89f7bd99-…","name":"HomeHeadResourceView","x":0,"y":0,"centerX":0}` | `BagView.lh` 同 uuid 同字段 |

| 稿 | prefab | 缺图提醒变化 | mean_abs_diff 1.2.0 → 1.2.1 | VALID |
|---|---|---|---|---|
| 限时活动 每日/每周/每月限购 | 各 2（CommonTopResItem + LimitGiftItem） | 6 个动态/预制体占位 → **0 缺图** | 16.33/16.38/16.36 → 25.34/25.43/25.41（静态壳见下） | 全 VALID |
| 背包补充 | 1（HomeHeadResourceView） | 仅剩 1 个道具 id 占位 | 11.10 → **10.37** | VALID |
| 邮件 MailAwardView | 1（HomeHeadResourceView） | 顶部不再计入占位 | 65.03 → 65.62 | VALID |
| 排行榜 RankMainView / RankEmptyView | 各 1 | 不变 | 21.61 → **21.03** / 51.98 → **50.13** | VALID |
| 签到福利01、限时礼包、MailDetail、RankReward、RankServer | 0/1/0/0/0 | 不变 | 102.69 → **101.04** / 45.29 / 32.18 / 14.65 / 21.86 | 全 VALID |

- 限时活动 `mean_abs_diff` 上升是预期的：值钱的行位图被换成 `LimitGiftItem` 预制体实例，离线渲染只能画 prefab 的静态壳（`rewardList` 的 `IconItem` 是空模板、标题/次数/按钮文字运行时才填），设计稿那侧是烤好图的整行位图。结构正确性以 `.lh` 与 `LimitGiftView.lh` 逐节点比对为准。
- 13 个生成 `.lh` 全部通过 `Laya_ValidateLayaAsset`。

### Still missing (未做)

- 其它公共 prefab：`IconItem` 整格（`组 29` 102×103）、`CommonDialogView`、`PanelProgressBar`、`CommonHeadItem` 等未登记，仍按占位/Image 处理。
- `Button.ts` / `Reddot.ts` 脚本组件不自动挂（`Button` 只有 `_$type:"Button"` + `stateNum` 等属性）。
- prefab 实例里运行时数据（头像、道具格、文本）静态不填；`重置时间` 等运行时文本仍按设计稿静态值生成。

## [1.2.0] - 2026-12-22

以工程已实现 `.lh` 为标准答案对齐抽测稿：限时购的中间列表在标准答案里是 `LimitGiftView.giftList`（`List repeat(1,6) spaceY=7`，itemRender 为 `LimitGiftItem` 预制体），而我们之前生成的是静态散节点。本轮补齐两类结构性差距。

### Added

- **平铺散层等距行 → `List`**（`to_specs.py` 新增 `find_flat_rows / make_flat_list`）：设计稿把每行压成一张 ~550×153 位图（`组 1 拷贝 9~12`）、按钮/次数/价格散落在同层、没有每行 container 时，按「同基名 + 同尺寸 + 同 x + 等距 y，≥3 行」找行锚点；以第 1 行为 `itemRender`（container 取子节点、位图取自身，并把行范围内 ±12px 的按钮/文本收进模板），`repeatY=行数`、`spaceY=行距-行高`。限时活动三屏生成 `rowList r1x5 550x793 spaceY=7`，对应标准 `giftList r1x6 spaceY=7`。
- **`btn_` 切图 → `Button`**：`btn_` 开头且 ≥40×30 的切图生成 `Button`，`stateNum` 由切图自然高 ÷ 节点高推断（≈2 → 2 态、≈3 → 3 态，如 `btn_com_mzmy` 190×124 → 2、`btn_com_huangs` 200×73 → 1），并写标准按钮默认的 `label/labelSize/labelColors/labelAlign/labelVAlign`；统计新增 `button=N`。
- 离线单测 25 例（新增平铺行 List + 按钮 stateNum 推断）。

### Verified

| 稿 | 指标 | 1.1.3 | 1.2.0 |
|---|---|---|---|
| 限时活动 每日/每周/每月限购 | 中间 5 行 | 无 List，4 行位图被跳过、右侧按钮/次数/价格散落静态节点 | **List r1x5 550×793 spaceY=7**，5 行全部渲染 |
| 限时活动 | mean_abs_diff | 22.33 / 22.35 / 22.33 | **16.33 / 16.38 / 16.36** |
| 背包补充 | mean_abs_diff | 11.31 | **11.10**（按钮 btn_com_qh01/qh03 2 态、btn_com_fh 1 态） |
| 邮件 MailAwardView | mean_abs_diff | 65.10 | 65.03 |
| 排行榜 RankMainView / RankEmptyView | mean_abs_diff | 24.1 / 54.48 | **21.61 / 51.98** |
| 限时礼包、邮件 MailDetailView、RankReward/RankServer、签到 | mean_abs_diff | — | 不变（45.29 / 32.18 / 14.65 / 21.86 / 102.69），7+5 个 `.lh` 全 VALID |

- 试过给 `img_xslb_bjtu` 写 `bg_rules.json` 按标准 576×1024 摆放，离线对比反涨（16.4 → 39.2，因设计稿是满屏拉伸稿），未保留该规则。
- 仍与标准答案有差距（未做）：顶部资源条预制体（标准 `CommonTopResItem` / `HomeHeadResourceView`）不装配；List item 未拆成独立预制体（标准 `LimitGiftItem.lh`）、道具格未用 `IconItem` 预制体；`Button.ts`/`Reddot.ts` 脚本不挂；`重置时间` 等运行时文本按设计稿静态值生成。

## [1.1.3] - 2026-12-22

抽测三份不同排版的新设计稿（限时礼包 / 背包补充 / 限时活动）并修复抽测暴露的两处问题。

### Fixed

- `--names` 多画板映射支持画板名首尾空格（蓝湖实际画板名 `每月限购 ` 带尾空格，之前落到 `View01.lh`）：映射键与画板名双向 trim + `clean_name` 兜底匹配。
- 顶部资源条子层平铺在顶层（无 `顶部` 父容器）时的误报：`rules/name_alias.json` 新增 `prefab_parts`（`元宝资源` h=43 / `铜钱资源` h=45 / `微信关闭` h=60），按名字+高度归 `预制体占位`；`composite_bitmaps` 新增 `组 1` 550×153（限时活动整行拼合截图，含礼包名+4道具+次数+领取按钮）。
- 离线单测 24 例。

### Verified

| 抽测设计稿 | 排版 | 生成 `.lh` | img/lbl/box/list/grid/fuzzy | VALID | mean_abs_diff | 缺图提醒 |
|---|---|---|---|---|---|---|
| 限时礼包 (`933a7010…`) | 1431×1280 整板，散件屏+浮层 | `LimitGiftTestView.lh` | 21/5/5/1/0/0 | VALID | 45.29 | `bg_com_mb`（①缺新版背景）、`图层 1`（②整屏拼合） |
| 背包补充 (`b515e79b…`) | 单屏散件 720×1280 | `BagSupplementTestView.lh` | 25/4/4/0/3/0（素材目录补图 2） | VALID | **11.31** | 无（仅顶部预制体+道具 id 占位） |
| 限时活动 (`77577423…`) | 3 画板多屏 2220×1280 | `LimitActivity{Daily,Weekly,Monthly}View.lh` | 各 30/15/5/0/3/4 | 全 VALID | 22.33 / 22.35 / 22.33 | `组 1`（②整行拼合），①缺切图 0 |

- 主要视觉差异仍是已知限制：新版整屏背景缺失（限时礼包黑底）、动态道具 id 空格、按钮/顶部/IconItem 预制体未自动装配。

## [1.1.2] - 2026-12-22

继续核对三份稿的缺图提醒：逐张查看设计稿裁图并与已实现 `.lh` 对照，把剩余"缺图"再分成真缺切图与设计稿拼合截图。

### Added

- 名称规整匹配：`Atlas.lookup` / `SearchIndex.lookup` 在精确、模糊之间增加一步「去空格/合并重复下划线」（`img_jbxt _xbt3` → `img_jbxt__xbt3` → `img_jbxt_xbt3`），命中 `atlas/friendjb/img_jbxt_xbt3.png`（九宫格 15,8,4,8），计入 `fuzzy`。
- `rules/name_alias.json`：
  - `by_name_size` 增 `全服奖励` 100×107 → `atlas/rank/btn_phb_qfujl.png`（已实现 `RankView` 的 `btnQf` 同款）；
  - `prefab_containers` 增 `组 29` 102×103 → `pages/common/IconItem.lh`（奖励格整格截图，框+图标+角标数量+红点均由 IconItem 生成）；
  - 新增 `composite_bitmaps`：`未标题-2` 496×428 / 379×328、`组 261` 594×56 登记为「拼合截图位图」。
- 缺失分类新增 `整屏拼合位图`（≥700×1200 且非规范前缀的默认名位图，如 `图层 80`、`图层 919`、`图层 573`）与 `拼合截图位图`；两者列入提醒但单独归为「需向美术确认底图」，清单顶部改为 `① 缺图，要美术补切图` / `② 设计稿给的是整屏/拼合截图位图`两组；带 `img_/bg_` 前缀的整屏位图（`img_gg_bjtu`、`bg_com_mb`）不降级，仍按缺图提醒。
- 离线单测 23 例。

### Verified

- 重跑三份稿（7 个 `.lh` 全 `VALID`）：
  - 邮件提醒 4 → 3 个名字：`bg_com_mb`、`img_gg_bjtu`（①要补图）、`图层 919`（②整屏拼合）；`组 29` 改判预制体占位；对比度不变（MailDetailView 32.18 / MailAwardView 65.1）。
  - 排行榜提醒 5 → 3 个名字，且全部是②拼合截图位图：`图层 573`、`未标题-2`、`组 261`；`全服奖励` 与 `img_jbxt__xbt3` 已直接生成 Image；mean_abs_diff：RankRewardView 19.5→14.65、RankMainView 24.2→24.1。
  - 签到提醒 1 个名字：`图层 80`（②整屏拼合，新版 720×1280 整屏底图美术未单独出，旧版 `img_qdfl_bjtu.jpg` 720×990 仍在工程）；对比度不变（102.69）。
- 结论：三份稿没有任何一个是"漏切的切图"；工程 atlas 与美术资源目录都找不到的只剩设计稿导出的整屏/拼合截图位图，以及两处新版整屏背景（邮件 `img_gg_bjtu`/`bg_com_mb`）。

## [1.1.1] - 2026-12-22

与工程已实现 `.lh` 逐项比对后，把「假缺失」从缺图提醒里剔除，并补上乱名层到已有切图的映射。

### Added

- `rules/name_alias.json`：乱名/占位层与工程已有资源对应表（只认「图层名 + 尺寸」双匹配）：
  - `底` 720×107 → `atlas/common/img_com_yqqhd.png`（39×107 九宫格拉伸，工程 34 个 `.lh` 在用）
  - `返回按钮` 78×52 → `atlas/common/btn_com_fh.png`
  - `组 266` 288×89 → `atlas/rank/img_phb_mq01b.png`
  - `顶部` 693×124 → 公共预制体 `pages/home/HomeHeadResourceView.lh`（其子节点 头像/头像框/钻石/金币/矩形/微信关闭 都算预制体占位）
  - 动态 id：`^i\d{4,}$` 道具图标、`^head_i\d+` 头像
- `to_specs.py`：
  - 别名命中直接生成 Image（统计 `alias=N`）；
  - `纯色：xxxxxx` 图层生成 `Box{ bgColor }`（统计 `color=N`，与工程 `RankView.lh` 的 `#e1eef5` 写法一致）；
  - 缺失分类新增 `预制体占位`、`动态/预制体`、`空图层`，清单只对 `缺素材/位图`、`疑似漏切图` 两类发「⚠️ 需要补图 / !! 提醒」，其余放「不算缺图」段落备查；明细新增「父级」列；递归祖先链识别预制体子节点。
- 离线单测 22 例。

### Verified

- 重跑三份稿（7 个 `.lh` 全 `VALID`）：提醒名单由 邮件 15 / 排行榜 9 / 签到 5 个名字收敛为 4 / 5 / 1；对比图 mean_abs_diff：邮件 MailAwardView 71.3→65.1、排行榜 RankMainView 25.4→24.2，其余不变。
- 剩余真实缺口（工程 atlas 与美术资源目录都没有）：邮件新版整屏背景 `img_gg_bjtu`、弹窗整屏底 `bg_com_mb`/`图层 919`；排行榜 `全服奖励` 宝箱入口图标、弹窗遮罩 `图层 573`；签到新版 720×1280 整屏背景 `图层 80`（旧版 720×990 `img_qdfl_bjtu.jpg` 仍在工程里）。

## [1.1.0] - 2026-12-22

修复真实设计稿对比度差的两类问题，并加入用户配置与缺图搜索/提醒。

### Added

- `user_config.py`：用户级配置 `~/.laya-ui-from-lanhu/config.json`（`project` 项目路径、`out_dir` UI 导出目录名、`asset_search` 缺失图片搜索路径、`copy_found`、`atlas_dir`）。
  - `.lh` 统一输出到 `<project>/assets/pages/<out_dir>`；从素材目录补进来的图片统一放到 `<project>/assets/atlas/<同名目录>`。
  - `bootstrap.py` 新增 `--project/--out-dir/--asset-search/--no-copy-found`，缺配置时进待办（退出码 4）；`pipeline.py` 默认复用配置。
- `to_specs.py`：
  - `--asset-search`（可多次/分号分隔，递归索引 `.png/.jpg/.jpeg/.webp`，同名优先 `切片库>通用>按钮>图标>…`）+ `--copy-found` + `--found-dir`：atlas 没命中的切图去美术资源目录按名找，命中就拷入工程并直接生成 `Image`。
  - **缺图提醒**：工程 atlas 与素材目录都找不到的名字汇总到 `specs.missing.md` 顶部「⚠️ 需要补图」并在控制台打印 `!! 提醒`；清单新增「素材库」✅/❌ 列。
  - 缺失清单三分分类：缺素材/位图（`pixel:true` 或 ≥100×100 中文/默认名大图）/ 疑似漏切图 / 动态非规范。
  - 切图名清洗与模糊候选支持全角/半角括号缩放描述：`btn_com_huangs（缩放90）→ btn_com_huangs`。
- `lanhu_api.py`：
  - 顶层浮层归属：挂在 `board.visible` 顶层的弹窗/按钮/整屏位图按中心点到画板矩形距离（≤160px）归到最近一屏，并按原 z 序叠放（修复邮件、排行榜共享浮层整片丢失）。
  - 画板宽度阈值放宽到 650~920，被溢出撑大的 803 宽画板组仍识别为一屏并规范回 720×1280（修复排行榜只认出 2/4 屏）。
  - 散件屏补全：多屏稿里顶层整屏位图（≥650×1200）且不在任何画板组内 → 补「散件屏@x(位图名)」（修复排行榜「参与区服」弹窗整屏丢失）。
  - PS 位图层（`pixels:true`）输出 `pixel:true` 标记。
- 离线单测扩到 21 例（浮层 z 序、803 宽画板、散件屏、pixel、括号模糊、缺失分类、素材搜索导入与提醒、用户配置路径规则）。

### Changed

- `pipeline.py`：`--out-dir` 语义改为 `assets/pages` 下的 UI 导出目录名（默认取配置）；`--project` 默认取配置；新增 `--asset-search`、`--copy-found/--no-copy-found`。
- `bootstrap.py`：体检输出与 `--json` 增加用户配置及解析后的 `.lh` 输出目录 / 补图目录 / 搜索路径。

### Verified

- 三份真实设计稿重跑（7 个 `.lh` 全部 `VALID`）：邮件 2 屏（顶层浮层已归入，`img_com_kls`/`btn_com_huangs`/`组 250`/`领取` 恢复，`img_zjm_gzjj` 从素材目录导入到 `assets/atlas/demo/`）；排行榜 4 屏（`RankMainView`/`RankEmptyView`/`RankRewardView`/`RankServerView`，顶层 11 层浮层归位）；签到福利01 1 屏（126 节点，2 个 List）。
- 两边都找不到的整屏位图/默认名大图在控制台与清单中被点名（邮件 15 个名字、排行榜 9 个、签到福利 5 个）。

## [1.0.0] - 2026-12-22

首个公开版本。

### Added

- `pipeline.py`：一条命令跑完 蓝湖 URL → raw-tree → specs → `.lh` → IDE 校验 → 离线渲染对比。
- `lanhu_api.py`：直连蓝湖 API 的客户端（复用 `~/.lanhu-mcp/cookie.json`），`raw.ts` 的 Python 移植（与 TS 输出逐字节一致），并增强：
  - 散件平铺画板识别（整块 board 当 1 个画板，避免只抓到页签栏组）；
  - `detailDetach` 链接 `child=` 优先于父图 `image_id`。
- `to_specs.py`：raw-tree → 流水线 specs：
  - 切图名模糊归一化（去 `缩放NN/透明度到NN%/选中/改色` 后缀、去尾数字，且 atlas 必须真有该文件）；
  - `rules/grid_db.json` 九宫格经验库自动套用（仅当切图被拉伸/压缩）；
  - 多行文本自动 `wordWrap + fitContent=height`；
  - 重复规则容器 → `List`（挂 `ItemListRenderHandler.ts`）；
  - 输出 `specs.missing.json/.md` 缺切图清单（疑似漏切图 / 动态非规范 分类）。
- `build_lh.py`：通过 LayaAir IDE MCP 建树落盘，按 spec 校正 IDE 落盘偏差（幂等），清理残留临时 `Root*`（不保存场景），`Laya_ValidateLayaAsset` 校验。
- `render_check.py`：离线渲染 `.lh`（PIL）并与设计稿 `preview.png` 按画板 origin 并排对比。
- `bootstrap.py`：Python 依赖体检、自动安装 `lanhu-mcp` fork（自带 `vendor/lanhu-mcp`，`npm install --legacy-peer-deps` + `npm run build`）、登记 `~/.workbuddy/mcp.json`（改前备份）、提醒蓝湖登录与 LayaAir IDE 的 AI/MCP 服务。
- `SKILL.md`：WorkBuddy 技能编排、参数、规则、限制、分享方式与排障表。
- 离线单测 `tests/test_offline.py`（12 例）与 GitHub Actions CI（语法 / 单测 / LF / 密钥扫描）。

### Verified

- 真实设计稿端到端（3 份稿 / 5 个 `.lh`，全部 `VALID`）：多画板稿（邮件 2 屏、排行榜 2 屏）与散件平铺稿（签到福利01，126 节点 → 2 个 List + 3 处九宫格 + 3 处模糊切图名）。
- `bootstrap.py --install` 在全新空目录完成安装+构建，stdio 握手列出 9 个 MCP 工具并真实调用成功。
- IDE 不可达时 `bootstrap.py` 退出码 4 并给出人工动作，`build_lh.py` 退出码 3 阻断。

### Limitations

- 不导出切图、不生成逻辑 TS；公共 prefab / 按钮交互不自动装配。
- 平铺稿整板宽 > 770（两屏并排）暂不支持。
