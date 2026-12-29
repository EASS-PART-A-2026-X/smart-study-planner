"""The task lists: one by due date, and a grid of courses with their tasks."""

from datetime import date

import streamlit as st

import account
import api
import calendar_view
import dialogs
import finding
import today_view
from labels import (
    FINISHED,
    countdown,
    is_link,
    plain,
    status_name,
    task_type_name,
    when,
)
from texts import duration, error_message, is_rtl, separator, study_time, t

CARDS_PER_ROW = 3


def set_status(task: api.Task, status: str, message: str) -> None:
    try:
        account.backend().update_task(task["id"], {"status": status})
    except api.BackendError as exc:
        st.error(error_message(exc))
    else:
        dialogs.notify(t(message, title=plain(task["title"])))


def done_button(task: api.Task) -> None:
    """The circle before a task: one click marks it as done, one more takes it back.
    An exam has no such status, so it gets a sign that it is an exam."""
    tid = task["id"]
    if task["type"] == "exam":
        st.markdown(":gray[:material/school:]", width="content")
    elif task["status"] == "done":
        if st.button(
            "",
            key=f"undo-{tid}",
            type="tertiary",
            icon=":material/check_circle:",
            help=t("mark_not_done"),
        ):
            set_status(task, "todo", "marked_not_done")
    elif st.button(
        "",
        key=f"done-{tid}",
        type="tertiary",
        icon=":material/radio_button_unchecked:",
        help=t("mark_done"),
    ):
        set_status(task, "done", "marked_done")


def studied_of(task: api.Task) -> str:
    """'studied 1 hour of 4 hours', or without the total if there is no estimate."""
    studied = study_time(task["studied_minutes"])
    if task["estimated_hours"]:
        return t("studied_of", time=studied, h=duration(task["estimated_hours"]))
    return t("studied", time=studied)


def task_row(
    task: api.Task, color: str, today: date, timer_on: bool, show_course: bool
) -> None:
    """A quiet line with the course's color; opening it shows details and actions."""
    tid = task["id"]
    title = plain(task["title"])
    if task["status"] == "done":
        title = f"~~{title}~~"
    meta = [plain(task["course"]["name"])] if show_course else []
    meta.append(plain(task_type_name(task)))
    if task["studied_minutes"]:
        meta.append(studied_of(task))
    # Three parts that CSS lays out: the title, a line under it, the date at the end.
    label = f"**{title}** :gray[{separator().join(meta)}] {countdown(task, today)}"
    row = st.container(key=f"{color}-row-{tid}", horizontal=True, gap="small")
    with row:
        done_button(task)
        details = st.expander(label, width="stretch")
    with details:
        facts = [when(task)]
        if task["type"] != "exam":
            facts.append(status_name(task["status"]))
        if task["estimated_hours"]:
            facts.append(t("estimate", h=duration(task["estimated_hours"])))
        if task["location"]:
            facts.append(plain(task["location"]))
        st.caption(separator().join(facts))
        if task["link"]:
            if is_link(task["link"]):
                st.link_button(
                    t("open_link"), task["link"], icon=":material/open_in_new:"
                )
            else:
                st.caption(t("local_path"))
                st.code(task["link"], language=None)
        if task["notes"]:
            st.markdown(plain(task["notes"]))
        with st.container(horizontal=True, gap="small"):  # wraps in a narrow card
            if st.button(t("edit"), key=f"edit-{tid}", icon=":material/edit:"):
                dialogs.open_dialog("edit-task", task_id=tid)
            if st.button(
                t("log_time"),
                key=f"log-{tid}",
                icon=":material/more_time:",
                help=t("log_time_help"),
            ):
                dialogs.open_dialog("log-time", task_id=tid)
            if (
                task["status"] not in FINISHED
                and not timer_on
                and st.button(
                    t("timer_start"), key=f"start-{tid}", icon=":material/play_arrow:"
                )
            ):
                today_view.start(tid)


def task_list(
    tasks: list[api.Task],
    colors: dict[int, str],
    today: date,
    timer_on: bool,
    course_id: int | None = None,
    searching: bool = False,
) -> None:
    """Open tasks, then a line that unfolds the completed and past ones. A search
    shows those too: folded away, what it found would look missing."""

    def rows(some: list[api.Task]) -> None:
        for task in some:
            color = colors[task["course_id"]]
            task_row(task, color, today, timer_on, show_course=course_id is None)

    finished = [task for task in tasks if task["status"] in FINISHED]
    rows([task for task in tasks if task["status"] not in FINISHED])
    if not finished:
        return
    if searching:
        st.caption(t("finished_count", n=len(finished)))
        rows(finished)
        return
    if len(finished) == len(tasks):
        st.caption(t("nothing_open"))
    # A button and not an expander: Streamlit does not nest expanders.
    key = f"finished-{course_id or 'all'}"
    shown = st.session_state.get(f"show-{key}", False)
    fold = ":material/chevron_left:" if is_rtl() else ":material/chevron_right:"
    if st.button(
        t("finished_count", n=len(finished)),
        key=key,
        type="tertiary",
        icon=":material/expand_more:" if shown else fold,
    ):
        st.session_state[f"show-{key}"] = not shown
        st.rerun()
    if shown:
        rows(finished)


def calendar_button(tasks: list[api.Task]) -> None:
    """Quiet, above the list, and only when there is something to export."""
    if not calendar_view.upcoming(tasks):
        return
    if st.button(
        t("cal_open"),
        key="cal-open",
        type="tertiary",
        icon=":material/calendar_add_on:",
    ):
        dialogs.open_dialog("calendar")


def urgency_view(
    tasks: list[api.Task],
    courses: list[api.Course],
    colors: dict[int, str],
    today: date,
    timer_on: bool,
    searching: bool,
) -> None:
    if not courses:
        st.info(t("welcome"))
    elif not tasks:
        st.info(t("no_tasks"))
    task_list(tasks, colors, today, timer_on, searching=searching)


def course_card(
    group: api.CourseTasks,
    wanted: finding.Wanted,
    colors: dict[int, str],
    today: date,
    timer_on: bool,
) -> None:
    """One course with its tasks, so nothing needs a separate page. Its count is of
    all its open tasks, also when a filter shows only some."""
    course = group["course"]
    cid = course["id"]
    open_count = sum(task["status"] not in FINISHED for task in group["tasks"])
    with st.container(key=f"{colors[cid]}-head-{cid}"):
        st.markdown(f"#### {plain(course['name'])}")
    st.caption(
        t("open_tasks_one") if open_count == 1 else t("open_tasks_many", n=open_count)
    )
    # A row that wraps, rather than two fixed halves that cut "Edit course" short
    # in a narrow card.
    actions = st.container(horizontal=True, gap="medium")
    if actions.button(
        t("add_to_course"),
        key=f"course-add-{cid}",
        type="tertiary",
        icon=":material/add:",
    ):
        dialogs.open_dialog("add-task", course_id=cid)
    if actions.button(
        t("edit_course"),
        key=f"course-settings-{cid}",
        type="tertiary",
        icon=":material/tune:",
    ):
        dialogs.open_dialog("edit-course", course_id=cid)
    if group["tasks"]:
        shown = [task for task in group["tasks"] if wanted.fits(task)]
        task_list(shown, colors, today, timer_on, cid, bool(wanted.words))
    else:
        st.caption(f":gray[{t('no_tasks_yet')}]")


def course_grid(
    groups: list[api.CourseTasks],
    wanted: finding.Wanted,
    colors: dict[int, str],
    today: date,
    timer_on: bool,
) -> None:
    cards: list[api.CourseTasks | None] = [
        group
        for group in groups
        if any(wanted.fits(task) for task in group["tasks"])
        or (not group["tasks"] and wanted.shows_empty(group["course"]))
    ]
    if wanted == finding.Wanted():
        cards.append(None)  # the "+" card
    for start in range(0, len(cards), CARDS_PER_ROW):
        columns = st.columns(CARDS_PER_ROW)
        for column, group in zip(columns, cards[start : start + CARDS_PER_ROW]):
            with column, st.container(border=True, height="stretch"):
                if group is None:
                    # A large gold "+" fills the card (styled in streamlit_app.py);
                    # hovering shows what it does.
                    if st.button(
                        "+",
                        key="new-course",
                        type="tertiary",
                        help=t("add_new_course"),
                        width="stretch",
                    ):
                        dialogs.open_dialog("add-course")
                else:
                    course_card(group, wanted, colors, today, timer_on)
