"""Exporting to a calendar, in a real browser against the running stack.

Start the backend and the frontend, then, from frontend/:

    uv run pytest e2e/test_calendar.py --base-url http://127.0.0.1:8501 --browser-channel chrome

Everything goes through the page, with a new throwaway account each time.
"""

import re
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest
from playwright.sync_api import Locator, Page, expect

DUE = date.today() + timedelta(days=9)
WORDS = {
    "en": {
        "types": ["Exam", "Homework"],
        "homework": "Homework",
        "one": "Download 1 event",
        "two": "Download 2 events",
        "once": "This is a one-time copy.",
        "none": "Nothing is ticked",
    },
    "he": {
        "types": ["מבחן", "עבודת בית"],
        "homework": "עבודות בית",
        "one": "הורדת אירוע אחד",
        "two": "הורדת 2 אירועים",
        "once": "זה עותק חד-פעמי.",
        "none": "לא סומן כלום",
    },
}


def widget(page: Page, key: str) -> Locator:
    return page.locator(f".st-key-{key}")


def click(page: Page, key: str) -> None:
    widget(page, key).get_by_role("button").click()


def add_task(page: Page, kind: str, title: str) -> None:
    click(page, "add-task")
    widget(page, "add-type").get_by_role("combobox").click()
    page.get_by_role("option", name=kind, exact=True).click()
    form = page.get_by_role("dialog")
    other = "add-location" if kind in ("Exam", "מבחן") else "add-status"
    expect(widget(page, other)).to_be_visible()  # the fields of the chosen type
    form.locator(".st-key-add-title input").fill(title)
    widget(page, "add-course").get_by_role("combobox").click()
    page.get_by_role("option").first.click()
    widget(page, "add-date").get_by_role("spinbutton").first.click()
    page.keyboard.type(f"{DUE:%d%m%Y}")
    page.keyboard.press("Tab")
    click(page, "add-submit")
    expect(form).to_have_count(0)
    expect(page.locator("summary").get_by_text(title)).to_be_visible()


def file_of(page: Page) -> str:
    with page.expect_download() as waiting:
        widget(page, "cal-download").get_by_role("button").click()
    download = waiting.value
    assert download.suggested_filename == "study-planner.ics"
    text = Path(download.path()).read_bytes().decode("utf-8")
    return text.replace("\r\n ", "")  # long lines are folded


@pytest.mark.parametrize("language", ["en", "he"])
def test_exams_and_deadlines_download_as_a_calendar_file(page: Page, language):
    words = WORDS[language]
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    page.goto("/")
    click(page, "go-signup")
    page.locator(".st-key-auth-email input").fill(f"e2e-{uuid.uuid4().hex}@example.com")
    page.locator(".st-key-auth-password input").fill(uuid.uuid4().hex)
    click(page, "auth-submit")
    expect(widget(page, "log-out")).to_be_visible()
    expect(widget(page, "cal-open")).to_have_count(0)  # nothing to export yet
    if language == "he":
        widget(page, "lang-picker").get_by_text("עברית").click()
        expect(widget(page, "log-out")).to_have_text(re.compile("התנתקות"))
    view = {"en": "By course", "he": "לפי קורס"}[language]
    widget(page, "view").get_by_text(view).click()
    click(page, "new-course")
    widget(page, "course-name").locator("input").fill("Algorithms, part 1")
    click(page, "course-submit")
    expect(page.get_by_role("dialog")).to_have_count(0)
    exam, homework = "Final; מבחן סופי", "Exercise 3"
    for kind, title in zip(words["types"], (exam, homework)):
        add_task(page, kind, title)

    click(page, "cal-open")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text(words["once"])).to_be_visible()
    expect(widget(page, "cal-download")).to_have_text(re.compile(words["one"]))
    only_exam = file_of(page)
    assert only_exam.count("BEGIN:VEVENT") == 1
    assert r"SUMMARY:Final\; מבחן סופי (Algorithms\, part 1)" in only_exam
    assert re.search(r"^DTSTART:\d{8}T\d{6}Z\r$", only_exam, re.MULTILINE)

    # The window stays open; homework is added on request.
    widget(page, "cal-homework").locator("label").click()
    expect(widget(page, "cal-download")).to_have_text(re.compile(words["two"]))
    both = file_of(page)
    assert both.count("BEGIN:VEVENT") == 2
    assert "SUMMARY:Exercise 3" in both

    for kind in ("exam", "homework"):
        widget(page, f"cal-{kind}").locator("label").click()
    expect(widget(page, "cal-download")).to_have_text(re.compile(words["none"]))
    expect(widget(page, "cal-download").get_by_role("button")).to_be_disabled()

    # On a phone nothing is wider than the window, with the steps open too.
    widget(page, "cal-exam").locator("label").click()
    page.set_viewport_size({"width": 375, "height": 812})
    dialog.locator("summary").click()
    expect(dialog.get_by_text("Outlook")).to_be_visible()
    box = dialog.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= 375
    assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
