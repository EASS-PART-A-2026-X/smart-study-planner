"""A private frontend, backend and empty database for browser tests, on free ports.

The model is the one thing replaced: a small server here answers in place of the AI
service, so a test knows what was "understood". With `groq=True` the real AI service
runs too, and the small server is its provider. Nothing has to be running, and nobody's
data is touched.
"""

import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import httpx
import pytest

ROOT = Path(__file__).parents[2]

# By path: gets the request's body, returns a status, the answer's body and, if needed,
# its headers.
Answers = dict[str, Callable[[dict], tuple]]


def model_server(answers: Answers) -> ThreadingHTTPServer:
    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            status, answer, *headers = answers[self.path](sent)
            body = json.dumps(answer).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers[0] if headers else {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", 0), Model)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(url: str, process: subprocess.Popen, log: Path) -> None:
    for _ in range(240):
        if process.poll() is not None:
            break
        try:
            if httpx.get(url, timeout=1).is_success:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    pytest.fail(f"{url} did not start:\n{log.read_text(errors='replace')[-2000:]}")


def stop(process: subprocess.Popen) -> None:
    """End a server and what it started (uv runs the backend as its child)."""
    if sys.platform == "win32":
        tree = ["taskkill", "/F", "/T", "/PID", str(process.pid)]
        subprocess.run(tree, capture_output=True, check=False)
    else:
        process.terminate()
    process.wait(timeout=20)


@contextmanager
def private_stack(
    folder: Path, answers: Answers, groq: bool = False
) -> Iterator[tuple[str, str]]:
    """The addresses of a frontend and its backend, with their files in `folder`."""
    model = model_server(answers)
    Thread(target=model.serve_forever, daemon=True).start()
    api_port, site_port = free_port(), free_port()
    api, site = (f"http://127.0.0.1:{port}" for port in (api_port, site_port))
    model_url = f"http://127.0.0.1:{model.server_port}"
    ai_port = free_port()
    ai = f"http://127.0.0.1:{ai_port}"
    # The backend has its own Python environment; the frontend runs in this one.
    ours = ("VIRTUAL_ENV", "UV_PROJECT")
    env = {k: v for k, v in os.environ.items() if k not in ours}
    backend_env = env | {
        "DATABASE_URL": f"sqlite:///{(folder / 'app.db').as_posix()}",
        "AI_SERVICE_URL": ai if groq else model_url,
    }

    def fastapi(service: str) -> list[str]:
        command = ["uv", "run", "--no-dev", "--no-sync"]
        if not (ROOT / service / ".venv").exists():  # as in CI
            command.remove("--no-sync")
        return [*command, "fastapi", "run", "app/main.py", "--host", "127.0.0.1"]

    frontend = [sys.executable, "-m", "streamlit", "run", "main.py"]
    frontend += ["--server.headless=true", "--server.address=127.0.0.1"]
    commands = [
        (
            [*fastapi("backend"), f"--port={api_port}"],
            "backend",
            backend_env,
            f"{api}/health",
        ),
        (
            [*frontend, f"--server.port={site_port}"],
            "frontend",
            env | {"BACKEND_URL": api},
            f"{site}/_stcore/health",
        ),
    ]
    if groq:
        # Groq's address is replaced, so nothing can leave this computer.
        ai_env = env | {
            "AI_MODEL": "groq:openai/gpt-oss-120b",
            "GROQ_API_KEY": "made-up",
            "GROQ_BASE_URL": model_url,
        }
        ai_command = [*fastapi("ai-service"), f"--port={ai_port}"]
        commands.insert(0, (ai_command, "ai-service", ai_env, f"{ai}/health"))
    running = []
    try:
        for command, where, its_env, health in commands:
            log = folder / f"{where}.log"
            with log.open("w") as out:
                process = subprocess.Popen(
                    command, cwd=ROOT / where, env=its_env, stdout=out, stderr=out
                )
            running.append((process, health, log))
        for process, health, log in running:
            wait_for(health, process, log)
        yield site, api
    finally:
        for process, *_ in running:
            stop(process)
        model.shutdown()
        model.server_close()
