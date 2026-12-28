"""The import window in a real browser, against a real frontend, backend and database.

The model is the one thing replaced: a small server in this file answers in place of
the AI service, so what is found in the text is known. These tests start their own
frontend and backend on free ports, with an empty database in a temporary folder, so
they need nothing running and never touch anyone's data. From frontend/:

    uv run pytest e2e/test_import.py --browser-channel chrome
"""

import json
import os
import socket
import subprocess
import sys
import time
import uuid
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import ClassVar

import httpx
import pytest
from playwright.sync_api import Locator, Page, expect

ROOT = Path(__file__).parents[2]
QUIZ_DAY = date.today() + timedelta(days=10)
EXAM_DAY = date.today() + timedelta(days=20)
QUIZ = "The online quiz is due by 20:00"
EXAM = "The midterm is in room 204"
PDF_QUOTE = "תרגיל 3 להגשה עד 10.1.2027"  # in backend/tests/files/hebrew_syllabus.pdf
TEXT = f"Hello everyone! {QUIZ}. {EXAM}."


def found(quote: str, **fields) -> dict:
    """An item as the AI service answers it."""
    empty = dict.fromkeys(["course_id", "task_id", "date", "time", "location"])
    return {"quote": quote, "flags": []} | empty | fields


def no_course_quiz() -> dict:
    return found(
        QUIZ,
        title="Quiz 1",
        type="online_quiz",
        date=QUIZ_DAY.isoformat(),
        time="20:00",
        flags=["relative_date"],
    )


class Model(BaseHTTPRequestHandler):
    """Answers POST /extract with `items`, after `delay` seconds, or fails."""

    items: ClassVar[list[dict]] = []
    status = 200
    delay = 0.0
    failure = None

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        time.sleep(Model.delay)
        answer = {"items": Model.items, "partly_read": False}
        answer["failure_reason"] = Model.failure
        body = json.dumps(answer).encode()
        self.send_response(Model.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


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


@pytest.fixture(scope="session")
def stack(tmp_path_factory):
    """The addresses of a private frontend and backend."""
    folder = tmp_path_factory.mktemp("stack")
    model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    Thread(target=model.serve_forever, daemon=True).start()
    api, site = (f"http://127.0.0.1:{free_port()}" for _ in range(2))
    # The backend has its own Python environment; the frontend runs in this one.
    ours = ("VIRTUAL_ENV", "UV_PROJECT")
    env = {k: v for k, v in os.environ.items() if k not in ours}
    backend_env = env | {
        "DATABASE_URL": f"sqlite:///{(folder / 'app.db').as_posix()}",
        "AI_SERVICE_URL": f"http://127.0.0.1:{model.server_port}",
    }
    backend = ["uv", "run", "--no-dev", "--no-sync"]
    if not (ROOT / "backend/.venv").exists():  # as in CI
        backend.remove("--no-sync")
    backend += ["fastapi", "run", "app/main.py", "--host", "127.0.0.1", "--port"]
    frontend = [sys.executable, "-m", "streamlit", "run", "main.py"]
    frontend += ["--server.headless=true", "--server.address=127.0.0.1"]
    commands = [
        ([*backend, api.rsplit(":", 1)[1]], "backend", backend_env, f"{api}/health"),
        (
            [*frontend, f"--server.port={site.rsplit(':', 1)[1]}"],
            "frontend",
            env | {"BACKEND_URL": api},
            f"{site}/_stcore/health",
        ),
    ]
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


def stop(process: subprocess.Popen) -> None:
    """End a server and what it started (uv runs the backend as its child)."""
    if sys.platform == "win32":
        tree = ["taskkill", "/F", "/T", "/PID", str(process.pid)]
        subprocess.run(tree, capture_output=True, check=False)
    else:
        process.terminate()
    process.wait(timeout=20)


class User:
    """A new account with two courses: its page, and the API to see what is saved."""

    def __init__(self, page: Page, site: str, api: httpx.Client, language: str) -> None:
        self.page = page
        self.api = api
        account = {"email": f"e2e-{uuid.uuid4().hex}@example.com"}
        account["password"] = uuid.uuid4().hex
        self.api.post("/auth/signup", json=account).raise_for_status()
        token = self.api.post("/auth/login", json=account).json()["access_token"]
        self.api.headers["Authorization"] = f"Bearer {token}"
        self.api.patch("/auth/me", json={"language": language}).raise_for_status()
        self.courses = {
            name: self.api.post("/courses", json={"name": name}).json()["id"]
            for name in ("Statistics", "Algorithms")
        }
        page.goto(site)
        self.widget("go-login").get_by_role("button").click()
        page.locator(".st-key-auth-email input").fill(account["email"])
        page.locator(".st-key-auth-password input").fill(account["password"])
        self.click("auth-submit")
        expect(self.widget("import-open")).to_be_visible()

    def widget(self, key: str) -> Locator:
        return self.page.locator(f".st-key-{key}")

    def field(self, n: int, name: str) -> Locator:
        """A field of the item in place `n`, whichever text it came from."""
        keys = f"[class*='st-key-import-'][class*='-{n}-{name}']"
        return self.page.get_by_role("dialog").locator(keys)

    def click(self, key: str) -> None:
        self.widget(key).get_by_role("button").click()

    def saved(self) -> list[dict]:
        return self.api.get("/tasks").json()

    def read_text(self, text: str = TEXT) -> None:
        self.click("import-open")
        box = self.widget("import-text").get_by_role("textbox")
        box.fill(text)
        box.press("Control+Enter")
        self.click("import-find")

    def choose_course(self, n: int, name: str) -> None:
        self.field(n, "course").get_by_role("combobox").click()
        self.page.get_by_role("option", name=name).click()

    def tick(self, n: int) -> Locator:
        """Its checkbox: a likely duplicate has one of its own, "anyway"."""
        return self.field(n, "on").or_(self.field(n, "anyway")).get_by_role("checkbox")


@pytest.fixture(autouse=True)
def model():
    Model.items, Model.status, Model.delay = [], 200, 0.0
    Model.failure = None
    return Model


@pytest.fixture
def new_user(page: Page, stack):
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    site, api = stack
    with httpx.Client(base_url=api, timeout=20) as client:
        yield lambda language="en": User(page, site, client, language)


WORDS = {
    "en": {
        "reading": "Reading the text",
        "missing": "Fill in what is missing",
        "saved": "Saved 2 items.",
        "exists": "may already be in your list",
        "save_one": "Save 1 item",
        "added": "Saved 1 item.",
    },
    "he": {
        "reading": "קוראים את הטקסט",
        "missing": "צריך להשלים את מה שחסר",
        "saved": "נשמרו 2 פריטים.",
        "exists": "אולי כבר ברשימה שלך",
        "save_one": "שמירת פריט אחד",
        "added": "נשמר פריט אחד.",
    },
}


@pytest.mark.parametrize("language", ["en", "he"])
def test_a_text_becomes_tasks_once_and_only_when_confirmed(new_user, model, language):
    words, user = WORDS[language], new_user(language)
    page = user.page
    exam = found(
        EXAM,
        title="Midterm",
        type="exam",
        course_id=user.courses["Statistics"],
        date=EXAM_DAY.isoformat(),
        location="room 204",
    )
    model.items, model.delay = [no_course_quiz(), exam], 1.5

    user.read_text()
    expect(page.get_by_text(words["reading"])).to_be_visible()
    expect(user.widget("import-save")).to_be_visible()
    expect(page.get_by_text(QUIZ)).to_be_visible()  # the sentence it came from
    assert user.saved() == []

    # The quiz has no course and the exam no time: neither is guessed.
    user.click("import-save")
    expect(page.get_by_text(words["missing"])).to_be_visible()
    assert user.saved() == []
    user.choose_course(0, "Algorithms")
    user.field(1, "time").get_by_role("spinbutton").first.click()
    page.keyboard.type("0900")
    page.keyboard.press("Tab")
    expect(user.field(1, "item").locator(".tag.warn")).to_have_count(0)
    user.click("import-save")
    expect(page.get_by_text(words["saved"])).to_be_visible()
    first = user.saved()
    assert {(t["title"], t["course"]["name"], t["due_at"]) for t in first} == {
        ("Quiz 1", "Algorithms", f"{QUIZ_DAY}T20:00:00"),
        ("Midterm", "Statistics", f"{EXAM_DAY}T09:00:00"),
    }

    # The same text again: once its course is chosen, the quiz is a known duplicate.
    model.items, model.delay = [no_course_quiz()], 0
    user.read_text()
    expect(user.tick(0)).to_be_checked()
    user.choose_course(0, "Algorithms")
    expect(page.get_by_text(words["exists"])).to_be_visible()
    expect(user.tick(0)).not_to_be_checked()
    expect(user.widget("import-save").get_by_role("button")).to_be_disabled()
    # In the other course it is a new quiz.
    user.choose_course(0, "Statistics")
    expect(page.get_by_text(words["exists"])).to_have_count(0)
    expect(user.tick(0)).to_be_checked()
    user.choose_course(0, "Algorithms")
    expect(user.tick(0)).not_to_be_checked()
    assert user.saved() == first

    # Ticking it is the user's own decision to add it again.
    user.field(0, "anyway").locator("label").click()
    expect(user.widget("import-save")).to_have_text(words["save_one"])
    user.click("import-save")
    expect(page.get_by_text(words["added"])).to_be_visible()
    assert len(user.saved()) == 3


@pytest.mark.parametrize("language", ["en", "he"])
def test_a_date_that_was_not_read_is_pointed_out(new_user, model, language):
    user = new_user(language)
    model.items = [
        no_course_quiz()
        | {"date": None, "time": None, "flags": ["check_date", "check_time"]}
    ]
    user.read_text()
    row = user.field(0, "item")
    for words in {
        "en": ["the text mentions a date", "the text mentions a time"],
        "he": ["בטקסט מופיע תאריך", "בטקסט מופיעה שעה"],
    }[language]:
        expect(row.get_by_text(words)).to_be_visible()
    assert user.saved() == []


def test_a_task_saved_meanwhile_is_not_added_twice(new_user, model):
    user = new_user()
    course = user.courses["Algorithms"]
    model.items = [no_course_quiz() | {"course_id": course}]
    user.read_text()
    expect(user.tick(0)).to_be_checked()
    same = {
        "title": "Quiz 1",
        "type": "online_quiz",
        "course_id": course,
        "due_at": f"{QUIZ_DAY}T20:00:00",
    }
    user.api.post("/tasks", json=same).raise_for_status()

    user.click("import-save")

    expect(user.page.get_by_text("Nothing was saved yet.")).to_be_visible()
    expect(user.tick(0)).not_to_be_checked()
    assert len(user.saved()) == 1


def test_a_quick_click_elsewhere_does_not_lose_the_tick(new_user, model):
    """A click made before the item is redrawn sends the browser's old values."""
    user = new_user()
    course = user.courses["Algorithms"]
    lab = found(EXAM, title="Lab", type="homework", course_id=course)
    model.items = [no_course_quiz(), lab]
    same = {"title": "Quiz 1", "type": "online_quiz", "course_id": course}
    same["due_at"] = f"{QUIZ_DAY}T20:00:00"
    user.api.post("/tasks", json=same).raise_for_status()
    user.read_text()
    user.choose_course(0, "Algorithms")
    expect(user.tick(0)).not_to_be_checked()

    user.choose_course(0, "Statistics")  # no longer a duplicate...
    user.field(1, "on").locator("label").click()  # ...and at once another click

    expect(user.tick(1)).not_to_be_checked()
    expect(user.tick(0)).to_be_checked()


def test_a_double_click_saves_once(new_user, model):
    user = new_user()
    model.items = [no_course_quiz() | {"course_id": user.courses["Algorithms"]}]
    user.read_text()
    user.widget("import-save").get_by_role("button").dblclick()
    expect(user.page.get_by_text("Quiz 1").first).to_be_visible()
    user.page.wait_for_timeout(1500)
    assert len(user.saved()) == 1


# What went wrong, as the stand-in for the AI service reports it, and what the user
# reads about it. Only the last one is about the text.
FAILURES = {
    "no-model": (
        {"failure": "not_configured"},
        {
            "en": "This feature isn't available here yet",
            "he": "האפשרות הזו עדיין לא זמינה",
        },
    ),
    "service-down": (
        {"status": 500},
        {
            "en": "Reading texts isn't working right now",
            "he": "קריאת טקסטים לא פועלת כרגע",
        },
    ),
    "model-down": (
        {"failure": "provider_error"},
        {
            "en": "Reading texts isn't working right now",
            "he": "קריאת טקסטים לא פועלת כרגע",
        },
    ),
    "unclear-text": (
        {"failure": "invalid_output"},
        {"en": "Couldn't find reliable details", "he": "לא הצלחנו למצוא בטקסט הזה"},
    ),
}


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("language", ["en", "he"])
def test_a_failure_says_why_and_keeps_the_text(new_user, model, language, failure):
    user, (problem, words) = new_user(language), FAILURES[failure]
    for name, value in problem.items():
        setattr(model, name, value)
    user.read_text()
    expect(user.page.get_by_text(words[language])).to_be_visible()
    expect(user.widget("import-text").get_by_role("textbox")).to_have_value(TEXT)
    assert user.saved() == []

    model.items, model.status, model.failure = [no_course_quiz()], 200, None
    user.click("import-find")
    expect(user.widget("import-save")).to_be_visible()


def test_a_click_while_the_pdf_is_still_uploading_is_not_lost(new_user, model):
    """The file's name shows before the file has arrived."""
    user = new_user()
    page = user.page

    def slowly(route):
        page.wait_for_timeout(2000)
        route.continue_()

    page.route("**/_stcore/upload_file/**", slowly)
    model.items = [found(PDF_QUOTE, title="Quiz 1", type="homework")]
    user.click("import-open")
    user.widget("import-kind").get_by_text("PDF").click()
    page.locator("input[type=file]").set_input_files(
        ROOT / "backend/tests/files/hebrew_syllabus.pdf"
    )
    expect(page.get_by_text("hebrew_syllabus.pdf")).to_be_visible()
    user.click("import-find")
    expect(user.widget("import-save")).to_be_visible()


@pytest.mark.parametrize("language", ["en", "he"])
def test_a_pdf_on_a_phone(new_user, model, language):
    """A PDF, on a narrow screen: nothing is cut off, and Hebrew starts at the right."""
    user = new_user(language)
    page = user.page
    page.set_viewport_size({"width": 375, "height": 812})
    model.items = [found(PDF_QUOTE, title="Quiz 1 " + "long " * 20, type="homework")]
    user.click("import-open")
    user.widget("import-kind").get_by_text("PDF").click()
    fits(user)
    page.locator("input[type=file]").set_input_files(
        ROOT / "backend/tests/files/hebrew_syllabus.pdf"
    )
    expect(page.get_by_text("hebrew_syllabus.pdf")).to_be_visible()
    user.click("import-find")
    expect(user.widget("import-save")).to_be_visible()
    user.field(0, "item").locator("summary").click()  # the other details
    expect(user.field(0, "title").get_by_role("textbox")).to_be_visible()
    fits(user)
    tick = user.field(0, "on").bounding_box()
    assert (tick["x"] + tick["width"] > 187) if language == "he" else tick["x"] < 187


def fits(user: User) -> None:
    """Nothing in the dialog is wider than it, so there is no sideways scrolling."""
    dialog = user.page.get_by_role("dialog")
    wide = dialog.evaluate(
        """d => { const box = d.getBoundingClientRect();
          return [...d.querySelectorAll('button, input:not([tabindex="-1"]), textarea, p, .tag')]
            .filter(e => { const b = e.getBoundingClientRect();
              return b.width && (b.left < box.left - 1 || b.right > box.right + 1); })
            .map(e => e.outerHTML.slice(0, 120))
            .concat(box.left < 0 || box.right > innerWidth ? ['the dialog'] : []); }"""
    )
    assert wide == []
