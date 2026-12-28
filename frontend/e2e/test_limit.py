"""The model's usage limit in a real browser: reached, and gone again.

Frontend, backend and AI service are the real ones. Only the provider is not: a small
server here answers in place of Groq, so no request leaves this computer. From frontend/:

    uv run pytest e2e/test_limit.py --browser-channel chrome
"""

import json

import httpx
import pytest
from playwright.sync_api import Page, expect
from private_stack import private_stack
from test_change import TEXTS, User

IMPORT = "Exercise 9 is due on 10.1.2030 at 18:00"
WORDS = {
    "en": {
        "limit": "The AI usage limit has been reached for now",
        "later": "You can try again later",
        "plan": "so the planning rules made it",
        "why": "because the AI usage limit has been reached",
        "ready": "Your study plan is ready.",
        "by_model": "The AI model arranged this week",
        "tasks": "Tasks and exams",
        "plan_page": "Weekly study plan",
    },
    "he": {
        "limit": "הגענו למגבלת השימוש ב-AI",
        "later": "אפשר לנסות שוב מאוחר יותר",
        "plan": "ולכן היא חושבה לפי כללי התכנון",
        "why": "כי הגענו למגבלת השימוש ב-AI",
        "ready": "תוכנית הלימוד מוכנה.",
        "by_model": "מודל ה-AI סידר את השבוע",
        "tasks": "מטלות ומבחנים",
        "plan_page": "תוכנית לימוד שבועית",
    },
}


class Groq:
    """Answers POST /chat/completions as Groq does, for each kind of question."""

    limited = False
    asked = 0

    def answer(self, sent: dict) -> tuple:
        self.asked += 1
        if self.limited:
            error = {"message": "Rate limit reached", "code": "rate_limit_exceeded"}
            return 429, {"error": error}, {"Retry-After": "20"}
        tools = {tool["function"]["name"] for tool in sent["tools"]}
        last = sent["messages"][-1]
        if "week_overview" in tools and last["role"] != "tool":
            return 200, self.call("week_overview", {})
        if "week_overview" in tools:
            days = [
                {"date": day["date"], "blocks": day["suggested"]}
                for day in json.loads(last["content"])["days"]
            ]
            return 200, self.call("final_result", {"days": days})
        if IMPORT in last["content"]:
            item = {"quote": IMPORT, "title": "Exercise 9", "type": "homework"}
            item["date"] = {"kind": "calendar", "day": 10, "month": 1, "year": 2030}
            return 200, self.call("final_result", {"items": [item | {"time": "18:00"}]})
        quote = next(
            texts[0] for texts in TEXTS.values() if texts[0] in last["content"]
        )
        change = {"quote": quote, "kind": "block"}
        change["first"] = {"kind": "in_days", "days": 1}
        answer = {"changes": [change], "not_covered": False}
        return 200, self.call("final_result", answer)

    def call(self, name: str, arguments: dict) -> dict:
        function = {"name": name, "arguments": json.dumps(arguments)}
        call = {"id": f"call_{self.asked}", "type": "function", "function": function}
        message = {"role": "assistant", "content": None, "tool_calls": [call]}
        choice = {"index": 0, "finish_reason": "tool_calls", "message": message}
        usage = {"prompt_tokens": 90, "completion_tokens": 10, "total_tokens": 100}
        body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m"}
        return body | {"choices": [choice], "usage": usage}


GROQ = Groq()


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    answers = {"/openai/v1/chat/completions": GROQ.answer}
    folder = tmp_path_factory.mktemp("stack")
    with private_stack(folder, answers, groq=True) as addresses:
        yield addresses


@pytest.mark.parametrize(
    ("language", "width"),
    [("en", 1280), ("he", 1280), ("en", 390), ("he", 390)],
)
def test_the_limit_is_said_nothing_is_lost_and_it_recovers(
    page: Page, stack, language, width, tmp_path
):
    words, text = WORDS[language], TEXTS[language][0]
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    site, api = stack
    GROQ.limited = False
    with httpx.Client(base_url=api, timeout=20) as client:
        user = User(page, site, client, language)
        page.set_viewport_size({"width": width, "height": 900})
        dialog = page.get_by_role("dialog")
        plan, tasks = user.plan(), client.get("/tasks").json()
        assert plan["source"] == "model"

        def close() -> None:
            dialog.get_by_role("button").first.press("Escape")
            expect(dialog).to_have_count(0)

        def go(name: str) -> None:
            user.widget("page").get_by_text(words[name], exact=True).click()

        def open_details() -> None:
            expect(user.widget("change-open")).to_be_visible()  # the page is drawn
            # After a new plan it stays open, unless its label (the time) changed, and
            # the page is redrawn in between: so look again after every click.
            for _ in range(5):
                page.wait_for_timeout(800)
                if user.widget("plan-again").is_visible():
                    return
                page.locator("details").last.locator("summary").click()
            pytest.fail("the plan's details do not open")

        GROQ.limited, GROQ.asked = True, 0

        # A change: the words stay, and neither the free time nor the plan changes.
        user.describe(text)
        expect(dialog.get_by_text(words["limit"])).to_be_visible()
        expect(dialog.get_by_text(words["later"])).to_be_visible()
        expect(user.widget("change-text").get_by_role("textbox")).to_have_value(text)
        page.screenshot(path=tmp_path / "change.png")
        assert GROQ.asked == 1
        close()

        # An import: the text stays, and nothing is saved.
        go("tasks")
        user.click("import-open")
        box = user.widget("import-text").get_by_role("textbox")
        box.fill(IMPORT)
        box.press("Control+Enter")
        user.click("import-find")
        expect(dialog.get_by_text(words["limit"])).to_be_visible()
        expect(box).to_have_value(IMPORT)
        page.screenshot(path=tmp_path / "import.png")
        assert GROQ.asked == 2
        assert client.get("/tasks").json() == tasks
        assert (user.saved(), user.plan()) == (user.limits, plan)

        # Once the limit is gone, the same text works without typing it again.
        GROQ.limited = False
        user.click("import-find")
        expect(user.widget("import-save")).to_be_visible()
        close()
        assert client.get("/tasks").json() == tasks

        # A new plan is still made, and says who made it.
        GROQ.limited, GROQ.asked = True, 0
        go("plan_page")
        open_details()
        user.click("plan-again")
        expect(page.get_by_text(words["plan"])).to_be_visible()
        open_details()
        expect(page.get_by_text(words["why"])).to_be_visible()
        page.screenshot(path=tmp_path / "plan.png", full_page=True)
        assert GROQ.asked == 1
        by_rules = user.plan()
        assert by_rules["fallback_reason"] == "limit_reached"
        assert by_rules["all_fit"] is True
        assert client.get("/tasks").json() == tasks

        GROQ.limited = False
        user.click("plan-again")
        expect(page.get_by_text(words["ready"], exact=True)).to_be_visible()
        assert user.plan()["source"] == "model"
        user.describe(text)
        expect(user.widget("change-save")).to_be_visible()
        assert user.saved() == user.limits
