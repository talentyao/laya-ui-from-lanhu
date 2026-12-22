# Changelog

格式参照 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循语义化版本。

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
