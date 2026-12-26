"""Plays the AI service for the browser tests: each answer depends only on the last message."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tests.fake_ai import error, message, text, use

FACTORS = [{"name": "水膠比", "low": 0.35, "high": 0.5}, {"name": "爐石粉", "unit": "%", "low": 20, "high": 60}]
MARKDOWN = "**結論**：已提出設計。\n\n| 項目 | 值 |\n|---|---|\n| 試驗次數 | 13 |\n\n[外部連結](https://example.com) ![圖](https://example.com/x.png)"


def reply(request):
    messages = request["messages"]
    last = messages[-1]["content"][0]
    if last["type"] == "tool_result":
        called = [b["name"] for b in messages[-2]["content"] if b["type"] == "tool_use"]
        return [text(MARKDOWN if "propose_design" in called else "請確認這兩個因子。")]
    if "新增因子" in last["text"] and "已確認並執行" in last["text"]:
        return [use("load_skill", name="doe-method-selection"), use("propose_design", method="ccd")]
    if last["text"].startswith("[平台通知]"):
        return [text("設計已建立，請依試驗順序拌和。")]
    if "規劃" in last["text"]:
        return [use("get_project"), use("propose_factors", factors=FACTORS)]
    return None


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        request = json.loads(self.rfile.read(int(self.headers["content-length"])))
        blocks = reply(request)
        body = message(blocks, len(request["messages"])) if blocks else error("invalid_request_error", "測試用的錯誤")
        data = json.dumps(body).encode()
        self.send_response(200 if blocks else 400)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def serve() -> str:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"
