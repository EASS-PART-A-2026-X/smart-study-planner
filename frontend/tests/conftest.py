import pytest

import remember


@pytest.fixture(autouse=True)
def no_cookie(monkeypatch):
    """A browser without the login cookie: AppTest has none, and its stand-in answers
    any cookie name with a mock object, which would look like a login."""
    monkeypatch.setattr(remember, "saved_token", lambda: None)
