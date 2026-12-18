"""Servidor local que imita docker/nginx/nginx.conf sin Docker.

Uso: python3 scripts/local/dev_server.py <ruta a docker/html> [puerto] [url api]
(normalmente se lanza desde scripts/local/run_local.sh)
"""
import http.server
import mimetypes
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HTML_ROOT = Path(sys.argv[1]).resolve()
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 4343
API = (sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:5001").rstrip("/")
SLUG = re.compile(r"^/[A-Za-z0-9-]+$")
HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade",
       "proxy-authorization", "proxy-authenticate", "content-length", "host", "x-real-ip"}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _proxy(self, target_path):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        req = urllib.request.Request(API + target_path, data=body, method=self.command)
        for k, v in self.headers.items():
            if k.lower() not in HOP:
                req.add_header(k, v)
        # Como nginx (proxy_set_header Host $host): el ingreso con huella ata las llaves a este dominio.
        if self.headers.get("Host"):
            req.add_header("Host", self.headers["Host"])
        req.add_header("X-Forwarded-For", self.client_address[0])
        # Como nginx: la IP la fija el proxy (el límite de intentos de ingreso la usa), nunca el cliente.
        req.add_header("X-Real-IP", self.client_address[0])
        try:
            resp = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as err:
            resp = err
        except urllib.error.URLError as err:
            return self._send(502, f"API no disponible: {err.reason}".encode(), "text/plain; charset=utf-8")
        data = resp.read()
        self.send_response(resp.status if hasattr(resp, "status") else resp.code)
        for k, v in resp.headers.items():
            if k.lower() not in HOP:
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _send(self, code, data, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _file(self, path):
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._send(200, path.read_bytes(), ctype)

    def _static(self, path):
        candidate = (HTML_ROOT / path.lstrip("/")).resolve()
        if HTML_ROOT in candidate.parents or candidate == HTML_ROOT:
            if candidate.is_dir():
                candidate = candidate / "index.html"
            if candidate.is_file():
                return self._file(candidate)
        if path.startswith("/reservas") or SLUG.match(path):
            return self._file(HTML_ROOT / "reservas.html")
        if path.startswith("/facturacion/"):
            return self._file(HTML_ROOT / "facturacion.html")
        return self._file(HTML_ROOT / "index.html")

    def _route(self):
        parts = urlsplit(self.path)
        path, query = parts.path, ("?" + parts.query if parts.query else "")
        if path.startswith("/api/"):
            return self._proxy(path + query)
        if path.startswith("/uploads/"):
            return self._proxy("/api" + path + query)
        if path == "/health":
            return self._proxy("/api/health")
        if self.command not in ("GET", "HEAD"):
            return self._send(405, b"Method not allowed", "text/plain")
        if any(seg.startswith(".") for seg in path.split("/")):
            return self._send(404, b"Not found", "text/plain")
        return self._static(path)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _route


if __name__ == "__main__":
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"GymIA local en http://localhost:{PORT} (API -> {API})", flush=True)
    server.serve_forever()
