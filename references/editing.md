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
