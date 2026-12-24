# -*- coding: utf-8 -*-
"""技能启用/首次运行时的环境自检与自动装配。

做四件事：
  1. Python 依赖检查（requests / pillow；numpy 可选，只影响渲染对比的像素差指标）
  2. lanhu-mcp：没装就自动装（技能自带 vendor/lanhu-mcp 源码 -> 拷到 ~/.lanhu-mcp/server -> npm install -> npm run build），
     并在 ~/.workbuddy/mcp.json 里登记（改前自动备份）
  3. 蓝湖登录态 ~/.lanhu-mcp/cookie.json 检查：没有就提示用户让助手调用一次 lanhu_login（浏览器扫码/登录）
  4. LayaAir IDE MCP（127.0.0.1:18090）探测：不可达时给出明确的人工动作（打开 IDE、用 3.3+、开 AI/MCP 服务），
     并在 mcp.json 里补登 layaair 地址

用法:
  python bootstrap.py                 # 只体检，不改任何东西
  python bootstrap.py --install       # 缺 lanhu-mcp 就自动安装，并登记 mcp.json
  python bootstrap.py --install --lanhu-src <本地源码目录或 git 地址>   # 指定安装源
  python bootstrap.py --json          # 机器可读输出（给 SKILL 流程用）
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_DIR = os.path.dirname(HERE)
sys.path.insert(0, HERE)

def _load_cfg():
    p = os.path.join(SKILL_DIR, "rules", "bootstrap.json")
    if os.path.exists(p):
        try:
            return json.load(open(p, encoding="utf-8"))
        except Exception:
            return {}
    return {}


_BOOT = _load_cfg()
HOME = os.path.expanduser("~")
MCP_JSON = os.path.expanduser(_BOOT.get("mcp_json") or "~/.workbuddy/mcp.json")
COOKIE_FILE = os.path.expanduser(_BOOT.get("cookie_file") or "~/.lanhu-mcp/cookie.json")
DEFAULT_INSTALL = os.path.expanduser(_BOOT.get("install_dir") or "~/.lanhu-mcp/server")
LAYA_URL = os.environ.get("LAYA_MCP_URL") or _BOOT.get("laya_url") or "http://127.0.0.1:18090/ai/mcp"
MCP_NAMES = _BOOT.get("mcp_names") or {"lanhu": "lanhu", "layaair": "layaair"}
_FALLBACK_DIRS = [os.path.expanduser(x) for x in (_BOOT.get("fallback_dirs") or [])]


def _read_mcp_json():
    if not os.path.exists(MCP_JSON):
        return {"mcpServers": {}}
    d = json.load(open(MCP_JSON, encoding="utf-8"))
    d.setdefault("mcpServers", {})
    return d


def _find_lanhu_server(cfg_mcp):
    """返回 (name, dist_index_path 或 None)。"""
    for name, v in (cfg_mcp.get("mcpServers") or {}).items():
        if "lanhu" not in name.lower():
            continue
        args = v.get("args") or []
        cand = args[0] if isinstance(args, list) and args and isinstance(args[0], str) else v.get("command")
        if cand and os.path.exists(cand) and cand.endswith(".js"):
            return name, cand
        return name, None
    return None, None


def _is_lanhu_install_dir(d):
    pkg = os.path.join(d, "package.json")
    dist = os.path.join(d, "dist", "index.js")
    if not (os.path.exists(pkg) and os.path.exists(dist)):
        return False
    try:
        return "lanhu" in json.load(open(pkg, encoding="utf-8")).get("name", "")
    except Exception:
        return False


def _find_install_dir(cfg_mcp):
    for p in [os.environ.get("LANHU_MCP_DIR"), cfg_mcp.get("lanhu_dir"), _find_lanhu_server(cfg_mcp)[1]]:
        if p and os.path.exists(p):
            d = p if os.path.isdir(p) else os.path.dirname(os.path.dirname(p))
            if _is_lanhu_install_dir(d):
                return d
            if os.path.isdir(os.path.join(d, "dist")):
                return d
    for p in [DEFAULT_INSTALL] + _FALLBACK_DIRS:
        if _is_lanhu_install_dir(p):
            return p
    return None


def _find_source(args_src):
    _cfg = _load_cfg()
    cands = [args_src, os.environ.get("LANHU_MCP_SRC"), _cfg.get("lanhu_repo"), _cfg.get("lanhu_src"),
             os.path.join(SKILL_DIR, "vendor", "lanhu-mcp")]
    for p in cands:
        if not p:
            continue
        if os.path.isdir(p) and os.path.exists(os.path.join(p, "package.json")):
            return ("dir", p)
        if p.startswith("http") or p.endswith(".git"):
            return ("git", p)
    return (None, None)


def _run(cmd, cwd, timeout=900):
    print("  $ %s   (cwd=%s)" % (cmd, cwd))
    r = subprocess.run(cmd, cwd=cwd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    out = r.stdout.decode("utf-8", errors="replace")
    if r.returncode != 0:
        print(out[-1500:])
    return r.returncode == 0


def install_lanhu(args):
    cfg_mcp = _read_mcp_json()
    cur = _find_install_dir(cfg_mcp)
    if cur and not args.force and not args.dir:
        print("[lanhu-mcp] 已安装:", cur)
        return cur
    kind, src = _find_source(args.lanhu_src)
    if not kind:
        print("[lanhu-mcp] 找不到安装源：技能里没有 vendor/lanhu-mcp，也没给 --lanhu-src。")
        print("            请把 fork 推到内网仓库后填 rules/bootstrap.json 的 lanhu_repo，或用 --lanhu-src 指向本地源码目录。")
        return None
    target = args.dir or DEFAULT_INSTALL
    if os.path.abspath(src or "") == os.path.abspath(target):
        print("[lanhu-mcp] 安装源就是目标目录:", target)
        return target
    print("[lanhu-mcp] 安装到:", target, " 来源:", kind, src)
    if os.path.exists(target):
        if args.force:
            shutil.rmtree(target)
        else:
            print("[lanhu-mcp] 目标目录已存在但不完整（缺 dist 或 package.json），将覆盖源码文件（保留 node_modules）")
    os.makedirs(target, exist_ok=True)
    if kind == "git":
        tmp = target + ".clone"
        if os.path.exists(tmp):
            shutil.rmtree(tmp)
        if not _run('git clone --depth 1 "%s" "%s"' % (src, tmp), HOME, 300):
            return None
        for nm in os.listdir(tmp):
            if nm in (".git",):
                continue
            s, d = os.path.join(tmp, nm), os.path.join(target, nm)
            if os.path.isdir(s):
                if os.path.exists(d):
                    shutil.rmtree(d)
                shutil.copytree(s, d)
            else:
                shutil.copy2(s, d)
        shutil.rmtree(tmp, ignore_errors=True)
    else:
        for nm in ("package.json", "tsconfig.json", "package-lock.json", "README.md", "LICENSE"):
            s = os.path.join(src, nm)
            if os.path.exists(s):
                shutil.copy2(s, os.path.join(target, nm))
        for nm in ("src",):
            s, d = os.path.join(src, nm), os.path.join(target, nm)
            if os.path.exists(s):
                if os.path.exists(d):
                    shutil.rmtree(d)
                shutil.copytree(s, d)
    if not shutil.which("node") or not shutil.which("npm"):
        print("[lanhu-mcp] 未找到 node/npm，请先安装 Node.js 18+（推荐 22 LTS）后再跑一次")
        return None
    nm = os.path.join(target, "node_modules")
    if not os.path.isdir(os.path.join(nm, "typescript")):
        # --legacy-peer-deps: npm 10 的 arborist 解析 devDeps(vitest) 的 peer 时会崩 (Cannot read properties of null (reading 'edgesOut'))
        if not _run(_BOOT.get("npm_install_cmd") or "npm install --legacy-peer-deps --no-audit --no-fund", target, 900):
            print("[lanhu-mcp] npm install 失败（检查网络/npm 源），可手动在 %s 执行" % target)
            return None
    if not _run(_BOOT.get("npm_build_cmd") or "npm run build", target, 300):
        print("[lanhu-mcp] npm run build 失败")
        return None
    if not _is_lanhu_install_dir(target):
        print("[lanhu-mcp] 构建后仍未找到 dist/index.js")
        return None
    print("[lanhu-mcp] 安装完成:", target)
    return target


def register_mcp(install_dir, url=None):
    """把 lanhu / layaair 登记进 ~/.workbuddy/mcp.json（已存在的不动，改前备份）。返回 (changed, backup_path)。"""
    d = _read_mcp_json()
    servers = d["mcpServers"]
    changed = False
    if install_dir and not any("lanhu" in k.lower() for k in servers):
        servers[MCP_NAMES.get("lanhu") or "lanhu"] = {"command": "node", "args": [os.path.join(install_dir, "dist", "index.js")]}
        changed = True
    if url and not any(v.get("url") == url or ("laya" in k.lower()) for k, v in servers.items()):
        servers[MCP_NAMES.get("layaair") or "layaair"] = {"url": url}
        changed = True
    backup = None
    if changed:
        os.makedirs(os.path.dirname(MCP_JSON), exist_ok=True)
        if os.path.exists(MCP_JSON):
            backup = MCP_JSON + ".bak-" + time.strftime("%Y%m%d-%H%M%S")
            shutil.copy2(MCP_JSON, backup)
        # 保持原文件缩进风格（2 空格）；不打印文件内容（可能含其它服务凭据）
        with open(MCP_JSON, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    return changed, backup


def check_laya():
    import laya_mcp
    ok, msg = laya_mcp.ping(LAYA_URL)
    return ok, msg


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true", help="缺 lanhu-mcp 时自动安装并登记 mcp.json")
    ap.add_argument("--register", action="store_true", help="只登记 mcp.json（用已找到的安装）")
    ap.add_argument("--lanhu-src", default=None, help="lanhu-mcp fork 源码目录或 git 地址")
    ap.add_argument("--dir", default=None, help="lanhu-mcp 安装目录（默认 ~/.lanhu-mcp/server）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--json", action="store_true")
    # 用户配置（启用技能时由用户提供；给了就保存，之后流水线默认复用）
    ap.add_argument("--project", default=None, help="LayaAir 工程根目录")
    ap.add_argument("--out-dir", default=None, help="UI 导出目录名（.lh 放 assets/pages/<目录名>，补图放 assets/atlas/<同名目录>）")
    ap.add_argument("--asset-search", action="append", default=None, help="缺失图片搜索路径（可多次/分号分隔）")
    ap.add_argument("--atlas-dir", default=None, help="覆盖补图目录名（默认同 out-dir 最后一段）")
    ap.add_argument("--copy-found", dest="copy_found", action="store_true", default=None)
    ap.add_argument("--no-copy-found", dest="copy_found", action="store_false")
    args = ap.parse_args()

    import user_config as UC
    patch = {"project": args.project, "out_dir": args.out_dir, "asset_search": args.asset_search,
             "atlas_dir": args.atlas_dir, "copy_found": args.copy_found}
    if any(v is not None for v in patch.values()):
        UC.save({k: v for k, v in patch.items() if v is not None})
    cfg = UC.load()
    cfg_problems = UC.problems(cfg)

    cfg_mcp = _read_mcp_json()
    st = {"python": {}, "lanhu_mcp": {}, "lanhu_login": {}, "layaair_mcp": {}, "config": {}, "actions": []}

    # 1 python deps
    deps = _BOOT.get("python_deps") or ["requests", "PIL", "numpy"]
    req = _BOOT.get("required_deps") or ["requests", "PIL"]
    for m in deps:
        try:
            mod = __import__(m)
            st["python"][m] = getattr(mod, "__version__", "ok")
        except Exception:
            st["python"][m] = None
    if any(not st["python"].get(m) for m in req):
        st["actions"].append("pip install " + " ".join("pillow" if m == "PIL" else m for m in deps))

    # 2 lanhu-mcp
    inst = _find_install_dir(cfg_mcp)
    if (args.install or args.register) and (args.dir or not inst):
        inst = install_lanhu(args) or inst
    st["lanhu_mcp"]["installed"] = bool(inst)
    st["lanhu_mcp"]["dir"] = inst
    st["lanhu_mcp"]["in_mcp_json"] = any("lanhu" in k.lower() for k in cfg_mcp.get("mcpServers", {}))
    if args.install or args.register:
        ch, bak = register_mcp(inst, LAYA_URL)
        st["lanhu_mcp"]["registered_now"] = ch
        if bak:
            st["mcp_json_backup"] = bak
        st["layaair_mcp"]["in_mcp_json"] = True
    if not inst:
        st["actions"].append("把 lanhu-mcp fork 放进技能 vendor/lanhu-mcp（或 --lanhu-src 指定），再跑 python bootstrap.py --install")

    # 3 cookie
    st["lanhu_login"]["cookie"] = os.path.exists(COOKIE_FILE)
    if not st["lanhu_login"]["cookie"]:
        st["actions"].append("登录蓝湖：让助手调用 MCP 工具 lanhu_login（弹 Edge 窗口登录一次，之后免登录）；本机没有 lanhu-mcp 会话时可用 node %s 启动后调用" % (os.path.join(inst or DEFAULT_INSTALL, "dist", "index.js")))

    # 4 layaair
    ok, msg = check_laya()
    st["layaair_mcp"] = dict(st["layaair_mcp"], reachable=ok, detail=msg, url=LAYA_URL)
    if not ok:
        st["actions"].append("LayaAir IDE 未就绪：打开 LayaAir IDE 3.3+ -> 打开项目 -> 在 IDE 里启用 AI/MCP 服务（监听 127.0.0.1:18090），再重跑体检")

    st["config"] = dict(cfg, file=UC.CONFIG_PATH, problems=[m for _, m in cfg_problems])
    if cfg.get("project") and cfg.get("out_dir"):
        try:
            st["config"].update(UC.paths(cfg["project"], UC.norm_out_dir(cfg["project"], cfg["out_dir"]), cfg.get("atlas_dir") or ""))
        except ValueError as e:
            st["config"]["problems"].append(str(e))
    if cfg_problems:
        st["actions"].append("缺少用户配置（启用时必须让用户提供）：" + "；".join(m for _, m in cfg_problems) +
                             "。拿到后执行: python bootstrap.py --project \"%s\" --out-dir \"%s\" --asset-search \"%s\"" % (
                                 cfg.get("project") or "<项目路径>", cfg.get("out_dir") or "<UI导出目录名>",
                                 (cfg.get("asset_search") or ["<缺失图片搜索路径>"])[0]))

    if args.json:
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return 0 if not st["actions"] else 4
    print("== 环境体检 ==")
    print("用户配置    :", "项目 %s | 导出目录 %s" % (cfg.get("project"), cfg.get("out_dir")) if not cfg_problems else "未就绪（见待办）")
    if st["config"].get("lh_dir"):
        print("  .lh 输出  : %s" % st["config"]["lh_dir"])
        print("  补图目录  : %s" % st["config"]["atlas_dir"])
    print("  图片搜索  :", "; ".join(cfg.get("asset_search") or []) or "(未设置)")
    print("Python 依赖 :", ", ".join("%s=%s" % (k, v or "缺失") for k, v in st["python"].items()))
    print("lanhu-mcp  :", "已装 %s" % st["lanhu_mcp"]["dir"] if st["lanhu_mcp"]["installed"] else "未安装",
          "| mcp.json 已登记" if st["lanhu_mcp"]["in_mcp_json"] else "| mcp.json 未登记")
    print("蓝湖登录态  :", "有 %s" % COOKIE_FILE if st["lanhu_login"]["cookie"] else "无（需 lanhu_login 登录一次）")
    print("LayaAir MCP:", "在线 %s" % LAYA_URL if st["layaair_mcp"]["reachable"] else "不可达（%s）" % st["layaair_mcp"]["detail"])
    if args.install or args.register:
        print("mcp.json   :", "已更新（备份 %s）" % st.get("mcp_json_backup") if st.get("lanhu_mcp", {}).get("registered_now") else "无需改动")
    if st["actions"]:
        print("\n待办:")
        for i, a in enumerate(st["actions"], 1):
            print("  %d) %s" % (i, a))
    else:
        print("\n全部就绪 ✔")
    return 0 if not st["actions"] else 4


if __name__ == "__main__":
    sys.exit(main() or 0)
