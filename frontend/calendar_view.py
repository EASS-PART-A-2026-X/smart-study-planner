"""Exporting exams and deadlines as a calendar file (.ics).

The backend makes the file. This window chooses what goes into it, and says that it is
a copy made once: a calendar does not follow later changes in the app.
"""

from datetime import datetime

import streamlit as st

import account
import api
from labels import FINISHED, TYPES
from texts import error_message, t

# Homework is frequent and small, so it is left out unless asked for (the backend's
# own default too).
LEFT_OUT = "homework"


def upcoming(tasks: list[api.Task]) -> list[str]:
    """The types with unfinished work still ahead, which is what can be exported."""
    now = datetime.now()
    ahead = {
        task["type"]
        for task in tasks
        if task["status"] not in FINISHED
        and datetime.fromisoformat(task["due_at"]) >= now
    }
    return [kind for kind in TYPES if kind in ahead]


def window(tasks: list[api.Task]) -> None:
    kinds = upcoming(tasks)
    st.caption(t("cal_intro"))
    chosen = [
        kind
        for kind in kinds
        if st.checkbox(
            t(f"cal_{kind}"), kind != LEFT_OUT or kinds == [kind], key=f"cal-{kind}"
        )
    ]
    content = b""
    if chosen:
        try:
            content = account.backend().calendar_file(chosen)
        except api.NotLoggedIn:
            account.end_session("session_ended")
        except api.BackendError as exc:
            # Its last item was finished, or its time came, since the page was drawn.
            gone = exc.code == "not_found"
            st.error(t("cal_nothing") if gone else error_message(exc))
    count = content.splitlines().count(b"BEGIN:VEVENT")
    st.markdown(t("cal_once"))
    if not chosen:
        label = t("cal_none")
    else:
        label = t("cal_download_one") if count == 1 else t("cal_download", n=count)
    # The file is ready before the click, so a failure shows here and not in the
    # browser's downloads. "ignore" keeps the window open, with the steps below.
    st.download_button(
        label,
        content,
        file_name="study-planner.ics",
        mime="text/calendar",
        key="cal-download",
        type="primary",
        icon=":material/download:",
        width="stretch",
        disabled=not count,
        on_click="ignore",
    )
    with st.expander(t("cal_how")):
        st.markdown(t("cal_steps"))
