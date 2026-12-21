"""Check the running Docker Compose stack from outside, as a user would meet it.

    docker compose up --build --wait
    python scripts/check_stack.py

It signs up a throwaway account and checks that a plan is built through all the
services, that the data survives replacing every container, and that a stopped AI
service gives a clear error while everything else keeps working. It replaces and
restarts the containers but never deletes the data volume. Standard library
only, so it needs no virtual environment.
"""

import json
import subprocess
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timedelta
from pathlib import Path

BACKEND = "http://127.0.0.1:8000"
FRONTEND = "http://127.0.0.1:8501"
ROOT = Path(__file__).resolve().parent.parent
DAYS = (
    "sunday",
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
)
DEMO = {"email": "demo@example.com", "password": "demo-planner-2026"}


def compose(*args: str) -> str:
    done = subprocess.run(
        ["docker", "compose", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise SystemExit(f"docker compose {' '.join(args)} failed:\n{done.stderr}")
    return done.stdout.strip()


def call(method: str, path: str, body: dict | None = None, token: str = ""):
    """The status code and the JSON answer, for errors too."""
    request = urllib.request.Request(BACKEND + path, method=method)
    request.add_header("Content-Type", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    data = json.dumps(body).encode() if body is not None else None
    try:
        with urllib.request.urlopen(request, data, timeout=100) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def check(what: str, passed: bool, seen: object = "") -> None:
    print(("ok    " if passed else "FAIL  ") + what)
    if not passed:
        raise SystemExit(f"      got: {seen}")


def log_in(account: dict) -> str:
    code, answer = call("POST", "/auth/login", account)
    check(f"{account['email']} can log in", code == 200, answer)
    return answer["access_token"]


def main() -> None:
    published = [
        port["PublishedPort"]
        for port in json.loads(compose("ps", "ai-service", "--format", "json"))[
            "Publishers"
        ]
        if port["PublishedPort"]
    ]
    check("the AI service has no published port", not published, published)
    with urllib.request.urlopen(FRONTEND, timeout=10) as page:
        check("the page is served", page.status == 200, page.status)

    token = log_in(DEMO)
    code, courses = call("GET", "/courses", token=token)
    check("the demo account has its courses", len(courses) == 4, courses)

    account = {"email": f"stack-{uuid.uuid4().hex[:8]}@example.com"}
    account["password"] = uuid.uuid4().hex
    check("sign up", call("POST", "/auth/signup", account)[0] == 201)
    token = log_in(account)
    _, course = call("POST", "/courses", {"name": "Automata"}, token)
    task = {
        "title": "Exercise 3",
        "course_id": course["id"],
        "type": "homework",
        "due_at": (datetime.now() + timedelta(days=5)).isoformat(timespec="seconds"),
        "estimated_hours": 3,
    }
    code, answer = call("POST", "/tasks", task, token)
    check("add a task", code == 201, answer)
    limits = {"weekly_hours": dict.fromkeys(DAYS, 2)}
    code, answer = call("PUT", "/constraints", limits, token)
    check("save the free hours", code == 200, answer)
    code, plan = call("POST", "/plan", token=token)
    planned = sum(day["planned_hours"] for day in plan.get("days", []))
    check("a plan is built, with all 3 hours in it", planned == 3, plan)

    print("...   replacing every container")
    compose("down")  # no --volumes: the data stays
    compose("up", "--wait")
    token = log_in(account)
    code, kept = call("GET", "/plan", token=token)
    check("the plan survived", kept == plan, kept)
    log_in(DEMO)

    print("...   stopping the AI service")
    compose("stop", "ai-service")
    try:
        code, answer = call("POST", "/plan", token=token)
        check(
            "a new plan answers 503",
            (code, answer) == (503, {"detail": "AI service unavailable"}),
            (code, answer),
        )
        check("the saved plan is kept", call("GET", "/plan", token=token)[1] == plan)
        check("tasks still work", len(call("GET", "/tasks", token=token)[1]) == 1)
    finally:
        compose("up", "--wait")
    code, answer = call("POST", "/plan", token=token)
    check("after a restart, a plan is built again", code == 200, answer)
    print("All checks passed.")


if __name__ == "__main__":
    main()
