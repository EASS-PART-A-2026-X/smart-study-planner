"""Search and filters in a real browser. Starts its own stack (see private_stack.py).

From frontend/:

    uv run pytest e2e/test_finding.py --browser-channel chrome
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest
from playwright.sync_api import Locator, Page, expect
from private_stack import private_stack

ENGLISH, HEBREW = ("Algorithms", "exam"), ("אוטומטים", "homework")
WORDS = {
    "en": ("Showing 1 of 2", "No task or exam matches."),
    "he": ("מוצגות 1 מתוך 2", "לא נמצאו מטלות או מבחנים מתאימים."),
}


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    with private_stack(tmp_path_factory.mktemp("stack"), {}) as urls:
        yield urls


def widget(page: Page, key: str) -> Locator:
    return page.locator(f".st-key-{key}")


def log_in(page: Page, stack: tuple[str, str], language: str) -> dict:
    """A new account with one exam and one homework, in two courses."""
    site, address = stack
    account = {"email": f"{uuid.uuid4().hex}@example.com", "password": uuid.uuid4().hex}
    with httpx.Client(base_url=address, timeout=30) as api:
        api.post("/auth/signup", json=account).raise_for_status()
        token = api.post("/auth/login", json=account).json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        api.patch("/auth/me", json={"language": language}).raise_for_status()
        due = f"{date.today() + timedelta(days=5)}T20:00"
        for title, (name, kind) in {"Final": ENGLISH, "תרגיל 3": HEBREW}.items():
            course = api.post("/courses", json={"name": name}).json()["id"]
            body = {"title": title, "type": kind, "course_id": course, "due_at": due}
            api.post("/tasks", json=body).raise_for_status()
    page.goto(site)
    fill_in(page, account)
    return account


def fill_in(page: Page, account: dict) -> None:
    widget(page, "go-login").get_by_role("button").click()
    for field, value in account.items():
        page.locator(f".st-key-auth-{field} input").fill(value)
    widget(page, "auth-submit").get_by_role("button").click()
    expect(widget(page, "add-task")).to_be_visible()


@pytest.mark.parametrize("language", ["en", "he"])
@pytest.mark.parametrize("width", [390, 1280])
def test_search_filter_and_back(page: Page, stack, width: int, language: str):
    one, none = WORDS[language]
    page.set_viewport_size({"width": width, "height": 860})
    log_in(page, stack, language)
    rows = page.locator("[class*='-row-'] summary")
    expect(rows).to_have_count(2)
    field = widget(page, "find-text").locator("input")

    for text, found in (("algo", "Final"), ("אוטומטים", "תרגיל 3")):
        field.fill(text)
        field.press("Enter")
        expect(widget(page, "found")).to_contain_text(one)
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text(found)

    # The filter narrows what the search found, down to nothing.
    widget(page, "find").get_by_test_id("stPopoverButton").click()
    page.locator("[class*=st-key-find-types] button").first.click()  # exams
    expect(widget(page, "found")).to_contain_text(none)
    expect(rows).to_have_count(0)
    page.keyboard.press("Escape")
    widget(page, "find-clear").get_by_role("button").click()
    expect(rows).to_have_count(2)
    expect(field).to_have_value("")
    # The cleared filter does not come back with the next action.
    rows.first.click()
    widget(page, "view").get_by_role("radio").nth(0 if language == "en" else 1).click()
    expect(widget(page, "new-course")).to_be_visible()
    expect(rows).to_have_count(2)
    # One line for search, filters and export on a wide screen, the buttons above it.
    if width > 640:
        middles = []
        for key in ("find-text", "filters", "cal-open"):
            box = widget(page, key).bounding_box()
            middles.append(box["y"] + box["height"] / 2)
        assert max(middles) - min(middles) < 12
        assert widget(page, "add-task").bounding_box()["y"] + 40 < min(middles)


def log_out(page: Page) -> None:
    widget(page, "log-out").get_by_role("button").click()
    expect(widget(page, "go-login")).to_be_visible()


def test_the_view_and_filters_return_only_to_their_user(page: Page, stack):
    page.set_viewport_size({"width": 1280, "height": 860})
    rows = page.locator("[class*='-row-'] summary")
    first = log_in(page, stack, "en")
    widget(page, "view").get_by_text("By course").click()
    expect(widget(page, "new-course")).to_be_visible()
    widget(page, "find").get_by_test_id("stPopoverButton").click()
    page.locator("[class*=st-key-find-courses] button").first.click()  # Algorithms
    expect(widget(page, "found")).to_contain_text("Showing 1 of 2")
    page.keyboard.press("Escape")
    field = widget(page, "find-text").locator("input")
    field.fill("private words")
    field.press("Enter")
    expect(rows).to_have_count(0)

    def is_back() -> None:
        expect(rows).to_have_count(1)
        expect(rows).to_contain_text("Final")
        chosen = widget(page, "view").get_by_role("radio", checked=True)
        expect(chosen).to_have_text("By course")
        expect(field).to_have_value("")

    page.reload()
    is_back()
    # Nothing in the browser says what was chosen, or what was searched for.
    stored = page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")
    assert not [w for w in ("private", "course", "Algorithms", "types") if w in stored]
    assert {c["name"] for c in page.context.cookies()} <= {
        "planner_session",
        "_streamlit_xsrf",
    }

    # Someone else on the same browser starts from the beginning.
    log_out(page)
    log_in(page, stack, "en")
    expect(rows).to_have_count(2)
    expect(widget(page, "found")).to_have_count(0)
    log_out(page)
    fill_in(page, first)
    is_back()
