"""Changing the free study time in words, in a real browser against a real backend.

The stack is started here (see private_stack.py), so nothing has to be running.
From frontend/:

    uv run pytest e2e/test_change.py --browser-channel chrome
"""

import time
import uuid
from datetime import date, timedelta

import httpx
import pytest
from playwright.sync_api import Locator, Page, expect
from private_stack import private_stack

TODAY = date.today()
DAYS = [TODAY + timedelta(days=n) for n in range(8)]
WEEK = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TEXTS = {
    "en": ("I'm sick tomorrow", "from now on 4 hours on Mondays"),
    "he": ("אני חולה מחר", "מעכשיו יש לי 4 שעות בימי שני"),
}
WORDS = {
    "en": {
        "reading": "Reading your text",
        "hours": "Every Monday: 4 hours instead of 2 hours",
        "saved": "Your study plan has not changed yet.",
        "failed": "Nothing was changed.",
    },
    "he": {
        "reading": "קוראים את הטקסט",
        "hours": "בכל יום שני: 4 שעות במקום שעתיים",
        "saved": "תוכנית הלימוד עוד לא השתנתה.",
        "failed": "שום דבר לא השתנה.",
    },
}


class Model:
    """What the AI service answers in these tests."""

    def reset(self) -> None:
        self.changes, self.not_covered, self.status, self.delay = [], False, 200, 0.0
        self.failure = None

    def change(self, sent: dict) -> tuple[int, dict]:
        time.sleep(self.delay)
        answer = {"changes": self.changes, "not_covered": self.not_covered}
        return self.status, answer | {"failure_reason": self.failure}

    def plan(self, sent: dict) -> tuple[int, dict]:
        """A valid week: all free hours for the one task there is."""
        [task], limits = sent["tasks"], sent["constraints"]
        start, days = date.fromisoformat(sent["start_date"]), []
        for day in (start + timedelta(days=n) for n in range(7)):
            free = limits["weekly_hours"][WEEK[day.weekday()]]
            if day.isoformat() in limits["blocked_dates"]:
                free = 0
            blocks = [{"task_id": task["id"], "hours": free}] if free else []
            days.append(
                {
                    "date": day.isoformat(),
                    "free_hours": free,
                    "planned_hours": free,
                    "blocks": blocks,
                }
            )
        total = sum(day["free_hours"] for day in days)
        assessed = {
            "task_id": task["id"],
            "assessment": "on_track",
            "needed_hours": total,
            "free_hours_before_due": total,
            "slack_hours": 0,
            "planned_hours": total,
            "planned_hours_this_week": total,
            "missing_hours": 0,
        }
        return 200, {
            "start_date": start.isoformat(),
            "horizon_end": (start + timedelta(days=55)).isoformat(),
            "source": "model",
            "fallback_reason": None,
            "all_fit": True,
            "days": days,
            "tasks": [assessed],
        }


MODEL = Model()


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    answers = {"/suggest-change": MODEL.change, "/plan": MODEL.plan}
    with private_stack(tmp_path_factory.mktemp("stack"), answers) as addresses:
        yield addresses


@pytest.fixture(autouse=True)
def model():
    MODEL.reset()
    return MODEL


def sick(quote: str = TEXTS["en"][0], **fields) -> dict:
    return {
        "quote": quote,
        "kind": "block",
        "dates": [DAYS[1].isoformat()],
        "weekday": None,
        "hours": None,
        "flags": ["relative_date"],
    } | fields


def mondays(quote: str = TEXTS["en"][1]) -> dict:
    fields = {"kind": "weekly_hours", "dates": [], "weekday": "monday", "hours": 4}
    return sick(quote, **fields, flags=[])


class User:
    """An account with 2 free hours a day and a plan, on the weekly plan's screen."""

    def __init__(self, page: Page, site: str, api: httpx.Client, language: str) -> None:
        self.page, self.api = page, api
        account = {"email": f"e2e-{uuid.uuid4().hex}@example.com"}
        account["password"] = uuid.uuid4().hex
        api.post("/auth/signup", json=account).raise_for_status()
        token = api.post("/auth/login", json=account).json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        api.patch("/auth/me", json={"language": language}).raise_for_status()
        course = api.post("/courses", json={"name": "Statistics"}).json()["id"]
        task = {"title": "Project", "type": "project", "course_id": course}
        task |= {"due_at": f"{TODAY + timedelta(days=20)}T23:59", "estimated_hours": 14}
        api.post("/tasks", json=task).raise_for_status()
        self.limits = {
            "weekly_hours": dict.fromkeys(WEEK, 2),
            "blocked_dates": [],
            "note": "Keep Thursday light",
        }
        api.put("/constraints", json=self.limits).raise_for_status()
        api.post("/plan").raise_for_status()
        page.goto(site)
        self.click("go-login")
        page.locator(".st-key-auth-email input").fill(account["email"])
        page.locator(".st-key-auth-password input").fill(account["password"])
        self.click("auth-submit")
        plan = {"en": "Weekly study plan", "he": "תוכנית לימוד שבועית"}[language]
        self.widget("page").get_by_text(plan).click()
        expect(self.widget("change-open")).to_be_visible()

    def widget(self, key: str) -> Locator:
        return self.page.locator(f".st-key-{key}")

    def click(self, key: str) -> None:
        self.widget(key).get_by_role("button").click()

    def item(self, n: int) -> Locator:
        return self.page.locator(f"[class*='st-key-change-'][class*='-{n}-item']")

    def saved(self) -> dict:
        body = self.api.get("/constraints").json()
        return {key: body[key] for key in self.limits}

    def plan(self) -> dict:
        return self.api.get("/plan").json()

    def describe(self, text: str) -> None:
        self.click("change-open")
        self.widget("change-text").get_by_role("textbox").fill(text)
        self.click("change-find")


@pytest.fixture
def new_user(page: Page, stack):
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    site, api = stack
    with httpx.Client(base_url=api, timeout=20) as client:
        yield lambda language="en": User(page, site, client, language)


@pytest.mark.parametrize("language", ["en", "he"])
def test_a_change_is_saved_only_when_confirmed_and_the_plan_stays(
    new_user, model, language
):
    words, user = WORDS[language], new_user(language)
    page, plan = user.page, user.plan()
    first, second = TEXTS[language]
    model.changes, model.delay = [sick(first), mondays(second)], 1.5

    user.describe(f"{first}, {second}")
    expect(page.get_by_text(words["reading"])).to_be_visible()
    expect(user.item(1)).to_contain_text(words["hours"])
    expect(user.item(0)).to_contain_text(first)  # the user's own words
    expect(page.get_by_role("dialog")).not_to_contain_text("**")
    assert user.saved() == user.limits

    user.click("change-save")
    expect(page.get_by_text(words["saved"])).to_be_visible()
    assert user.saved() == user.limits | {
        "weekly_hours": user.limits["weekly_hours"] | {"monday": 4},
        "blocked_dates": [DAYS[1].isoformat()],
    }
    # The same plan, now marked as out of date, until the user asks for a new one.
    assert user.plan() == plan | {"outdated": True}
    user.click("build-plan")
    expect(user.widget("plan-outdated")).to_have_count(0)
    assert user.plan()["days"][1]["free_hours"] == 0


def test_a_change_can_be_left_out_and_another_corrected(new_user, model):
    user = new_user()
    model.changes = [sick(), mondays()]
    user.describe(", ".join(TEXTS["en"]))

    user.item(0).get_by_test_id("stCheckbox").locator("label").click()
    user.item(1).locator("summary").click()
    hours = user.item(1).get_by_role("spinbutton")
    hours.fill("3.5")
    hours.press("Tab")
    expect(user.item(1)).to_contain_text("3.5 hours instead of 2 hours")
    user.click("change-save")

    expect(user.page.get_by_text("Saved your free study time.")).to_be_visible()
    hours = user.limits["weekly_hours"] | {"monday": 3.5}
    assert user.saved() == user.limits | {"weekly_hours": hours}


def test_closing_the_window_saves_nothing(new_user, model):
    user = new_user()
    model.changes = [sick()]
    user.describe(TEXTS["en"][0])
    expect(user.widget("change-save")).to_be_visible()

    user.page.get_by_role("dialog").get_by_role("button", name="Close").click()

    expect(user.page.get_by_role("dialog")).to_have_count(0)
    assert user.saved() == user.limits
    assert user.plan()["outdated"] is False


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
        {"en": "Couldn't understand this text", "he": "לא הצלחנו להבין את הטקסט"},
    ),
}


@pytest.mark.parametrize("failure", FAILURES)
@pytest.mark.parametrize("language", ["en", "he"])
def test_a_failure_says_why_and_keeps_the_text(new_user, model, language, failure):
    user, text = new_user(language), TEXTS[language][0]
    plan, (problem, words) = user.plan(), FAILURES[failure]
    vars(model).update(problem)
    user.describe(text)
    expect(user.page.get_by_text(words[language])).to_be_visible()
    box = user.widget("change-text").get_by_role("textbox")
    expect(box).to_have_value(text)
    assert (user.saved(), user.plan()) == (user.limits, plan)

    model.reset()
    model.changes = [sick(text)]
    user.click("change-find")
    expect(user.item(0)).to_contain_text(text)


def test_what_was_not_understood_is_said(new_user, model):
    user = new_user()
    model.not_covered = True
    user.describe("Only one hour this Monday")
    expect(user.page.get_by_text("This cannot be done from a text.")).to_be_visible()

    model.changes = [sick()]
    box = user.widget("change-text").get_by_role("textbox")
    box.fill("I'm sick tomorrow and have one hour on this Monday")
    user.click("change-find")
    expect(user.page.get_by_text("Only part of your text")).to_be_visible()
    expect(user.item(0)).to_be_visible()


@pytest.mark.parametrize("language", ["en", "he"])
def test_on_a_phone_nothing_is_cut_off(new_user, model, language):
    user = new_user(language)
    page = user.page
    page.set_viewport_size({"width": 375, "height": 812})
    first, second = TEXTS[language]
    week = [day.isoformat() for day in DAYS[1:]]
    model.changes, model.not_covered = [sick(first, dates=week), mondays(second)], True
    user.describe(f"{first}, {second}")
    expect(user.item(1)).to_be_visible()
    user.item(0).locator("summary").click()
    expect(user.widget("change-1-0-change_first")).to_be_visible()

    assert too_wide(page) == []
    tick = user.item(0).get_by_role("checkbox").locator("xpath=..").bounding_box()
    middle = 375 / 2
    assert (
        (tick["x"] + tick["width"] > middle)
        if language == "he"
        else (tick["x"] < middle)
    )


def too_wide(page: Page) -> list[str]:
    """What sticks out of the dialog or the dialog out of the screen."""
    return page.get_by_role("dialog").evaluate(
        """d => { const box = d.getBoundingClientRect();
          return [...d.querySelectorAll('button, input:not([tabindex="-1"]), textarea, p')]
            .filter(e => { const b = e.getBoundingClientRect();
              return b.width && (b.left < box.left - 1 || b.right > box.right + 1); })
            .map(e => e.outerHTML.slice(0, 120))
            .concat(box.left < 0 || box.right > innerWidth ? ['the dialog'] : []); }"""
    )
