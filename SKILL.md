---
name: laya-ui-from-lanhu
description: 蓝湖设计稿转 LayaAir 3.3 .lh 预制体，或复核已有 UI 的动态列表、公共组件、状态与交付质量。需求文档可选。
---

# 蓝湖转 LayaAir UI

目标是设计还原、结构可开发。仅有蓝湖链接也继续。若提供需求或补充说明，提取显示条件、数据量和交互，区分明示需求、画板证据与推断。禁止虚构业务、协议或运行时类。

## 自动更新

更新交给模型，脚本不写死。每段对话首次使用时按 references/updates.md 检查一次，离线跳过。查 releases/latest 或 git ls-remote --tags，对比 VERSION。先看 git status --porcelain，干净且可快进才 merge --ff-only origin/main。压缩包安装用 archive/refs/tags 并备份。更新后 compileall。

## 完整流程（v1.7.0：每屏和每个列表都需复核）

1. 在技能目录执行 python scripts/bootstrap.py --json。复用项目、导出目录、素材路径，可以只查工程 atlas。只补问缺失的必要信息，首次配置、登录或故障才读 references/setup.md。确认目标工程和目录，检查同名已有文件，保护人工改动。
2. 使用 LayaAir 3.3 编辑模式，构建时会短暂切换临时场景，避免手动切换。执行 python scripts/pipeline.py "<蓝湖URL>" --project "<工程>" --out-dir "<模块>" --name XxxView --work "<本次独立目录>"。多画板改用 --names "画板A=XxxView,画板B=YyyView"。先确定命名可用 --stop-after fetch。保留抓取、转换、IDE 落盘校正与 VALID、渲染和 list_check 全流程。失败先查对应步骤，勿用旧产物。
3. 一次读 specs.dynamic.txt、specs.decisions.md、缺图报告、list_check.md 与 regroup.py outline 大纲。逐屏看 check_NN_side.png，逐区看每张 list_NN_*.png 的原稿、单项和多项，不以数字替代。按屏分批，已核对且未变的材料不重复输入。若列表含 _samples、_cardStates 或 _milestoneLabels，另看 check_NN_samples.png 核对逐行设计值与选中态，模拟图不替代静态验收。只为相关问题读取工程事实、节点片段及下列对应章节，避免一次展开全部 JSON、源码和手册。完整日志留在本地，保留异常、缺图、校验数字。
4. 模型负责结构判断。对照多画板和同类行，核对公共组件、红点、按钮状态和文本、九宫格、ASCII 语义命名、层级与复用。规则重复项检查是否应成 List，异形行、嵌套与互斥状态须人工判断。相同槽位数据只保留一个节点，独有状态合并到 Item，默认仅显示当前态。选中框放模板最上层。单项图残留的行内元素移入 Item。逐个判断叠层，固定底栏和提示可保留但须说明，确认末项能滚到可点击位置。检查长文、国际化、空列表和长屏适配。仅有业务调用参照不等于已完成绑定。
5. 有结构问题就通过 regroup.py 或修订 specs.json 解决，重跑 build_lh、render_check、list_check 并更新动态复核，不能只报告。默认不逐像素微调，开发模式 LAYA_UI_DEV=1 才深查规则与回归。
6. 交付列每屏文件、节点数、VALID、MAE、占位、文本溢出、缺图（含整屏截图）、差异、列表和动态结论。展示并排图和列表图，附报告。占位图禁止交付，溢出需修复。区分离线模拟与运行实测，未验证项明确标记。

## 按需查阅

- 组件选择、状态、红点、星级、重组判断查 references/assembly.md。
- 手改 specs、命令参数、分步重建查 references/editing.md。
- 几何阈值、切图、List 规则或开发调试查 references/rules.md。
- 交付指标和已知限制查 references/delivery.md。
- 仅复核现有页面时可直接执行 python scripts/dynamic_ui.py --project "<工程>" --lh "<文件.lh>" --out "<工作目录>/review"，无需设计稿或写回工程。
