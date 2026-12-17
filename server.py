"""Runs the prototype on your own computer. Run: python server.py
Uses only the standard library and PyYAML."""
import json, os, sys, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from api import GET, POST, State, handle

ROOT = Path(__file__).parent
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2"}
STATE = State()


class Handler(BaseHTTPRequestHandler):
    def send(self, code, data, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def call(self, path, arg, post=False):
        code, out = handle(STATE, path, arg, post)
        self.send(code, json.dumps(out).encode(), "application/json")

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in GET:
            return self.call(url.path, parse_qs(url.query))
        web = (ROOT / "web").resolve()
        f = (web / (url.path.lstrip("/") or "index.html")).resolve()
        if web in f.parents and f.is_file() and f.suffix in TYPES:
            return self.send(200, f.read_bytes(), TYPES[f.suffix])
        self.send(404, b"Not found", "text/plain")

    def do_POST(self):
        path = urlparse(self.path).path
        # JSON only, so another website open in the browser cannot post to this server
        if path not in POST or self.headers.get("Content-Type") != "application/json":
            return self.send(404, b"Not found", "text/plain")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except ValueError:
            return self.send(400, b'{"error": "Invalid JSON"}', "application/json")
        self.call(path, body, post=True)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    for port in range(8600, 8620):
        try:
            class Server(ThreadingHTTPServer):
                allow_reuse_address = os.name != "nt"   # on Windows, reuse would share a busy port
            httpd = Server(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    else:
        sys.exit("No free port between 8600 and 8619")
    link = f"http://127.0.0.1:{port}"
    print(f"Transaction ROI is running at {link}\nKeep this window open. Press Ctrl+C to stop.")
    if "--no-browser" not in sys.argv:
        threading.Timer(.6, webbrowser.open, [link]).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
