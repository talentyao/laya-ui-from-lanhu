# -*- coding: utf-8 -*-
"""LayaAir IDE MCP 最小客户端（Streamable HTTP）。端点默认 http://127.0.0.1:18090/ai/mcp，可用 LAYA_MCP_URL 覆盖。"""
import json
import os
import urllib.error
import urllib.request

def _default_url():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rules", "bootstrap.json")
    try:
        return json.load(open(p, encoding="utf-8")).get("laya_url") or "http://127.0.0.1:18090/ai/mcp"
    except Exception:
        return "http://127.0.0.1:18090/ai/mcp"


URL = os.environ.get("LAYA_MCP_URL") or _default_url()


def _parse_body(body, content_type):
    ct = (content_type or "").lower()
    if "text/event-stream" in ct or body.lstrip().startswith("event:") or body.lstrip().startswith("data:"):
        events = []
        for chunk in body.split("\n\n"):
            datas = [ln[5:].strip() for ln in chunk.splitlines() if ln.startswith("data:")]
            if datas:
                try:
                    events.append(json.loads("\n".join(datas)))
                except Exception:
                    pass
        return events
    try:
        return [json.loads(body)] if body.strip() else []
    except Exception:
        return []


class LayaMcp:
    def __init__(self, url=None, timeout=600):
        self.url = url or os.environ.get("LAYA_MCP_URL") or URL
        self.timeout = timeout
        self.session_id = None
        self._id = 0
        self._post({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "laya-ui-from-lanhu", "version": "1.0"}}})
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _post(self, payload):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "MCP-Protocol-Version": "2025-03-26"}
        if self.session_id:
            headers["mcp-session-id"] = self.session_id
        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                sid = resp.headers.get("mcp-session-id")
                if sid:
                    self.session_id = sid
                return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace") if hasattr(e, "read") else ""
            return e.code, "", body

    def call(self, name, arguments=None):
        self._id += 1
        status, ct, body = self._post({"jsonrpc": "2.0", "id": self._id, "method": "tools/call",
                                       "params": {"name": name, "arguments": arguments or {}}})
        evs = _parse_body(body, ct)
        if not evs:
            raise RuntimeError("MCP 无响应 HTTP %s: %s" % (status, body[:300]))
        msg = evs[-1]
        if "error" in msg:
            raise RuntimeError("MCP error: %s" % json.dumps(msg["error"], ensure_ascii=False)[:400])
        return msg.get("result", msg)

    def tool(self, name, arguments=None):
        r = self.call(name, arguments)
        txt = "\n".join(c.get("text", "") for c in r.get("content", []) if isinstance(c, dict)) if isinstance(r, dict) else str(r)
        try:
            return json.loads(txt)
        except Exception:
            return {"raw_text": txt}


def ping(url=None):
    """IDE MCP 是否在线。返回 (ok, 说明)。"""
    u = url or os.environ.get("LAYA_MCP_URL") or URL
    try:
        req = urllib.request.Request(u, data=json.dumps({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "ping", "version": "1"}},
        }).encode("utf-8"), headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}, method="POST")
        with urllib.request.urlopen(req, timeout=6) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            return ("protocolVersion" in body), "HTTP %s" % resp.status
    except urllib.error.HTTPError as e:
        # 有的版本 initialize 后回 405/400 但服务本身是活的
        return (e.code in (400, 405)), "HTTP %s" % e.code
    except Exception as e:
        return False, str(e)[:120]
