#!/usr/bin/env python3
"""Zero-downtime Python stdlib bootstrapper for Spark Watch dev/preview server.

On warm starts (`.venv` + `spark_watch.db` ready), immediately execs Uvicorn.
On cold container starts, binds port 3000 within milliseconds so platform
pre-warming succeeds immediately, provisions `.venv` and the SQLite demo
database in the background, and hands off the live listening socket directly to
Uvicorn via `--fd` with zero downtime and the same PID.
"""

from __future__ import annotations

import html
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_PY = ROOT_DIR / ".venv" / "bin" / "python"
DB_PATH = ROOT_DIR / "spark_watch.db"


def parse_host_port(argv: list[str]) -> tuple[str, int]:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "3000"))
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--host" and i + 1 < len(argv):
            host = argv[i + 1]
            i += 2
            continue
        if arg.startswith("--host="):
            host = arg.split("=", 1)[1]
            i += 1
            continue
        if arg == "--port" and i + 1 < len(argv):
            port = int(argv[i + 1])
            i += 2
            continue
        if arg.startswith("--port="):
            port = int(arg.split("=", 1)[1])
            i += 1
            continue
        i += 1
    return host, port


def is_runtime_ready() -> bool:
    if not (VENV_PY.exists() and os.access(VENV_PY, os.X_OK)):
        return False
    if not os.getenv("DATABASE_URL") and not (DB_PATH.exists() and DB_PATH.stat().st_size > 0):
        return False
    check = subprocess.run(
        [
            str(VENV_PY),
            "-c",
            "import fastapi, uvicorn, sqlalchemy, alembic, sklearn, jinja2, python_multipart, websockets",
        ],
        cwd=str(ROOT_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return check.returncode == 0


class PreboundHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, sock: socket.socket, handler_cls: type[BaseHTTPRequestHandler]):
        super().__init__(sock.getsockname(), handler_cls, bind_and_activate=False)
        self.socket = sock
        self.server_address = sock.getsockname()

    def server_close(self) -> None:
        # Intentionally keep the listening socket open for `uvicorn --fd` handoff.
        pass


def main() -> None:
    os.chdir(ROOT_DIR)
    os.environ.setdefault("SPARK_ALLOW_IFRAME", "1")
    host, port = parse_host_port(sys.argv[1:])

    if is_runtime_ready():
        os.execv(
            str(VENV_PY),
            [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(port)],
        )

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.listen(128)

    state: dict[str, str | bool | None] = {
        "stage": "Installing Python dependencies...",
        "ready": False,
        "error": None,
    }

    class StartupHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:
            if self.path.startswith("/api/health"):
                payload = json.dumps(
                    {
                        "status": "starting" if not state["error"] else "error",
                        "stage": state["stage"],
                        "error": state["error"],
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

            stage_txt = html.escape(str(state["stage"] or "Preparing runtime..."))
            err_block = ""
            if state["error"]:
                err_block = f'<p style="color:#ff8585;margin-top:12px;font-size:13px;">{html.escape(str(state["error"]))}</p>'
            body = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <meta http-equiv="refresh" content="3" />
  <title>Spark Watch — Starting</title>
</head>
<body style="margin:0;min-height:100vh;display:grid;place-items:center;background:#090E0D;color:#E6F2EC;font-family:system-ui,-apple-system,sans-serif;">
  <main style="max-width:420px;padding:32px;border-radius:14px;background:#121B17;border:1px solid #22342C;text-align:center;">
    <div style="font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:#53E3A4;font-weight:700;">Spark Watch</div>
    <h1 style="margin:10px 0 8px;font-size:20px;font-weight:600;">Starting FastAPI &amp; ML Engine</h1>
    <p style="margin:0;color:#9FB5AA;font-size:14px;line-height:1.5;">{stage_txt}</p>
    {err_block}
    <p style="margin:18px 0 0;color:#6E857A;font-size:12px;">This page will refresh automatically once ready.</p>
  </main>
</body>
</html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Refresh", "3")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_HEAD(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()

    httpd = PreboundHTTPServer(sock, StartupHandler)

    def bootstrap_worker() -> None:
        try:
            state["stage"] = "Provisioning Python virtual environment and ML packages..."
            subprocess.run(
                ["bash", str(ROOT_DIR / "scripts" / "ensure_env.sh"), "requirements.txt"],
                cwd=str(ROOT_DIR),
                check=True,
            )

            if not os.getenv("DATABASE_URL") and not (DB_PATH.exists() and DB_PATH.stat().st_size > 0):
                state["stage"] = "Applying Alembic migrations and seeding Greenview Campus demo data..."
                env = os.environ.copy()
                env.setdefault("SPARK_SETUP_PASSWORD", "SparkWatch@2026")
                subprocess.run(
                    [str(VENV_PY), "-m", "scripts.setup"],
                    cwd=str(ROOT_DIR),
                    env=env,
                    check=True,
                )

            state["stage"] = "Warming Python bytecode and handing off to Uvicorn..."
            subprocess.run(
                [str(VENV_PY), "-m", "compileall", "-q", "app"],
                cwd=str(ROOT_DIR),
                check=False,
            )
            state["ready"] = True
            httpd.shutdown()
        except Exception as exc:  # noqa: BLE001
            state["error"] = str(exc)
            print(f"[spark-watch] Bootstrap failed: {exc}", file=sys.stderr, flush=True)

    worker = threading.Thread(target=bootstrap_worker, daemon=True)
    worker.start()

    print(f"[spark-watch] Listening on http://{host}:{port} while bootstrapping runtime...", flush=True)
    httpd.serve_forever(poll_interval=0.2)

    if not state["ready"]:
        sock.close()
        sys.exit(1)

    time.sleep(0.05)
    os.set_inheritable(sock.fileno(), True)
    print("[spark-watch] Bootstrap complete. Handing off live socket to Uvicorn...", flush=True)
    os.execv(
        str(VENV_PY),
        [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--fd", str(sock.fileno())],
    )


if __name__ == "__main__":
    main()
