"""The "Today" card: what the plan holds for today, the study timer, and study time.

The timer is optional. Study time can also be added by hand, and marking a task
as done never needs either (see views.task_row).
"""

import html
from datetime import date, datetime

import streamlit as st

import account
import api
import dialogs
from labels import FINISHED, plain
from texts import day_label, duration, error_message, separator, study_time, t


def go_to_plan() -> None:
    """A callback, because a widget's value can only be set before it is drawn."""
    st.session_state["page"] = "plan"


def clock(started_at: str) -> str:
    """A clock that ticks in the browser. CSS counts from a start moved back by the
    seconds that passed, so the page is not run again every second."""
    started = datetime.fromisoformat(started_at)
    passed = max(0, int((datetime.now() - started).total_seconds()))
    label = html.escape(t("timer_since", when=f"{started:%H:%M}"))
    return (
        f'<div class="clock" role="timer" aria-label="{label}" '
        f'style="animation-delay: -{passed}s"></div>'
    )


def start(task_id: int) -> None:
    try:
        account.backend().start_timer(task_id)
    except api.BackendError as exc:
        st.error(error_message(exc))
    else:
        st.rerun()


def stop() -> None:
    backend = account.backend()
    try:
        saved = backend.stop_timer()
        if not saved["minutes"]:  # nothing worth keeping
            backend.delete_session(saved["id"])
    except api.BackendError as exc:
        if exc.details.get("detail", "").startswith("This timer ran for more than"):
            dialogs.open_dialog("stop-timer")  # drawn at the end of this run
        else:
            st.error(error_message(exc))
        return
    if saved["minutes"]:
        dialogs.notify_study_time(saved)
    else:
        dialogs.notify(t("timer_too_short"))


def today_row(
    task: api.Task,
    planned: float,
    studied: int,
    running: api.StudySession | None,
    color: str,
) -> None:
    """One task: its planned time today, and the timer or a way to add time."""
    tid = task["id"]
    parts = [html.escape(task["course"]["name"])]
    if planned:
        parts.append(html.escape(t("today_planned", h=duration(planned))))
    if studied:
        parts.append(html.escape(t("studied", time=study_time(studied))))
    is_running = running is not None and running["task_id"] == tid
    finished = task["status"] in FINISHED
    with st.container(
        key=f"{color}-today-{tid}",
        horizontal=True,
        vertical_alignment="center",
        gap="small",
    ):
        st.html(
            f'<div class="today-title">{html.escape(task["title"])}</div>'
            f'<div class="today-meta">{separator().join(parts)}</div>',
            width="stretch",
        )
        if is_running:
            st.html(clock(running["started_at"]), width="content")
            if st.button(t("timer_stop"), key="timer-stop", icon=":material/stop:"):
                stop()
        elif finished:
            st.html(
                f'<div class="today-meta">{html.escape(t("status_done"))}</div>',
                width="content",
            )
        else:
            if st.button(
                t("log_time"), key=f"today-log-{tid}", type="tertiary",
                icon=":material/more_time:", help=t("log_time_help"),
            ):  # fmt: skip
                left = round(planned * 60) - studied
                dialogs.open_dialog("log-time", task_id=tid, minutes=left)
            if running is None and st.button(
                t("timer_start"), key=f"timer-start-{tid}", icon=":material/play_arrow:"
            ):
                start(tid)


def today_card(
    plan: api.Plan | None,
    study: api.StudyToday,
    tasks: list[api.Task],
    colors: dict[int, str],
    today: date,
) -> None:
    by_id = {task["id"]: task for task in tasks}
    days = {day["date"]: day for day in plan["days"]} if plan else {}
    day = days.get(today.isoformat())
    # A task deleted since the plan was made is left out.
    planned = {
        block["task_id"]: block["hours"]
        for block in (day["blocks"] if day else [])
        if block["task_id"] in by_id
    }
    studied = {item["task_id"]: item["minutes"] for item in study["tasks"]}
    running = study["running"]

    summary = []
    if study["minutes"]:
        summary.append(t("studied", time=study_time(study["minutes"])))
    if planned:
        summary.append(t("today_total", h=duration(sum(planned.values()))))

    with st.container(key="today-card"):
        st.html(
            f'<div class="today-head"><span>{html.escape(t("today_title"))}, '
            f"{html.escape(day_label(today))}</span>"
            f'<span class="today-meta">{html.escape(separator().join(summary))}</span></div>'
        )
        # The running task comes first, also when the plan has nothing for it today.
        order = sorted(
            planned, key=lambda tid: not running or tid != running["task_id"]
        )
        if running and running["task_id"] not in planned:
            order.insert(0, running["task_id"])
        for tid in order:
            if task := by_id.get(tid):
                today_row(
                    task,
                    planned.get(tid, 0),
                    studied.get(tid, 0),
                    running,
                    colors[task["course_id"]],
                )
        if plan is None:
            note, action = t("today_no_plan"), t("today_make_plan")
        elif plan["outdated"] or day is None:
            note, action = t("today_outdated"), t("today_open_plan")
        elif not planned:
            note, action = t("today_free"), None
        else:
            return
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.caption(plain(note), width="content")
            if action:
                st.button(action, key="go-plan", type="tertiary", on_click=go_to_plan)
