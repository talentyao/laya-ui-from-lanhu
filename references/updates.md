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
