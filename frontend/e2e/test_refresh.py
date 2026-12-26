"""A refresh and a new tab keep the login; logging out ends it. Needs the running stack."""

import uuid

from playwright.sync_api import Page, expect

COOKIE = "planner_session"


def widget(page: Page, key: str):
    return page.locator(f".st-key-{key}")


def click(page: Page, key: str) -> None:
    widget(page, key).get_by_role("button").click()


def cookies(page: Page) -> list[dict]:
    return [c for c in page.context.cookies() if c["name"] == COOKIE]


def sign_up(page: Page) -> str:
    email = f"e2e-{uuid.uuid4().hex}@example.com"
    page.goto("/")
    click(page, "go-signup")
    page.locator(".st-key-auth-email input").fill(email)
    page.locator(".st-key-auth-password input").fill(uuid.uuid4().hex)
    with page.expect_response("**/session") as answer:
        click(page, "auth-submit")
    assert answer.value.status == 204
    expect(widget(page, "log-out")).to_be_visible()
    return email


def test_a_refresh_and_a_new_tab_keep_the_login_until_logging_out(page: Page):
    expect.set_options(timeout=15_000)
    page.set_default_timeout(15_000)
    email = sign_up(page)

    top = widget(page, "log-out").bounding_box()["y"]
    (cookie,) = cookies(page)
    assert (cookie["httpOnly"], cookie["sameSite"]) == (True, "Strict")
    assert cookie["secure"] == page.url.startswith("https://")
    assert COOKIE not in page.evaluate("document.cookie")
    assert cookie["value"] not in page.content() + page.url
    kept = page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}])")
    assert cookie["value"] not in kept

    # The language is the account's, so it survives too.
    widget(page, "lang-picker").get_by_text("עברית").click()
    expect(widget(page, "log-out")).to_contain_text("התנתקות")
    page.reload()
    expect(page.locator(".user-email")).to_have_text(email)
    expect(widget(page, "log-out")).to_contain_text("התנתקות")

    assert widget(page, "log-out").bounding_box()["y"] == top  # nothing jumped

    tab = page.context.new_page()
    tab.goto(page.url)
    expect(tab.locator(".user-email")).to_have_text(email)

    with page.expect_response("**/session"):
        click(page, "log-out")
    expect(widget(page, "go-login")).to_be_visible()
    assert cookies(page) == []
    page.reload()
    expect(widget(page, "go-login")).to_be_visible()
    tab.reload()
    expect(widget(tab, "go-login")).to_be_visible()

    # A copy of the cookie is worth nothing now: the backend revoked the token.
    page.context.add_cookies([cookie])
    with page.expect_response("**/session"):
        page.reload()
    expect(page.locator(".notice")).to_be_visible()
    expect(widget(page, "go-login")).to_be_visible()
    assert cookies(page) == []


def test_another_browser_is_not_logged_in(page: Page, new_context):
    expect.set_options(timeout=15_000)
    sign_up(page)
    stranger = new_context().new_page()
    stranger.goto("/")
    expect(widget(stranger, "go-login")).to_be_visible()
