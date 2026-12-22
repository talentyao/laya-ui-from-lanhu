# Changelog

格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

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
