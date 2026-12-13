"""Optional private submission inbox. Run behind a trusted HTTPS reverse proxy.

This process cannot publish issues. It holds only validated score files for a
human reviewer to inspect and submit separately under a designated account.
"""

from __future__ import annotations

import argparse
import os
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import community


def server(root: Path, port=8788, capacity=500):
    root = Path(root).expanduser().absolute()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_mode & 0o077 or not 1 <= capacity <= 50000:
        raise ValueError("Use a private queue directory (chmod 700) and capacity 1–50000")

    class Inbox(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def log_message(self, *_args):
            pass

        def reply(self, status, obj=None):
            payload = community._json(obj or {}).encode()
            self.send_response(status)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self):
            if self.path != "/v1/submissions":
                return self.reply(404)
            if (
                self.headers.get_content_type() != "application/json"
                or self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length", [])) != 1
                or self.headers.get("Authorization")
                or self.headers.get("Cookie")
            ):
                return self.reply(400)
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 4096:
                    return self.reply(413)
                raw = self.rfile.read(length)
                if len(raw) != length:
                    return self.reply(400)
                row = community._parse(raw)
                community._submission(row)
            except (ValueError, TypeError, OverflowError):
                return self.reply(400)
            name = root / (row["id"] + ".json")
            result = {"id": row["id"]}
            if name.exists():
                return self.reply(409, result)
            if sum(1 for _ in root.glob("*.json")) >= capacity:
                return self.reply(503)
            # Link without overwriting existing files, even across processes.
            try:
                with tempfile.NamedTemporaryFile(dir=root) as output:
                    output.write((community._json(row) + "\n").encode())
                    output.flush()
                    os.fsync(output.fileno())
                    os.link(output.name, name)
            except FileExistsError:
                return self.reply(409, result)
            except OSError:
                return self.reply(503)
            return self.reply(202, result)

    return HTTPServer(("127.0.0.1", port), Inbox)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--port", type=int, default=8788)
    parser.add_argument("--capacity", type=int, default=500)
    args = parser.parse_args()
    with server(args.root, args.port, args.capacity) as inbox:
        print(f"LocalBench inbox on 127.0.0.1:{inbox.server_port}", flush=True)
        try:
            inbox.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
