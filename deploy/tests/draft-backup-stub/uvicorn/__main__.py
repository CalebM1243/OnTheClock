"""Stand-in for ``python -m uvicorn ontheclock.main:app ...``, found through PYTHONPATH.

What deploy/draft-backup.ps1 asks of the server, and nothing else: it answers /healthz
with the models' state, writes a kept copy of the projections when /api/v1/dynasty/
trade-values is asked for (of season OTC_STUB_SEASON, 2027 if unset, after OTC_STUB_DELAY seconds; not at all with OTC_STUB_NOKEPT), and records how it was started. Mode (OTC_STUB): "" normal,
"silent" never answers. It stops by itself when the script that started it is gone, as a
server sharing a closed window does, and after two minutes whatever happens.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

OUT = Path(os.environ["OTC_STUB_OUT"])
MODE = os.environ.get("OTC_STUB", "")
PARENT = os.getppid()


def watch() -> None:
    started = time.time()
    while time.time() - started < 120:
        time.sleep(0.5)
        if os.getppid() != PARENT:
            break
    os._exit(0)


def write_copy(kept: Path) -> None:
    kept.mkdir(parents=True, exist_ok=True)
    (kept / f"projections-{os.environ.get('OTC_STUB_SEASON', '2027')}.json.gz").write_bytes(b"x")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args: object) -> None:
        pass

    def _send(self, code: int, body: object) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        models = Path(os.environ.get("ONTHECLOCK_MODELS_DIR", ""))
        if self.path == "/healthz":
            broken = (models / "broken.flag").exists()
            self._send(200, {"status": "ok", "models": "unreadable" if broken else "present"})
        elif self.path.startswith("/api/v1/dynasty/trade-values"):
            kept = Path(os.environ.get("ONTHECLOCK_KEPT_DIR", ""))
            if not os.environ.get("OTC_STUB_NOKEPT"):
                delay = float(os.environ.get("OTC_STUB_DELAY", "0"))
                threading.Timer(delay, write_copy, args=(kept,)).start()
            self._send(503, {"detail": "stand-in"})
        else:
            self._send(404, {})


def main() -> None:
    args = sys.argv[1:]
    port = int(args[args.index("--port") + 1])
    host = args[args.index("--host") + 1]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "argv.json").write_text(json.dumps(args), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k.startswith("ONTHECLOCK_")}
    (OUT / "env.json").write_text(json.dumps(env), encoding="utf-8")
    with (OUT / "pids.txt").open("a", encoding="utf-8") as pids:
        # The time too: Windows soon gives a finished process's number to another one.
        pids.write(f"{os.getpid()} {int(time.time() * 1000)}\n")
    threading.Thread(target=watch, daemon=True).start()
    if MODE == "silent":
        time.sleep(120)
        return
    ThreadingHTTPServer((host, port), Handler).serve_forever()


main()
