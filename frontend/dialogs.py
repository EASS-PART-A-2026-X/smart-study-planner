"""Pop-up windows: add or edit a task, and add, rename or delete a course."""

from contextlib import suppress
from datetime import date, datetime, time

import streamlit as st

import account
import api
import calendar_view
from labels import STATUSES, TYPES, plain, status_name, task_type_name, type_name
from texts import day_label, error_message, study_time, t

# Which dialog is open lives in session state, and show_open() draws it on
# every run until it is saved or dismissed. A dialog drawn only in the run of
# the click that opened it would close again on the next full rerun.


def open_dialog(name: str, **details) -> None:
    st.session_state["dialog"] = {"name": name, **details}


def close_dialog() -> None:
    st.session_state.pop("dialog", None)


def notify(message: str) -> None:
    """Remember a success message, close any dialog, and rerun so lists show fresh data."""
    close_dialog()
    st.session_state["notice"] = message
    st.rerun()


def notify_study_time(session: api.StudySession) -> None:
    added = study_time(session["minutes"])
    notify(t("time_added", time=added, title=plain(session["title"])))


def show_ai_error(exc: api.BackendError, no_answer: str, unusable: str) -> None:
    """A failure of the AI service in the words of the screen it happened on, with
    the technical reason on demand. Any other failure is shown as usual."""
    if exc.code in ("ai_not_set_up", "ai_limit_reached"):  # nobody made a mistake
        st.info(t(exc.code))
        return
    known = {
        "ai_unavailable": (no_answer, "tech_unavailable"),
        "ai_bad_output": (unusable, "tech_bad_output"),
        "no_answer_write": (no_answer, "tech_too_slow"),
    }
    if exc.code not in known:
        st.error(error_message(exc))
        return
    message, technical = known[exc.code]
    st.error(t(message))
    with st.expander(t("tech_details")):
        st.caption(t(technical))


def or_none(text: str) -> str | None:
    """Empty optional text means "not set", which the API expects as null."""
    return text.strip() or None


def custom_type_field(place, key: str, current: str | None = None) -> str | None:
    """The user's own name for a type that is not in the list."""
    return or_none(
        place.text_input(
            t("custom_type"),
            current or "",
            max_chars=40,
            placeholder=t("custom_type_example"),
            key=f"{key}-custom-type",
        )
    )


def task_fields(
    key: str,
    task_type: str,
    courses: list[api.Course],
    task: api.Task | None = None,
    course_id: int | None = None,
) -> dict:
    """Draw the inputs for one task type (inside a form) and return a request body.
    A new task's course is chosen before the form: see course_field."""
    current: dict = dict(task) if task else {}
    is_exam = task_type == "exam"
    due = datetime.fromisoformat(current["due_at"]) if current else None

    own_type = st.container()  # always one place, so the fields below never move
    body = {
        "title": st.text_input(
            t("title"),
            current.get("title", ""),
            max_chars=200,
            required=True,
            key=f"{key}-title",
        ),
        "course_id": course_id,
    }
    if task_type == "other":
        body["custom_type"] = custom_type_field(
            own_type, key, current.get("custom_type")
        )
    if task:
        names = {course["id"]: course["name"] for course in courses}
        body["course_id"] = st.selectbox(
            t("course"),
            list(names),
            index=list(names).index(task["course_id"])
            if task["course_id"] in names
            else None,
            format_func=names.get,
            placeholder=t("choose_course"),
            key=f"{key}-course",
        )
    day_col, time_col = st.columns(2)
    due_date = day_col.date_input(
        t("exam_date") if is_exam else t("due_date"),
        due.date() if due else date.today(),
        format="DD/MM/YYYY",
        key=f"{key}-date",
    )
    due_time = time_col.time_input(
        t("time"),
        due.time() if due else (time(9, 0) if is_exam else time(23, 59)),
        step=60,
        key=f"{key}-{task_type}-time",  # per type: exams default to 09:00, others to 23:59
    )
    body["due_at"] = datetime.combine(due_date, due_time).isoformat()
    body["estimated_hours"] = st.number_input(
        t("study_hours") if is_exam else t("work_hours"),
        min_value=0.5,
        max_value=1000.0,
        value=current.get("estimated_hours"),
        step=0.5,
        key=f"{key}-hours",
    )
    if is_exam:
        body["location"] = or_none(
            st.text_input(
                t("location"),
                current.get("location") or "",
                max_chars=200,
                key=f"{key}-location",
            )
        )
    else:
        status = current.get("status") or "todo"
        body["status"] = st.selectbox(
            t("status"),
            STATUSES,
            index=STATUSES.index(status),
            format_func=status_name,
            key=f"{key}-status",
        )
        body["link"] = or_none(
            st.text_input(
                t("link"),
                current.get("link") or "",
                max_chars=2000,
                placeholder=t("link_placeholder"),
                key=f"{key}-link",
            )
        )
    body["notes"] = or_none(
        st.text_area(
            t("notes"),
            current.get("notes") or "",
            max_chars=2000,
            key=f"{key}-notes",
        )
    )
    return body


def missing_fields(body: dict) -> str | None:
    """Frontend check before any request: catch the common mistakes early."""
    if not body["title"].strip():
        return t("need_title")
    if body["course_id"] is None:
        return t("need_course")
    return None


# The dialog bodies below are wrapped in st.dialog when they open (show_open),
# because a dialog's title is fixed when it is wrapped, and the title must be
# in the user's current language.


def create_missing_course(courses: list[api.Course], dialog: dict) -> None:
    """Runs before the window is drawn again, so the new course can be chosen in it."""
    name = st.session_state["course-new-name"]
    if not name.strip():
        dialog["course_problem"] = t("need_course_name")
        return
    backend = account.backend()
    try:
        created = backend.create_course(name)
    except api.BackendError as exc:
        dialog["course_problem"] = error_message(exc)
        if exc.code == "backend_says":  # the name is taken, maybe since this opened
            with suppress(api.BackendError):
                dialog["courses"] = backend.list_courses()
        return
    both = [*courses, created]
    dialog["courses"] = sorted(both, key=lambda course: course["name"].casefold())
    dialog["adding"] = False
    st.session_state["add-course"] = created["id"]


def course_field(courses: list[api.Course], dialog: dict) -> int | None:
    """Choose the new task's course, or add one that is missing, in the same window.
    A window opened from a course's card has its course, so it does not offer a new one.

    This is outside the task's form and redraws the window only, not the page: what
    was typed in the form waits in the browser until it is sent.
    """
    courses = dialog.get("courses", courses)
    course_id = None
    if courses:
        if "add-course" not in st.session_state:
            st.session_state["add-course"] = dialog.get("course_id")
        names = {course["id"]: course["name"] for course in courses}
        course_id = st.selectbox(
            t("course"),
            list(names),
            index=None,
            format_func=names.get,
            placeholder=t("choose_course"),
            key="add-course",
        )
        if dialog.get("course_id") in names:  # opened from that course's card
            return course_id
        if not dialog.get("adding"):
            st.button(
                t("add_new_course"),
                key="course-new",
                type="tertiary",
                icon=":material/add:",
                on_click=dialog.update,
                kwargs={"adding": True},
            )
            return course_id
    with st.form("course-new-form", border=False):
        st.text_input(t("course_name"), max_chars=100, key="course-new-name")
        with st.container(horizontal=True):
            st.form_submit_button(  # the first one, so Enter adds the course
                t("add_course"),
                key="course-new-submit",
                on_click=create_missing_course,
                args=(courses, dialog),
            )
            if courses:
                st.form_submit_button(
                    t("cancel"),
                    key="course-new-cancel",
                    type="tertiary",
                    on_click=dialog.update,
                    kwargs={"adding": False},
                )
        if problem := dialog.pop("course_problem", None):
            st.error(problem)
    return course_id


def add_task(courses: list[api.Course], dialog: dict) -> None:
    with st.container():  # always one place, so the form below never moves
        course_id = course_field(courses, dialog)
    # Outside the form, so choosing a type redraws the form with that type's fields.
    task_type = st.selectbox(t("type"), TYPES, format_func=type_name, key="add-type")
    with st.form("add-task", border=False):
        body = {
            "type": task_type,
            **task_fields("add", task_type, courses, course_id=course_id),
        }
        if st.form_submit_button(
            t("add_task"), type="primary", key="add-submit", width="stretch"
        ):
            if dialog.get("adding"):  # not saved in another course by mistake
                st.warning(t("finish_new_course"))
                return
            if problem := missing_fields(body):
                st.warning(problem)
                return
            try:
                created = account.backend().create_task(body)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify(t("added", title=plain(created["title"])))


def edit_task(task: api.Task, courses: list[api.Course]) -> None:
    tid = task["id"]
    st.caption(plain(task_type_name(task)))
    with st.form(f"edit-{tid}", border=False):
        changes = task_fields(f"edit-{tid}", task["type"], courses, task)
        if st.form_submit_button(
            t("save_changes"), type="primary", key=f"save-{tid}", width="stretch"
        ):
            if problem := missing_fields(changes):
                st.warning(problem)
                return
            try:
                account.backend().update_task(tid, changes)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify(t("saved", title=plain(changes["title"])))

    # Deleting cannot be undone, so it takes a second click to confirm.
    if not st.session_state.get(f"confirm-delete-{tid}"):
        if st.button(
            t("delete_task"),
            key=f"delete-{tid}",
            type="tertiary",
            icon=":material/delete:",
        ):
            st.session_state[f"confirm-delete-{tid}"] = True
            st.rerun(scope="fragment")
        return
    st.warning(t("confirm_delete"))
    yes, no = st.columns(2)
    if yes.button(t("yes_delete"), key=f"delete-yes-{tid}", width="stretch"):
        st.session_state.pop(f"confirm-delete-{tid}")
        try:
            account.backend().delete_task(tid)
        except api.BackendError as exc:
            st.error(error_message(exc))
        else:
            notify(t("deleted", title=plain(task["title"])))
    if no.button(t("cancel"), key=f"delete-no-{tid}", width="stretch"):
        st.session_state.pop(f"confirm-delete-{tid}")
        st.rerun(scope="fragment")


def add_course() -> None:
    with st.form("add-course", border=False):
        name = st.text_input(
            t("course_name"), max_chars=100, required=True, key="course-name"
        )
        if st.form_submit_button(
            t("add_course"), type="primary", key="course-submit", width="stretch"
        ):
            if not name.strip():
                st.warning(t("need_course_name"))
                return
            try:
                created = account.backend().create_course(name)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify(t("course_added", name=plain(created["name"])))


def edit_course(course: api.Course, has_tasks: bool) -> None:
    cid = course["id"]
    with st.form(f"rename-{cid}", border=False):
        name = st.text_input(
            t("course_name"), course["name"], max_chars=100, key=f"rename-{cid}-name"
        )
        if st.form_submit_button(
            t("rename"), type="primary", key=f"rename-{cid}-submit", width="stretch"
        ):
            try:
                account.backend().rename_course(cid, name)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify(t("renamed", name=plain(name)))
    if has_tasks:
        st.caption(t("delete_tasks_first"))
    elif st.button(
        t("delete_course"),
        key=f"delete-course-{cid}",
        type="tertiary",
        icon=":material/delete:",
    ):
        try:
            account.backend().delete_course(cid)
        except api.BackendError as exc:
            st.error(error_message(exc))
        else:
            notify(t("course_deleted", name=plain(course["name"])))


def length_fields(key: str, minutes: int) -> int:
    """Hours and minutes side by side; returns the total in minutes."""
    hours_col, minutes_col = st.columns(2)
    hours = hours_col.number_input(
        t("hours_field"), 0, 12, minutes // 60, key=f"{key}-hours"
    )
    rest = minutes_col.number_input(
        t("minutes_field"), 0, 59, minutes % 60, step=5, key=f"{key}-minutes"
    )
    return hours * 60 + rest


def log_time(task: api.Task, minutes: int) -> None:
    """Add study time without the timer, and remove a wrong entry."""
    tid = task["id"]
    st.caption(t("log_time_intro", title=plain(task["title"])))
    with st.form(f"log-{tid}", border=False):
        # An hour, unless today's plan says how much is left.
        total = length_fields("log", minutes if 0 < minutes <= 12 * 60 else 60)
        if st.form_submit_button(
            t("log_time_save"), type="primary", key="log-submit", width="stretch"
        ):
            if not total:
                st.warning(t("need_length"))
                return
            try:
                added = account.backend().add_study_time(tid, total)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify_study_time(added)
    if not task["studied_minutes"]:
        return
    with st.expander(t("earlier_time", time=study_time(task["studied_minutes"]))):
        try:
            sessions = account.backend().task_sessions(tid)
        except api.BackendError as exc:
            st.error(error_message(exc))
            return
        for session in sessions:
            if not session["minutes"]:  # still running, or nothing
                continue
            day = day_label(datetime.fromisoformat(session["started_at"]).date())
            with st.container(horizontal=True, vertical_alignment="center"):
                st.caption(f"{day}: {study_time(session['minutes'])}", width="stretch")
                if st.button(
                    "",
                    key=f"delete-session-{session['id']}",
                    type="tertiary",
                    icon=":material/delete:",
                    help=t("delete_time"),
                ):
                    try:
                        account.backend().delete_session(session["id"])
                    except api.BackendError as exc:
                        st.error(error_message(exc))
                    else:
                        st.rerun()  # the dialog stays open, with new totals


def stop_forgotten_timer(running: api.StudySession) -> None:
    """A timer over 12 hours was most likely forgotten: ask, never guess."""
    st.caption(t("forgotten_intro", title=plain(running["title"])))
    with st.form("stop-timer", border=False):
        total = length_fields("stop", 60)
        if st.form_submit_button(
            t("log_time_save"), type="primary", key="stop-submit", width="stretch"
        ):
            if not total:
                st.warning(t("need_length"))
                return
            try:
                saved = account.backend().stop_timer(total)
            except api.BackendError as exc:
                st.error(error_message(exc))
            else:
                notify_study_time(saved)
    if st.button(t("timer_discard"), key="timer-discard", type="tertiary"):
        try:
            account.backend().delete_session(running["id"])
        except api.BackendError as exc:
            st.error(error_message(exc))
        else:
            notify(t("timer_discarded"))


def open_as(title_key: str, body, *args, width: str = "small") -> None:
    """Draw `body` as a dialog titled in the current language."""
    st.dialog(t(title_key), width=width, on_dismiss=close_dialog)(body)(*args)


def show_open(
    courses: list[api.Course],
    tasks: list[api.Task],
    running: api.StudySession | None = None,
) -> None:
    """Draw the open dialog, if any. The page calls this once, at the end of every run."""
    dialog = st.session_state.get("dialog")
    if dialog is None:
        return
    match dialog["name"]:
        case "add-task":
            open_as(
                "dlg_add_task",
                add_task,
                courses,
                dialog,
                width="medium",
            )
        case "calendar":
            open_as("dlg_calendar", calendar_view.window, tasks)
        case "add-course":
            open_as("dlg_new_course", add_course)
        case "stop-timer":
            if running is None:  # stopped in another tab
                close_dialog()
            else:
                open_as("dlg_stop_timer", stop_forgotten_timer, running)
        case "edit-task" | "log-time":
            task = next(
                (item for item in tasks if item["id"] == dialog["task_id"]), None
            )
            if task is None:  # e.g. deleted in another tab
                close_dialog()
            elif dialog["name"] == "log-time":
                open_as("dlg_log_time", log_time, task, dialog.get("minutes", 0))
            else:
                open_as("dlg_edit_task", edit_task, task, courses, width="medium")
        case "edit-course":
            course = next((c for c in courses if c["id"] == dialog["course_id"]), None)
            if course is None:
                close_dialog()
            else:
                has_tasks = any(item["course_id"] == course["id"] for item in tasks)
                open_as("dlg_edit_course", edit_course, course, has_tasks)
