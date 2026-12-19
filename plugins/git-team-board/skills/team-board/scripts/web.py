"""Loopback UI. An unguessable URL fragment authorizes a single server session."""

from __future__ import annotations

import gzip
import json
import shutil
from datetime import date
import secrets
import sys
import alerts
import prototypes
import languages
import library
import settings
import threading
import updater
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from subprocess import TimeoutExpired


def serve(
    snapshot, action, open_browser=False, *, port=0, token=None, maintenance=None
) -> None:
    token = token or secrets.token_urlsafe(32)
    lock = threading.Lock()
    sessions = prototypes.Sessions()
    root = Path(__file__).parent
    files = {
        "/": ("index.html", "text/html"),
        "/en.json": ("en.json", "application/json"),
        "/bundles.js": ("bundles.js", "text/javascript"),
        "/delivery.js": ("delivery.js", "text/javascript"),
        "/markdown.js": ("markdown.js", "text/javascript"),
        "/discussion.js": ("discussion.js", "text/javascript"),
        "/review.js": ("review.js", "text/javascript"),
        "/task-detail.js": ("task-detail.js", "text/javascript"),
        "/task-detail.css": ("task-detail.css", "text/css"),
        "/discussion.css": ("discussion.css", "text/css"),
        "/library.js": ("library.js", "text/javascript"),
        "/library.css": ("library.css", "text/css"),
        "/planner.js": ("planner.js", "text/javascript"),
        "/collaboration.js": ("collaboration.js", "text/javascript"),
        "/preview.js": ("preview.js", "text/javascript"),
        "/directory.css": ("directory.css", "text/css"),
        "/directory.js": ("directory.js", "text/javascript"),
        "/alerts.js": ("alerts.js", "text/javascript"),
        "/alerts.css": ("alerts.css", "text/css"),
        "/card-move.js": ("card-move.js", "text/javascript"),
        "/archive.js": ("archive.js", "text/javascript"),
        "/archive.css": ("archive.css", "text/css"),
        "/board.js": ("board.js", "text/javascript"),
        "/board.css": ("board.css", "text/css"),
        "/logo.svg": ("../../../assets/board.svg", "image/svg+xml"),
    }

    # Keep each server's frontend on the same revision as its imported Python.
    assets = {
        key: ((root / path).read_bytes(), mime) for key, (path, mime) in files.items()
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, content, mime="application/json", status=200, *, prototype=None):
            compress = (
                mime == "application/json"
                and len(content) > 65536
                and "gzip" in self.headers.get("Accept-Encoding", "")
            )
            if compress:
                content = gzip.compress(content, compresslevel=1)
            self.send_response(status)
            if compress:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                prototypes.policy(host, prototype)
                if prototype
                else "default-src 'self'; img-src 'self' blob: data:; media-src blob:; "
                "style-src 'self' 'unsafe-inline'; "
                f"frame-src blob: http://{host}/prototype/; object-src 'none'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'none'",
            )
            if prototype:
                self.send_header("Access-Control-Allow-Origin", "null")
                self.send_header("X-DNS-Prefetch-Control", "off")
                self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            # Switching to source or closing a preview cancels pending assets.
            try:
                self.end_headers()
                self.wfile.write(content)
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True

        def do_GET(self):
            if self.headers.get("Host") != host:
                return self.send_error(404)
            if self.path.startswith("/prototype/"):
                try:
                    with lock:
                        key, mime, fields = sessions.resolve(self.path)
                        if self.headers.get("Sec-Fetch-Dest") == "document":
                            return self.send_error(403)
                        content = action("download", fields)
                except (KeyError, ValueError, OSError, TimeoutExpired):
                    return self.send_error(404)
                return self.send(content, mime, prototype=key)
            if self.path not in files:
                return self.send_error(404)
            content, mime = assets[self.path]
            self.send(content, mime)

        def do_POST(self):
            if (
                self.path != "/api"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or not secrets.compare_digest(self.headers.get("X-Board", ""), token)
            ):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= library.LIMIT * 4 // 3 + 500000:
                    return self.send_error(413)
                payload = json.loads(self.rfile.read(size))
                kind = payload["kind"]
                if (
                    kind
                    not in (
                        "upload",
                        "comment",
                        "create",
                        "change",
                        "claim",
                        "move",
                        "submit",
                        "update-file",
                    )
                    and size > 500000
                ):
                    return self.send_error(413)
                if kind == "alert-test":
                    alerts.native(
                        1, True, bool(payload.get("sound")), payload.get("lang")
                    )
                    return self.send(b"{}")
                if kind == "plugin-update":
                    # Keep GitHub checks out of the board transaction and its lock.
                    if not updater.managed() and payload["mode"] == "status":
                        self.send(b'{"managed":false}')
                    else:
                        self.send(
                            json.dumps(
                                dict(managed=True, **updater.run(payload["mode"]))
                            ).encode()
                        )
                    return
                if kind == "sync":
                    updater.schedule()
                if kind == "pdf-page":
                    import preview

                    with lock:
                        raw = action("download", payload)
                    self.send(
                        json.dumps(preview.pdf_page(raw, payload["page"])).encode()
                    )
                    return
                if kind == "bundle":
                    with lock:
                        stream = action(kind, payload)
                    with stream:
                        size = stream.seek(0, 2)
                        stream.seek(0)
                        self.send_response(200)
                        self.send_header("Content-Type", "application/zip")
                        self.send_header("Content-Length", str(size))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        shutil.copyfileobj(stream, self.wfile)
                    return
                with lock:
                    result = action(kind, payload) if kind != "show" else {}
                    if kind == "preview" and (
                        manifest := result.pop("_prototype", None)
                    ):
                        result["prototype"] = sessions.add(
                            manifest, payload["connection"]
                        )
                    if kind in (
                        "report",
                        "preview",
                        "density",
                        "brief",
                        "pin",
                        "alerts",
                        "watch-alerts",
                    ):
                        self.send(json.dumps(result).encode())
                        return
                    if kind == "download":
                        self.send(result, "application/octet-stream")
                        return
                    unchanged = (
                        kind == "sync"
                        and payload.get("today") == date.today().isoformat()
                        and payload.get("density") == languages.density()
                        and result["revision"] == payload.get("revision")
                        and payload.get("localName") == settings.load()["name"]
                        and result["synced"]
                        and not payload.get("pending")
                    )
                    response = (
                        result
                        if unchanged
                        or "unread" in result
                        or kind in ("detail", "mail", "mail-page", "archive-page")
                        else {
                            "board": snapshot(
                                bool(payload.get("archives")),
                                compact=True,
                                paged=payload.get("paged", False),
                            ),
                            **result,
                        }
                    )
                self.send(
                    json.dumps(
                        response, ensure_ascii=False, separators=(",", ":")
                    ).encode()
                )
            except (
                AttributeError,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                OSError,
                TimeoutExpired,
            ) as exc:
                self.send(json.dumps({"error": str(exc)}).encode(), status=400)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        host = "127.0.0.1:" + str(server.server_port)
        print(f"http://{host}/#{token}", flush=True)
        if open_browser:
            import webbrowser

            webbrowser.open(f"http://{host}/#{token}")
        stop = threading.Event()

        def worker():
            while not stop.wait(30 + secrets.randbelow(61)):
                try:
                    with lock:
                        maintenance()
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    IndexError,
                    TimeoutExpired,
                ):
                    print(
                        languages.translate(
                            "自动归档检查失败，稍后重试", languages.current()
                        ),
                        file=sys.stderr,
                        flush=True,
                    )

        if maintenance:
            threading.Thread(target=worker, daemon=True, name="board-archive").start()
        try:
            server.serve_forever()
        finally:
            stop.set()
