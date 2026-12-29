"""The phone layout, in a real browser: nothing cut, room for a finger, every feature.

The stack is started here (see private_stack.py), so nothing has to be running.
From frontend/:

    uv run pytest e2e/test_phone.py --browser-channel chrome
"""

import uuid
from datetime import date, timedelta

import httpx
import pytest
from playwright.sync_api import Locator, Page, expect
from private_stack import private_stack
from test_change import Model

SIZES = {360: 780, 390: 844, 430: 932}
LONG = "Linear Algebra for Computer Science Students"
# What sticks out of the screen, or is too small to touch (44 px). Words kept only
# for screen readers are 1 px wide and are left out.
PROBLEMS = """() => {
  const found = [];
  const menu = document.querySelector('[data-testid=stPopoverBody]');
  if (menu && menu.scrollWidth > menu.clientWidth) found.push('menu scrolls sideways');
  const page = document.querySelector('[data-testid=stMain]');
  if (page.scrollWidth > page.clientWidth) found.push('scrolls sideways');
  const parts = ['stMain', 'stPopoverBody'].map(id => `[data-testid=${id}] *`);
  for (const e of document.querySelectorAll([...parts, '[role=dialog] *'].join())) {
    const box = e.getBoundingClientRect();
    const words = e.closest('[data-testid=stMarkdownContainer]');
    if (box.width < 2 || box.height < 2 || !e.checkVisibility() || words?.clientWidth <= 1) continue;
    const name = (e.getAttribute('aria-label') || e.textContent).slice(0, 40);
    if (box.left < -1 || box.right > innerWidth + 1) found.push('off screen: ' + name);
    if (e.matches('p') && e.scrollWidth > e.clientWidth + 2) found.push('cut: ' + name);
    if (e.matches('.stButton button, [data-testid=stPopoverButton], summary, '
                  + '[data-variant=segmented_control], [data-variant=pills]')
        && (box.width < 43.5 || box.height < 43.5)) found.push('small: ' + name);
  }
  return [...new Set(found)];
}"""


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    model = Model()
    model.reset()
    with private_stack(tmp_path_factory.mktemp("stack"), {"/plan": model.plan}) as urls:
        yield urls


def widget(page: Page, key: str) -> Locator:
    return page.locator(f".st-key-{key}")


def click(page: Page, key: str) -> None:
    widget(page, key).get_by_role("button").click()


def log_in(page: Page, stack: tuple[str, str], width: int, language: str) -> int:
    """A long email, long names, a plan, an exam and a late task. Returns a task's id."""
    site, address = stack
    account = {"email": f"{uuid.uuid4().hex}@students.university.example.com"}
    account["password"] = uuid.uuid4().hex
    with httpx.Client(base_url=address, timeout=30) as api:
        api.post("/auth/signup", json=account).raise_for_status()
        token = api.post("/auth/login", json=account).json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        api.patch("/auth/me", json={"language": language}).raise_for_status()
        course = api.post("/courses", json={"name": LONG}).json()["id"]
        hours = dict.fromkeys(
            ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday"), 2
        )
        limits = {"weekly_hours": hours | {"saturday": 2}, "blocked_dates": []}
        api.put("/constraints", json=limits | {"note": ""}).raise_for_status()

        def add(title: str, kind: str, days: int) -> int:
            due = f"{date.today() + timedelta(days=days)}T20:00"
            body = {"title": title, "type": kind, "course_id": course, "due_at": due}
            answer = api.post("/tasks", json=body | {"estimated_hours": 14})
            return answer.raise_for_status().json()["id"]

        task = add("Exercise 5: dynamic programming", "homework", 9)
        api.post("/plan").raise_for_status()
        add("Midterm exam", "exam", 12)
        add("Late essay", "submission", -2)
    page.set_viewport_size({"width": width, "height": SIZES[width]})
    page.goto(site)
    click(page, "go-login")
    page.locator(".st-key-auth-email input").fill(account["email"])
    page.locator(".st-key-auth-password input").fill(account["password"])
    click(page, "auth-submit")
    expect(widget(page, "add-task")).to_be_visible()
    return task


def looks_right(page: Page) -> None:
    page.wait_for_timeout(400)  # a window slides in
    assert page.evaluate(PROBLEMS) == []


@pytest.mark.parametrize("language", ["en", "he"])
@pytest.mark.parametrize("width", SIZES)
def test_every_screen_fits(page: Page, stack, width: int, language: str):
    task = log_in(page, stack, width, language)
    looks_right(page)
    # The first task starts on the first screen.
    assert page.locator("[class*='-row-']").first.bounding_box()["y"] < 550
    for key in ("add-task", "import-open", "cal-open"):
        click(page, key)
        expect(page.get_by_role("dialog")).to_be_visible()
        looks_right(page)
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
    filters = widget(page, "find").get_by_test_id("stPopoverButton")
    filters.click()
    pills = page.locator("[class*=st-key-find-types] button")
    pills.first.click()
    expect(widget(page, "found")).to_be_visible()
    expect(pills.last).to_be_visible()  # stays open for another choice
    assert pills.last.bounding_box()["height"] >= 43.5
    looks_right(page)
    page.keyboard.press("Escape")
    expect(pills).to_have_count(0)
    looks_right(page)
    click(page, "find-clear")
    expect(widget(page, "found")).to_have_count(0)
    page.locator(f"[class*='-row-{task}'] summary").click()
    expect(widget(page, f"edit-{task}")).to_be_visible()
    looks_right(page)
    click(page, f"start-{task}")
    expect(widget(page, "timer-stop")).to_be_visible()
    looks_right(page)
    # In Hebrew both switches list their options in reverse.
    first, second = (0, 1) if language == "en" else (1, 0)
    widget(page, "view").get_by_role("radio").nth(first).click()
    expect(widget(page, "new-course")).to_be_visible()
    looks_right(page)
    widget(page, "page").get_by_role("radio").nth(second).click()
    expect(page.locator(".plan-day")).to_have_count(7)
    looks_right(page)
    # One day under another.
    assert len({d.bounding_box()["x"] for d in page.locator(".plan-day").all()}) == 1
    for key in ("edit-hours", "change-open"):
        click(page, key)
        expect(page.get_by_role("dialog")).to_be_visible()
        looks_right(page)
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)


def test_a_phone_user_can_do_everything(page: Page, stack):
    task = log_in(page, stack, 390, "en")
    # Buttons without visible words still have a name.
    for name in ("Add a task or exam", "Account", "Start timer", "Add study time"):
        expect(page.get_by_role("button", name=name).first).to_be_visible()
    click(page, f"done-{task}")
    expect(widget(page, f"done-{task}")).to_have_count(0)
    click(page, "finished-all")
    click(page, f"undo-{task}")
    expect(widget(page, f"done-{task}")).to_be_visible()
    page.locator(f"[class*='-row-{task}'] summary").click()
    click(page, f"edit-{task}")
    title = page.get_by_role("dialog").get_by_role("textbox").first
    title.fill("Exercise 6")
    page.get_by_role("dialog").get_by_role("button", name="Save", exact=False).click()
    expect(page.locator(f"[class*='-row-{task}'] summary")).to_contain_text(
        "Exercise 6"
    )
    # One tap switches to the other language, one more comes back.
    language = widget(page, "lang-picker").get_by_role("radio")
    language.filter(visible=True).click()
    expect(widget(page, "import-open")).to_contain_text("ייבוא מטקסט")
    language.filter(visible=True).click()
    expect(widget(page, "import-open")).to_contain_text("Import from text")
    # The email and Log out are behind the account button.
    expect(widget(page, "log-out")).to_be_hidden()
    page.get_by_role("button", name="Account", exact=True).click()
    expect(page.get_by_text("@students.university.example.com").last).to_be_visible()
    looks_right(page)
    click(page, "menu-log-out")
    expect(widget(page, "go-login")).to_be_visible()


def test_a_wide_screen_keeps_its_own_layout(page: Page, stack):
    log_in(page, stack, 390, "en")
    page.set_viewport_size({"width": 1280, "height": 680})
    expect(widget(page, "log-out")).to_be_visible()
    expect(widget(page, "account-menu")).to_be_hidden()
    expect(widget(page, "lang-picker").get_by_role("radio")).to_have_count(2)
    for option in widget(page, "lang-picker").get_by_role("radio").all():
        expect(option).to_be_visible()
    top = widget(page, "add-task").bounding_box()["y"]
    assert widget(page, "view").bounding_box()["y"] - top < 30
    calendar = widget(page, "cal-open").get_by_role("button").bounding_box()
    assert calendar["y"] - top > 40
    assert calendar["x"] > 640  # at the end of the line


# How far the ring of the focused button is from its words, and from the screen's sides.
RING = """button => {
  const words = [...button.querySelectorAll('p')].filter(  // not those kept for a reader
    p => p.closest('[data-testid=stMarkdownContainer]').clientWidth > 1);
  const ring = getComputedStyle(button, '::after');
  const own = getComputedStyle(button).boxShadow;
  if (!words.length) return {icon: true, ring: own === 'none' ? ring.borderTopStyle : own};
  const box = button.getBoundingClientRect();
  const left = box.left + parseFloat(ring.left), right = box.right - parseFloat(ring.right);
  const text = words.map(p => p.getBoundingClientRect());
  return {icon: false, ring: ring.borderTopStyle,
          words: Math.min(...text.map(t => Math.min(t.left - left, right - t.right))),
          screen: Math.min(left, innerWidth - right)};
}"""


@pytest.mark.parametrize("language", ["en", "he"])
@pytest.mark.parametrize("width", [390, 1280])
def test_the_ring_of_a_quiet_button_never_cuts_its_words(
    page: Page, stack, width, language, tmp_path
):
    log_in(page, stack, 390, language)
    page.set_viewport_size({"width": width, "height": 900})
    first, second = (0, 1) if language == "en" else (1, 0)
    seen = {True: 0, False: 0}

    def check() -> None:
        page.wait_for_timeout(600)
        quiet = page.locator("button[kind^=tertiary]").filter(visible=True)
        for button in quiet.all():
            button.focus()
            page.keyboard.press("Shift+Tab")  # the ring is for the keyboard, so
            page.keyboard.press("Tab")  # come back to the button with it
            expect(button).to_be_focused()
            found = button.evaluate(RING)
            seen[found["icon"]] += 1
            assert found["ring"] != "none", button.inner_text()
            if not found["icon"]:
                assert found["words"] >= 8, button.inner_text()
                assert found["screen"] >= 0, button.inner_text()
            box = button.bounding_box()
            clip = {"x": max(0, box["x"] - 20), "y": max(0, box["y"] - 15)}
            clip |= {"width": box["width"] + 40, "height": box["height"] + 30}
            page.screenshot(path=tmp_path / f"{sum(seen.values()):02}.png", clip=clip)

    check()
    widget(page, "view").get_by_role("radio").nth(first).click()
    expect(widget(page, "new-course")).to_be_visible()
    check()
    page.locator("[class*=st-key-course-settings] button").first.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    widget(page, "page").get_by_role("radio").nth(second).click()
    expect(page.locator(".plan-day")).to_have_count(7)
    check()
    assert seen[True] > 0 and seen[False] > 5
