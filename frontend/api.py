"""Every HTTP call to the backend lives here. The UI never sees httpx."""

import os
from datetime import date
from typing import Any, TypedDict

import httpx

# 127.0.0.1, not localhost: on Windows, localhost tries IPv6 first and waits ~2 s per request.
BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
TIMEOUT = httpx.Timeout(10.0, connect=2.0)
# Building a plan waits for the AI service. The backend tries it up to 3 times,
# 30 s each, so the browser waits longer: the backend, not this page, should be
# the one to report a slow AI service.
PLAN_TIMEOUT = httpx.Timeout(100.0, connect=2.0)
# Loading the certificates takes about 0.3 s, so it is done once and not in every
# request. A shared httpx.Client would do it too, but would also share cookies
# between users.
TLS = httpx.create_ssl_context()
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.UnsupportedProtocol)


class Course(TypedDict):
    """One course as the backend returns it (CoursePublic)."""

    id: int
    name: str


class Task(TypedDict):
    """One task as the backend returns it (TaskPublic)."""

    id: int
    title: str
    course_id: int
    course: Course
    type: str
    due_at: str
    estimated_hours: float | None
    status: str | None
    link: str | None
    location: str | None
    notes: str | None
    custom_type: str | None  # only for the type "other"
    studied_minutes: int  # the sum of its study sessions


class StudySession(TypedDict):
    """Study time on one task (StudySessionPublic)."""

    id: int
    task_id: int
    title: str
    course: str
    started_at: str
    minutes: int | None  # None while the timer is running


class StudyToday(TypedDict):
    running: StudySession | None
    minutes: int
    tasks: list[dict]  # task_id, title, course, minutes


class ImportPreview(TypedDict):
    """Suggestions from a text; nothing is saved yet (ImportPreview)."""

    suggestions: list[dict]  # quote, title, type, course_id, date, exists_in, ...
    partly_read: bool


class CourseTasks(TypedDict):
    course: Course
    tasks: list[Task]


class TaskView(TypedDict):
    """How the user last looked at their tasks (TaskViewBody)."""

    view: str  # "urgency" or "course"
    course_ids: list[int]
    types: list[str]


class Constraints(TypedDict):
    """A user's limits for the study plan (ConstraintsPublic)."""

    weekly_hours: dict[str, float]  # "sunday" .. "saturday"
    blocked_dates: list[str]  # ISO dates
    note: str
    saved: bool  # False until the user saves them once


class ChangeProposal(TypedDict):
    """What a text asks to change in the free time; nothing is saved (ChangeProposal)."""

    changes: list[dict]  # quote, kind, dates, weekday, hours, flags
    not_covered: bool  # the text also asks for something that cannot be done
    proposed: dict  # the free time if all of the changes are accepted


class Plan(TypedDict):
    """The saved study plan (PlanPublic); see the backend's README section."""

    created_at: str
    start_date: str
    source: str  # "model" or "baseline"
    fallback_reason: str | None
    all_fit: bool
    outdated: bool
    days: list[dict]
    tasks: list[dict]


class BackendError(Exception):
    """Something went wrong; str(error) is an English message you can show to a user.

    `code` and `details` name the failure, so the page can show it in another
    language (see texts.error_message) without parsing the English message.
    """

    def __init__(self, message: str, code: str = "", **details) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


class BackendUnavailable(BackendError):
    """Nothing reached the backend (refused, DNS, connect timeout): safe to retry."""


class BackendNoAnswer(BackendError):
    """The request was sent but no full reply came back in time: outcome unknown."""


class NotLoggedIn(BackendError):
    """The backend answered 401: wrong email or password, or the session ended."""


def _failure(response: httpx.Response) -> tuple[str, str, dict]:
    """The English message, a code, and details for a 4xx or 5xx answer."""
    match response.status_code:
        case 422:
            problems = []
            for err in response.json()["detail"]:
                field = err["loc"][-1] if len(err["loc"]) > 1 else ""
                message = err["msg"].removeprefix("Value error, ")
                problems.append(f"{field}: {message}" if field else message)
            return (
                "Please fix: " + "; ".join(problems),
                "invalid",
                {"problems": problems},
            )
        case 404:
            return "That item no longer exists.", "not_found", {}
        # The plan route's two AI failures; the saved plan stays as it was.
        case 503 if _detail(response) == "AI service unavailable":
            return (
                (
                    "The planning service is not available right now. "
                    "Your saved plan is unchanged; try again in a minute."
                ),
                "ai_unavailable",
                {},
            )
        case 503 if _detail(response) == "AI is not set up":
            return "This feature is not available here yet.", "ai_not_set_up", {}
        case 503 if _detail(response) == "AI usage limit reached":
            return "The AI usage limit has been reached.", "ai_limit_reached", {}
        case 502 if _detail(response) == "AI service returned invalid output":
            return (
                (
                    "The planning service gave an answer that could not be used. "
                    "Your saved plan is unchanged."
                ),
                "ai_bad_output",
                {},
            )
        # An import that may repeat saved tasks: "repeated" lists their places.
        case 409 if isinstance(detail := _detail(response), dict):
            return detail["message"], "repeated", {"repeated": detail["repeated"]}
        case 401 | 409:  # not logged in, or a conflict; the backend says which
            detail = response.json()["detail"]
            return detail, "backend_says", {"detail": detail}
        case code:
            return (
                f"The backend failed ({code}). Check its logs.",
                "server_error",
                {"status": code},  # not "code": that name is the error's own code
            )


def _detail(response: httpx.Response) -> object:
    """The "detail" of an error answer, or None if it has none."""
    try:
        return response.json().get("detail")
    except ValueError, AttributeError:
        return None


def _request(method: str, path: str, **kwargs) -> httpx.Response:
    kwargs.setdefault("timeout", TIMEOUT)
    try:
        response = httpx.request(method, f"{BACKEND_URL}{path}", verify=TLS, **kwargs)
    except NOT_SENT as exc:
        raise BackendUnavailable(
            "Cannot reach the server. Check that it is running, then try again.",
            "unavailable",
        ) from exc
    except httpx.TransportError as exc:  # sent, but no complete reply
        if method == "GET":
            raise BackendNoAnswer(
                "The backend took too long to answer. Try again.",
                "no_answer_read",
            ) from exc
        raise BackendNoAnswer(
            "The backend did not answer in time. Your change may have been saved. "
            "Check your tasks before trying again.",
            "no_answer_write",
        ) from exc
    if response.status_code == 401:
        message, code, details = _failure(response)
        raise NotLoggedIn(message, code, **details)
    if response.is_error:
        message, code, details = _failure(response)
        raise BackendError(message, code, **details)
    return response


def _json(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError as exc:  # not JSON, e.g. an HTML page from another server
        raise BackendError(
            f"The service at {BACKEND_URL} did not answer like the Smart Study Planner API. "
            "Check BACKEND_URL.",
            "wrong_service",
        ) from exc


class UserInfo(TypedDict):
    id: int
    email: str
    language: str


def sign_up(email: str, password: str) -> UserInfo:
    return _json(
        _request("POST", "/auth/signup", json={"email": email, "password": password})
    )


def log_in(email: str, password: str) -> str:
    """Returns the token that proves who is calling in every later request."""
    body = _json(
        _request("POST", "/auth/login", json={"email": email, "password": password})
    )
    return body["access_token"]


class Backend:
    """The API as seen by one logged-in user: every request carries that user's token.

    Streamlit serves every visitor from the same Python process, so the token
    lives in this object (one per browser tab), never in a global variable.
    """

    def __init__(self, token: str) -> None:
        self._headers = {"Authorization": f"Bearer {token}"}

    def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        return _request(method, path, headers=self._headers, **kwargs)

    def me(self) -> UserInfo:
        return _json(self._call("GET", "/auth/me"))

    def set_language(self, language: str) -> UserInfo:
        return _json(self._call("PATCH", "/auth/me", json={"language": language}))

    def log_out(self) -> None:
        self._call("POST", "/auth/logout")

    def get_task_view(self) -> TaskView:
        return _json(self._call("GET", "/task-view"))

    def save_task_view(self, view: TaskView) -> None:
        self._call("PUT", "/task-view", json=view)

    def list_courses(self) -> list[Course]:
        return _json(self._call("GET", "/courses"))

    def create_course(self, name: str) -> Course:
        return _json(self._call("POST", "/courses", json={"name": name}))

    def rename_course(self, course_id: int, name: str) -> Course:
        return _json(self._call("PATCH", f"/courses/{course_id}", json={"name": name}))

    def delete_course(self, course_id: int) -> None:
        self._call("DELETE", f"/courses/{course_id}")

    def list_tasks(self, include_done: bool = True) -> list[Task]:
        return _json(self._call("GET", "/tasks", params={"include_done": include_done}))

    def list_tasks_by_course(self, include_done: bool = True) -> list[CourseTasks]:
        return _json(
            self._call("GET", "/tasks/by-course", params={"include_done": include_done})
        )

    def create_task(self, task: dict) -> Task:
        return _json(self._call("POST", "/tasks", json=task))

    def update_task(self, task_id: int, changes: dict) -> Task:
        return _json(self._call("PATCH", f"/tasks/{task_id}", json=changes))

    def delete_task(self, task_id: int) -> None:
        self._call("DELETE", f"/tasks/{task_id}")

    def calendar_file(self, types: list[str]) -> bytes:
        """Upcoming, unfinished tasks of these types, as an .ics file."""
        return self._call("GET", "/calendar.ics", params={"types": types}).content

    def study_today(self) -> StudyToday:
        return _json(self._call("GET", "/study/today"))

    def start_timer(self, task_id: int) -> StudySession:
        return _json(self._call("POST", "/study/start", json={"task_id": task_id}))

    def stop_timer(self, minutes: int | None = None) -> StudySession:
        """Stop and save. `minutes` corrects the length of a forgotten timer."""
        body = {} if minutes is None else {"minutes": minutes}
        return _json(self._call("POST", "/study/stop", json=body))

    def add_study_time(self, task_id: int, minutes: int) -> StudySession:
        body = {"task_id": task_id, "minutes": minutes}
        return _json(self._call("POST", "/study/sessions", json=body))

    def task_sessions(self, task_id: int) -> list[StudySession]:
        return _json(self._call("GET", f"/tasks/{task_id}/sessions"))

    def delete_session(self, session_id: int) -> None:
        self._call("DELETE", f"/study/sessions/{session_id}")

    def import_text(self, text: str, written_on: date) -> ImportPreview:
        """Suggest tasks from a text. Slow like a plan: the AI service reads it."""
        body = {"text": text, "written_on": written_on.isoformat()}
        return _json(
            self._call("POST", "/import/text", json=body, timeout=PLAN_TIMEOUT)
        )

    def import_pdf(self, content: bytes, written_on: date) -> ImportPreview:
        return _json(
            self._call(
                "POST",
                "/import/pdf",
                files={"file": ("import.pdf", content, "application/pdf")},
                data={"written_on": written_on.isoformat()},
                timeout=PLAN_TIMEOUT,
            )
        )

    def confirm_import(self, create: list[dict], move: list[dict]) -> list[Task]:
        """Save the approved items: all of them, or none. An item that looks like a
        saved task is refused (code "repeated") unless it has `duplicate_ok`."""
        body = {"create": create, "move": move}
        return _json(self._call("POST", "/import/confirm", json=body))

    def get_constraints(self) -> Constraints:
        return _json(self._call("GET", "/constraints"))

    def save_constraints(self, constraints: dict) -> Constraints:
        return _json(self._call("PUT", "/constraints", json=constraints))

    def suggest_change(self, text: str) -> ChangeProposal:
        """What a sentence asks to change. Slow like a plan: the AI service reads it."""
        body = {"text": text}
        return _json(
            self._call("POST", "/constraints/suggest", json=body, timeout=PLAN_TIMEOUT)
        )

    def get_plan(self) -> Plan | None:
        """The saved plan, or None before the first one."""
        try:
            return _json(self._call("GET", "/plan"))
        except BackendError as exc:
            if exc.code == "not_found":
                return None
            raise

    def build_plan(self) -> Plan:
        """Ask for a new plan now. It can take a while: the AI service is involved."""
        return _json(self._call("POST", "/plan", timeout=PLAN_TIMEOUT))
