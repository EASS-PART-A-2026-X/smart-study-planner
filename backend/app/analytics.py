"""Anonymous product events for PostHog: what the product is used for, never by whom.

Nothing is sent unless POSTHOG_KEY is set. There is one function for each event, and
its arguments are everything the event can say, so an email, a title, a course, a note
or a date has no way in. Call them after the action was saved.

Events leave in the background. One that is lost is not worth a slower or a failed
request, so nothing here raises, and nothing is sent twice.
"""

import logging
import os
from threading import BoundedSemaphore, Thread
from uuid import uuid4

import httpx

from app.ai_contract import FallbackReason
from app.models import TaskType

log = logging.getLogger(__name__)

EU_CLOUD = "https://eu.i.posthog.com"
TIMEOUT = 3.0
# When PostHog is slow, more events than this at once are dropped, not queued.
_free = BoundedSemaphore(8)
transport: httpx.BaseTransport | None = None  # tests pass MockTransport


def signed_up() -> None:
    _record("signed_up")


def task_added(type_: TaskType) -> None:
    _record("task_added", type=type_.value)


def plan_built(source: str, fallback_reason: FallbackReason | None) -> None:
    reason = fallback_reason.value if fallback_reason else None
    _record("plan_built", source=source, fallback_reason=reason)


def import_confirmed(added: int, moved: int) -> None:
    _record("import_confirmed", added=added, moved=moved)


def timer_stopped() -> None:
    _record("timer_stopped")


def _record(event: str, **properties: str | int | None) -> None:
    key = os.getenv("POSTHOG_KEY", "").strip()
    if not key:
        return
    host = os.getenv("POSTHOG_HOST", "").strip() or EU_CLOUD
    body = {
        "api_key": key,
        "event": event,
        # New for every event, so two events cannot be tied to the same person.
        "distinct_id": str(uuid4()),
        "properties": {
            **properties,
            "$process_person_profile": False,
            "$geoip_disable": True,
        },
    }
    if not _free.acquire(blocking=False):
        log.warning("analytics: event dropped, PostHog is slow")
        return
    try:
        Thread(target=_send, args=(host, body), daemon=True).start()
    except RuntimeError:  # the system has no thread to give
        _free.release()
        log.warning("analytics: event dropped, no thread")


def _send(host: str, body: dict) -> None:
    """The log says what went wrong, never the key or the event."""
    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT) as client:
            client.post(f"{host.rstrip('/')}/i/v0/e/", json=body).raise_for_status()
    except httpx.HTTPStatusError as exc:
        log.warning("analytics: PostHog answered %s", exc.response.status_code)
    except (httpx.HTTPError, httpx.InvalidURL) as exc:  # no network, a wrong address
        log.warning("analytics: not sent (%s)", type(exc).__name__)
    finally:
        _free.release()
