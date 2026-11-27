"""Local-only Web application and optional command-line report export."""

import argparse
import json
import mimetypes
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from repo_ready import VERSION
from repo_ready.ai import advise, enabled
from repo_ready.github import ScanError
from repo_ready.service import ScanService

WEB = Path(__file__).parent / "web"
SERVICE = ScanService()
MAX_BODY = 4096


class Handler(BaseHTTPRequestHandler):
    server_version = "RepoReady/" + VERSION

    def setup(self):
        super().setup()
        self.connection.settimeout(20)

    def log_message(self, format, *args):
        # Do not log repository input, headers, model replies, or upstream error bodies.
        pass

    def send(self, status, body, content_type="application/json; charset=utf-8", retry=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if retry:
            self.send_header("Retry-After", str(retry))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def json(self, status, data, retry=None):
        self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"), retry=retry)

    def validate_host(self):
        host = self.headers.get("Host", "")
        allowed = {"127.0.0.1", "localhost", self.server.server_address[0]}
        try:
            parsed = urllib.parse.urlsplit("http://" + host)
            if parsed.hostname not in allowed or parsed.port != self.server.server_port or parsed.username or parsed.password:
                raise ValueError()
        except ValueError:
            raise ScanError("请求来源不被允许。", "invalid_host", 403) from None
        origin = self.headers.get("Origin")
        if origin and origin != "http://" + host:
            raise ScanError("不允许跨站请求。", "invalid_origin", 403)

    def do_GET(self):
        try:
            self.validate_host()
            path = urllib.parse.urlsplit(self.path).path
            if path == "/api/health":
                return self.json(200, {"status": "ok", "version": VERSION, "aiEnabled": enabled()})
            if path == "/api/demo":
                return self.json(200, SERVICE.demo())
            if path.startswith("/api/"):
                raise ScanError("接口不存在。", "not_found", 404)
            relative = "index.html" if path == "/" else urllib.parse.unquote(path).lstrip("/")
            target = (WEB / relative).resolve()
            if not target.is_relative_to(WEB.resolve()) or not target.is_file() or target.suffix not in {".html", ".js", ".css", ".svg"}:
                raise ScanError("文件不存在。", "not_found", 404)
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.send(200, target.read_bytes(), content_type + ("; charset=utf-8" if target.suffix != ".svg" else ""))
        except ScanError as error:
            self.json(error.status, {"error": str(error), "code": error.code}, error.retry_after)

    def do_POST(self):
        try:
            self.validate_host()
            if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                raise ScanError("请求必须是 JSON。", "invalid_content_type", 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if not 0 < length <= MAX_BODY:
                raise ScanError("请求体为空或超过 4 KiB。", "invalid_body", 413)
            try:
                payload = json.loads(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError()
            except (ValueError, UnicodeDecodeError):
                raise ScanError("JSON 请求格式无效。", "invalid_json", 400) from None
            if self.path == "/api/scan":
                self.json(200, SERVICE.scan(payload.get("url")))
            elif self.path == "/api/advice":
                key = payload.get("reportId")
                if not isinstance(key, str) or len(key) > 32:
                    raise ScanError("报告标识无效。", "invalid_report", 400)
                self.json(200, advise(SERVICE.get_report(key)))
            else:
                raise ScanError("接口不存在。", "not_found", 404)
        except ScanError as error:
            self.json(error.status, {"error": str(error), "code": error.code}, error.retry_after)
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except Exception:
            self.json(500, {"error": "分析遇到未预期的问题，请重试。服务端未返回源码或凭据。", "code": "internal_error"})


def main():
    parser = argparse.ArgumentParser(description="RepoReady · Git 仓库接入体检")
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "localhost"])
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8765")))
    parser.add_argument("--inspect", metavar="GITHUB_URL", help="分析仓库并输出 JSON，不启动 Web 服务")
    args = parser.parse_args()
    if args.inspect:
        try:
            print(json.dumps(SERVICE.scan(args.inspect), ensure_ascii=False, indent=2))
        except ScanError as error:
            print(json.dumps({"error": str(error), "code": error.code}, ensure_ascii=False), file=sys.stderr)
            raise SystemExit(1) from None
        return
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    print(f"RepoReady {VERSION}: http://{args.host}:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
