"""A type of task that the user names, in a real browser and through the real backend.

The stack is started here (see private_stack.py), so nothing has to be running.
From frontend/:

    uv run pytest e2e/test_own_type.py --browser-channel chrome
"""

import httpx
import pytest
from playwright.sync_api import Page, expect
from private_stack import private_stack
from test_phone import PROBLEMS, click, widget

WORDS = {"en": ("Other", "Lab report"), "he": ("אחר", "דוח מעבדה")}


@pytest.fixture(scope="module")
def stack(tmp_path_factory):
    with private_stack(tmp_path_factory.mktemp("stack"), {}) as urls:
        yield urls


@pytest.mark.parametrize("width", [1280, 390])
@pytest.mark.parametrize("language", ["en", "he"])
def test_a_named_type_is_saved_shown_and_changed(
    page: Page, stack, language, width, tmp_path
):
    (other, name), (site, address) = WORDS[language], stack
    page.set_default_timeout(15_000)
    expect.set_options(timeout=15_000)
    account = {"email": f"e2e-type-{language}-{width}@example.com"}
    account["password"] = "made-up-password"
    with httpx.Client(base_url=address, timeout=20) as api:
        api.post("/auth/signup", json=account).raise_for_status()
        token = api.post("/auth/login", json=account).json()["access_token"]
        api.headers["Authorization"] = f"Bearer {token}"
        api.patch("/auth/me", json={"language": language}).raise_for_status()
        api.post("/courses", json={"name": "Chemistry"}).raise_for_status()

        page.set_viewport_size({"width": width, "height": 844})
        page.goto(site)
        click(page, "go-login")
        page.locator(".st-key-auth-email input").fill(account["email"])
        page.locator(".st-key-auth-password input").fill(account["password"])
        click(page, "auth-submit")

        # The title is typed first: choosing the type must not lose it.
        click(page, "add-task")
        title = widget(page, "add-title").locator("input")
        title.fill("Acids")
        widget(page, "add-type").get_by_role("combobox").click()
        page.get_by_role("option", name=other, exact=True).click()
        own = widget(page, "add-custom-type").locator("input")
        own.fill(name)
        expect(title).to_have_value("Acids")
        widget(page, "add-course").get_by_role("combobox").click()
        page.get_by_role("option", name="Chemistry", exact=True).click()
        page.wait_for_timeout(500)
        expect(own).to_have_value(name)
        expect(title).to_have_value("Acids")
        if width < 500:
            assert page.evaluate(PROBLEMS) == []
        page.screenshot(path=tmp_path / "add.png")
        click(page, "add-submit")
        expect(page.get_by_role("dialog")).to_have_count(0)
        [task] = api.get("/tasks").json()
        assert (task["type"], task["custom_type"]) == ("other", name)

        row = page.locator("summary").filter(has_text="Acids")
        expect(row).to_contain_text(name)
        row.click()
        click(page, f"edit-{task['id']}")
        field = widget(page, f"edit-{task['id']}-custom-type").locator("input")
        expect(field).to_have_value(name)
        page.screenshot(path=tmp_path / "edit.png")
        field.fill("")
        click(page, f"save-{task['id']}")
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(row).to_contain_text(other)
        page.screenshot(path=tmp_path / "list.png")
        assert api.get("/tasks").json()[0]["custom_type"] is None
