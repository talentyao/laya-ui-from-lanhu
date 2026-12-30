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
