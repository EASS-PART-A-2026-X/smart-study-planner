"""A course that is missing is added inside the task window, in a real browser.

What is typed in the window's form is only in the browser until it is sent, so only a
browser can show that it stays. The stack is started here (see private_stack.py), so
nothing has to be running. From frontend/:

    uv run pytest e2e/test_course.py --browser-channel chrome
"""

import re

import httpx
import pytest
from playwright.sync_api import Page, expect
from private_stack import private_stack
from test_phone import PROBLEMS, click, widget

WORDS = {
    "en": {"new": "Add a new course", "taken": "already exists", "type": "Homework"},
    "he": {"new": "הוספת קורס חדש", "taken": "כבר קיים קורס", "type": "עבודת בית"},
}


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    with private_stack(tmp_path_factory.mktemp("stack"), {}) as urls:
        yield urls


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("language", ["en", "he"])
def test_a_course_is_added_without_losing_the_draft(
    page: Page, stack, language, width, tmp_path
):
    words, (site, address) = WORDS[language], stack
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    account = {"email": f"e2e-{language}-{width}@example.com"}
    account["password"] = "made-up-password"
    with httpx.Client(base_url=address, timeout=20) as api:
        api.post("/auth/signup", json=account).raise_for_status()
        token = api.post("/auth/login", json=account).json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        api.patch("/auth/me", json={"language": language}).raise_for_status()

        def saved(what: str) -> list[dict]:
            return api.get(f"/{what}").json()

        page.set_viewport_size({"width": width, "height": 844})
        page.goto(site)
        click(page, "go-login")
        page.locator(".st-key-auth-email input").fill(account["email"])
        page.locator(".st-key-auth-password input").fill(account["password"])
        click(page, "auth-submit")

        form = page.get_by_role("dialog")
        title = widget(page, "add-title").locator("input")
        notes = widget(page, "add-notes").locator("textarea")
        name = widget(page, "course-new-name").locator("input")
        day = widget(page, "add-date").get_by_role("spinbutton")
        hour = widget(page, "add-homework-time").get_by_role("spinbutton")

        def draft_stays(chosen: str | None) -> None:
            page.wait_for_timeout(500)
            expect(title).to_have_value("Exercise 4")
            expect(notes).to_have_value("Only the first part")
            expect(widget(page, "add-hours").locator("input")).to_have_value("3.50")
            link = widget(page, "add-link").locator("input")
            expect(link).to_have_value("https://example.com/4")
            assert [part.inner_text() for part in day.all()] == ["10", "01", "2030"]
            assert [part.inner_text() for part in hour.all()] == ["18", "30"]
            if chosen:
                box = widget(page, "add-course").get_by_role("combobox")
                expect(box).to_have_value(chosen)
            if width < 500:  # nothing cut, and room for a finger
                assert page.evaluate(PROBLEMS) == []

        def fill() -> None:
            widget(page, "add-type").get_by_role("combobox").click()
            page.get_by_role("option", name=words["type"], exact=True).click()
            expect(widget(page, "add-status")).to_be_visible()
            title.fill("Exercise 4")
            day.first.click()
            page.keyboard.type("10012030")
            page.keyboard.press("Tab")
            hour.first.click()
            page.keyboard.type("1830")
            page.keyboard.press("Tab")
            widget(page, "add-hours").locator("input").fill("3.5")
            widget(page, "add-link").locator("input").fill("https://example.com/4")
            notes.fill("Only the first part")

        # Without any course, its name is asked for right away.
        click(page, "add-task")
        expect(name).to_be_visible()
        expect(widget(page, "add-course")).to_have_count(0)
        fill()
        name.fill("Algorithms")
        page.screenshot(path=tmp_path / "none.png")
        click(page, "course-new-submit")
        expect(name).to_have_count(0)
        draft_stays("Algorithms")

        # A name that is taken, then giving up: the first course is still chosen.
        new = widget(page, "course-new").get_by_role("button")
        expect(new).to_contain_text(words["new"])
        new.click()
        name.fill("ALGORITHMS")
        name.press("Enter")
        expect(form.get_by_text(words["taken"])).to_be_visible()
        page.screenshot(path=tmp_path / "taken.png")
        draft_stays("Algorithms")
        click(page, "course-new-cancel")
        expect(name).to_have_count(0)
        draft_stays("Algorithms")
        assert len(saved("courses")) == 1

        # A course that was added elsewhere since is refused too, but can now be chosen.
        api.post("/courses", json={"name": "Chemistry"}).raise_for_status()
        new.click()
        name.fill("Chemistry")
        click(page, "course-new-submit")
        expect(form.get_by_text(words["taken"])).to_be_visible()
        click(page, "course-new-cancel")
        expect(name).to_have_count(0)
        box = widget(page, "add-course").get_by_role("combobox")
        box.scroll_into_view_if_needed()
        page.wait_for_timeout(300)  # the end of scrolling would close an open list
        box.press("ArrowDown")
        page.get_by_role("option", name="Chemistry", exact=True).click()
        draft_stays("Chemistry")

        # Another name is added and chosen, and still there is no task.
        new.click()
        page.screenshot(path=tmp_path / "open.png")
        name.fill("Biology")
        click(page, "course-new-submit")
        expect(name).to_have_count(0)
        draft_stays("Biology")
        page.screenshot(path=tmp_path / "added.png")
        assert saved("tasks") == []

        click(page, "add-submit")
        expect(form).to_have_count(0)
        [task] = saved("tasks")
        assert task["title"] == "Exercise 4"
        assert task["course"]["name"] == "Biology"
        assert task["due_at"] == "2030-01-10T18:30:00"
        assert task["estimated_hours"] == 3.5
        assert task["link"] == "https://example.com/4"
        assert task["notes"] == "Only the first part"
        expect(
            page.locator("summary").filter(has_text=re.compile("Exercise 4"))
        ).to_be_visible()
