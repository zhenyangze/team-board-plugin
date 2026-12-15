"""Short-lived file maps for sandboxed task prototypes. No filesystem lookup."""

from __future__ import annotations

import secrets
import time
from urllib.parse import quote, unquote

import bundles

TYPES = {
    "html": "text/html",
    "htm": "text/html",
    "css": "text/css",
    "js": "text/javascript",
    "mjs": "text/javascript",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "svg": "image/svg+xml",
    "webp": "image/webp",
    "gif": "image/gif",
    "avif": "image/avif",
    "ico": "image/x-icon",
    "woff": "font/woff",
    "woff2": "font/woff2",
    "ttf": "font/ttf",
    "otf": "font/otf",
}


def manifest(rid, history, items, batch=None):
    # Only the original upload event determines membership, never nearby
    # timestamps, project-wide names or the currently approved revision.
    for event in reversed(history):
        if batch and event["id"] != batch:
            continue
        ids = bundles.attachments(event)
        if event.get("discussion") or rid not in ids:
            continue
        index = {item["id"]: item for item in items if item["kind"] == "upload"}
        entry = None
        files = {}
        for key in ids:
            item = index.get(key)
            if not item or item["project"] != history[0]["project"]:
                return
            name = bundles.original_path(item)
            mime = TYPES.get(name.split(".")[-1].lower())
            if not mime:
                continue
            bundles.path_for(name)
            if name in files:
                return
            files[name] = (key, mime)
            if key == rid and mime == "text/html":
                entry = name
        if entry:
            return entry, files


class Sessions:
    def __init__(self):
        self.entries = {}

    def add(self, manifest, connection):
        entry, files = manifest
        key = secrets.token_urlsafe(24)
        while len(self.entries) >= 32:
            self.entries.pop(next(iter(self.entries)))
        self.entries[key] = (time.monotonic() + 1800, files, connection)
        return "/prototype/" + key + "/" + quote(entry)

    def resolve(self, path):
        key, _, name = path.split("?", 1)[0].removeprefix("/prototype/").partition("/")
        expires, files, connection = self.entries[key]
        if time.monotonic() > expires:
            del self.entries[key]
            raise KeyError
        rid, mime = files[unquote(name, errors="strict")]
        return key, mime, dict(resource=rid, connection=connection)


def policy(host, key):
    assets = f"http://{host}/prototype/{key}/"
    return (
        "sandbox allow-scripts; default-src 'none'; base-uri 'none'; "
        "frame-ancestors 'self'; form-action 'none'; connect-src 'none'; "
        f"script-src 'unsafe-inline' {assets}; style-src 'unsafe-inline' {assets}; "
        f"img-src data: {assets}; font-src data: {assets}"
    )
