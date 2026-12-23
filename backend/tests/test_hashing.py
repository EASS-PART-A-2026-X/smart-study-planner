"""Password hashing takes turns, so many logins at once cannot use up the memory."""

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from app import auth


def test_only_a_few_passwords_are_hashed_at_once(monkeypatch):
    lock = threading.Lock()
    running = most = 0

    def slow_scrypt(password, **options):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.02)
        with lock:
            running -= 1
        return hashlib.sha256(password + options["salt"]).digest()

    monkeypatch.setattr(auth.hashlib, "scrypt", slow_scrypt)
    with ThreadPoolExecutor(20) as people:
        stored = list(people.map(auth.hash_password, ["same password"] * 20))
        matches = list(people.map(auth.check_password, ["same password"] * 20, stored))

    assert all(matches)
    assert most == auth.HASHES_AT_ONCE
