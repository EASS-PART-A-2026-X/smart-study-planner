"""Check a hosted copy of the app from outside: the rehearsal here, or the public site.

    docker compose -f deploy/compose.hosted.yml up --build --wait
    python scripts/check_hosted.py --rehearsal          # this computer
    python scripts/check_hosted.py https://SITE         # after a deployment

From outside: the site answers, the API is not reachable through it, and other sites
cannot open its connection or set its login cookie. This part writes nothing.
--rehearsal also looks inside the containers of deploy/compose.hosted.yml: only the
frontend is published, there is no demo account, the server does not run as root, and
an account and its data survive replacing every container. That signs up a throwaway
account in the rehearsal's own volume. Standard library only.
"""

import argparse
import http.client
import json
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", "deploy/compose.hosted.yml"]
REHEARSAL = "http://localhost:18501"
ELSEWHERE = "https://elsewhere.example"
API_PATHS = ("/health", "/openapi.json", "/docs", "/courses", "/auth/me")
FAILED: list[str] = []


def check(what: str, passed: bool, seen: object = "") -> None:
    print(("ok    " if passed else "FAIL  ") + what)
    if not passed:
        print(f"      got: {seen}")
        FAILED.append(what)


def ask(site: str, method: str, path: str, **headers: str) -> tuple[int, str, str]:
    """The status, content type and start of the answer. Redirects are not followed."""
    parts = urlsplit(site)
    kinds = {"http": http.client.HTTPConnection, "https": http.client.HTTPSConnection}
    connection = kinds[parts.scheme](parts.netloc, timeout=30)
    try:
        connection.request(
            method, path, headers={k.replace("_", "-"): v for k, v in headers.items()}
        )
        answer = connection.getresponse()
        # An open WebSocket has no body to wait for.
        body = (
            ""
            if answer.status == 101
            else answer.read(20_000).decode("utf-8", "replace")
        )
        return answer.status, answer.headers.get("Content-Type", ""), body
    finally:
        connection.close()


def open_websocket(site: str, origin: str) -> int:
    return ask(
        site,
        "GET",
        "/_stcore/stream",
        Origin=origin,
        Connection="Upgrade",
        Upgrade="websocket",
        Sec_WebSocket_Version="13",
        Sec_WebSocket_Key="c21hcnQtc3R1ZHktcGxhbg==",
        Sec_WebSocket_Protocol="streamlit",
    )[0]


def from_outside(site: str) -> None:
    status, _, body = ask(site, "GET", "/_stcore/health")
    check(
        "the frontend is healthy", (status, body.strip()) == (200, "ok"), (status, body)
    )
    status, kind, body = ask(site, "GET", "/")
    check("the page is served", status == 200 and "text/html" in kind, (status, kind))
    # Streamlit answers an unknown address with its own page, so the status says nothing.
    found = [
        path
        for path in API_PATHS
        if "json" in (answer := ask(site, "GET", path))[1] or "swagger" in answer[2]
    ]
    check("the API is not reachable through the site", not found, found)
    seen = open_websocket(site, site), open_websocket(site, ELSEWHERE)
    check("the page's connection opens for this site only", seen == (101, 403), seen)
    tries = [
        ask(site, "POST", "/session", X_Ticket="made-up", **origin)[0]
        for origin in ({}, {"Origin": ELSEWHERE}, {"Origin": site})
    ]
    check("the login cookie needs a real ticket", tries == [403] * 3, tries)


def compose(*args: str, given: str | None = None) -> str:
    done = subprocess.run(
        [*COMPOSE, *args],
        cwd=ROOT,
        input=given,
        capture_output=True,
        text=True,
        check=False,
    )
    if done.returncode:
        raise SystemExit(f"docker compose {' '.join(args)} failed:\n{done.stderr}")
    return done.stdout.strip()


# Runs inside the backend, the only place from which its API can be reached.
CALLS = """
import json, os, sys, urllib.error, urllib.request
answers, token = [], ""
for method, path, body in json.load(sys.stdin):
    request = urllib.request.Request(
        f"http://127.0.0.1:{os.environ['PORT']}{path}", method=method,
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=100) as response:
            answers.append([response.status, json.load(response)])
    except urllib.error.HTTPError as error:
        answers.append([error.code, None])
    if path == "/auth/login" and answers[-1][0] == 200:
        token = answers[-1][1]["access_token"]
print(json.dumps(answers))
"""


def calls(*requests: tuple) -> list:
    given = json.dumps(requests)
    return json.loads(
        compose("exec", "-T", "backend", "python", "-c", CALLS, given=given)
    )


def rehearsal() -> None:
    rows = compose("ps", "--format", "json").splitlines()
    published = {
        row["Service"]
        for row in map(json.loads, rows)
        if any(port["PublishedPort"] for port in row["Publishers"] or [])
    }
    check("only the frontend is published", published == {"frontend"}, published)
    owner = compose(
        "exec", "-T", "backend", "stat", "-c", "%U", "/proc/1", "data/app.db"
    )
    check("nothing runs as root", owner.split() == ["appuser"] * 2, owner)

    demo = {"email": "demo@example.com", "password": "demo-planner-2026"}
    account = {"email": f"hosted-{uuid.uuid4().hex[:8]}@example.com"}
    account["password"] = uuid.uuid4().hex
    limits = {"weekly_hours": {"sunday": 2, "wednesday": 2}}
    answers = calls(
        ("POST", "/auth/login", demo),
        ("POST", "/auth/signup", account),
        ("POST", "/auth/login", account),
        ("POST", "/courses", {"name": "Automata"}),
        ("PUT", "/constraints", limits),
        ("POST", "/plan", None),
    )
    codes = [code for code, _ in answers]
    check("there is no demo account", codes[0] == 401, codes[0])
    check(
        "sign up, a course and a plan work",
        codes[1:] == [201, 200, 201, 200, 200],
        codes,
    )

    print("...   replacing every container")
    compose("down")  # no --volumes: the data stays
    compose("up", "--wait")
    login, courses, plan = calls(
        ("POST", "/auth/login", account),
        ("GET", "/courses", None),
        ("GET", "/plan", None),
    )
    kept = (
        login[0] == 200 and courses[1] == [answers[3][1]] and plan[1] == answers[5][1]
    )
    check(
        "the account, the course and the plan survived", kept, (login[0], courses, plan)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("site", nargs="?", default=REHEARSAL)
    parser.add_argument("--rehearsal", action="store_true")
    options = parser.parse_args()
    if options.rehearsal and options.site != REHEARSAL:
        parser.error("--rehearsal is for this computer only")
    from_outside(options.site.rstrip("/"))
    if options.rehearsal:
        rehearsal()
    if FAILED:
        raise SystemExit(f"{len(FAILED)} checks failed.")
    where = "This is the rehearsal, not Railway." if options.site == REHEARSAL else ""
    print("All checks passed.", where)


if __name__ == "__main__":
    main()
