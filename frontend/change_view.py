"""Changing the free study time in the user's own words.

Two steps in one dialog. First the user's text; then the exact changes it was
understood as, each with the words it comes from. The user unticks or corrects them,
and only then is the free time saved. The study plan is never rebuilt from here.
"""

from datetime import date, timedelta

import streamlit as st

import account
import api
import dialogs
from labels import plain
from texts import day_label, duration, error_message, t

MAX_TEXT = 500  # the backend's limit
# The Israeli week, from Sunday.
WEEK = ("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")


def state() -> dict:
    return st.session_state.setdefault(
        "change", {"run": 0, "text": "", "proposal": None, "now": None, "moved": False}
    )


def open_window() -> None:
    """Start from the text: an old proposal may no longer fit the day or the hours."""
    state()["proposal"] = None
    dialogs.open_dialog("change-hours")


def window(has_plan: bool) -> None:
    proposal = state()["proposal"]
    if proposal and proposal["changes"]:
        review(proposal, has_plan)
    else:
        describe(proposal)


def describe(proposal: api.ChangeProposal | None) -> None:
    """Step 1: the text. An answer without any change is explained here."""
    memory = state()
    # A form sends the text together with the click, so neither can be lost.
    with st.form("change-form", border=False):
        text = st.text_area(
            t("change_text"),
            memory["text"],
            max_chars=MAX_TEXT,
            placeholder=t("change_placeholder"),
            help=t("change_help"),
            key="change-text",
        )
        asked = st.form_submit_button(
            t("change_find"), type="primary", key="change-find", width="stretch"
        )
    if not asked:
        if proposal:
            st.info(t("change_cannot" if proposal["not_covered"] else "change_none"))
        return
    memory["text"], memory["proposal"] = text, None
    if not text.strip():
        st.warning(t("change_need_text"))
        return
    backend = account.backend()
    try:
        with st.spinner(t("change_reading")):
            memory["proposal"] = backend.suggest_change(text)
            memory["now"] = backend.get_constraints()
    except api.NotLoggedIn:
        account.end_session("session_ended")
    except api.BackendError as exc:
        memory["proposal"] = None
        dialogs.show_ai_error(exc, "change_failed", "change_failed_bad")
    else:
        memory["run"] += 1  # new widget keys, so earlier corrections do not return
        memory["moved"] = False
        st.rerun()


def apply(limits: dict, change: dict) -> dict:
    """The free time after one change. The backend checks the result when saving."""
    hours, blocked = dict(limits["weekly_hours"]), set(limits["blocked_dates"])
    if change["kind"] == "weekly_hours":
        hours[change["weekday"]] = change["hours"]
    elif change["kind"] == "block":
        blocked.update(change["dates"])
    else:
        blocked.difference_update(change["dates"])
    return limits | {"weekly_hours": hours, "blocked_dates": sorted(blocked)}


def in_words(change: dict, limits: dict) -> str:
    """Exactly what will change, given the free time before it."""
    if change["kind"] == "weekly_hours":
        return t(
            "change_hours",
            day=t(f"day_{change['weekday']}"),
            new=duration(change["hours"]),
            old=duration(limits["weekly_hours"][change["weekday"]]),
        )
    days = [date.fromisoformat(day) for day in change["dates"]]
    if len(days) > 1 and days == days_between(days[0], days[-1]):
        ends = {"first": day_label(days[0]), "last": day_label(days[-1])}
        return t(f"change_{change['kind']}_range", **ends)
    return t(f"change_{change['kind']}", days=", ".join(map(day_label, days)))


def days_between(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def corrected(change: dict, key: str) -> dict | None:
    """The change as the user corrected it; None while its dates make no sense."""
    left, right = st.columns(2)
    if change["kind"] == "weekly_hours":
        names = {day: t(f"day_{day}") for day in WEEK}
        weekday = left.selectbox(
            t("change_weekday"),
            WEEK,
            index=WEEK.index(change["weekday"]),
            format_func=names.get,
            key=f"{key}-weekday",
        )
        hours = right.number_input(
            t("hours_field"),
            min_value=0.0,
            max_value=16.0,
            value=float(change["hours"]),
            step=0.5,
            format="%.1f",
            key=f"{key}-hours",
        )
        return change | {"weekday": weekday, "hours": hours}
    ends = [date.fromisoformat(change["dates"][i]) for i in (0, -1)]
    first, last = (
        column.date_input(
            t(label),
            day,
            min_value=min(date.today(), day),
            format="DD/MM/YYYY",
            key=f"{key}-{label}",
        )
        for column, label, day in zip(
            (left, right), ("change_first", "change_last"), ends
        )
    )
    if [first, last] == ends:
        return change
    if first is None or last is None or not 0 <= (last - first).days < 366:
        st.warning(t("change_bad_dates"))
        return None
    return change | {"dates": [day.isoformat() for day in days_between(first, last)]}


def review(proposal: api.ChangeProposal, has_plan: bool) -> None:
    """Step 2: what was understood. Nothing is saved before the button at the end."""
    memory = state()
    if memory["moved"]:
        st.warning(t("change_moved"))
    if proposal["not_covered"]:
        st.warning(t("change_partly"))
    st.caption(t("change_understood"))
    now = result = {
        k: memory["now"][k] for k in ("weekly_hours", "blocked_dates", "note")
    }
    ticked, wrong = 0, False
    for n, suggested in enumerate(proposal["changes"]):
        key = f"change-{memory['run']}-{n}"
        with st.container(key=f"{key}-item", gap="xxsmall"):
            top = st.container(gap="xxsmall")
            with st.expander(t("change_correct")):
                change = corrected(suggested, key)
            label = in_words(change or suggested, result)
            if top.checkbox(f"**{label}**", True, key=f"{key}-on"):
                ticked += 1
                wrong = wrong or change is None
                result = apply(result, change or suggested)
            top.caption(t("change_quote", quote=plain(suggested["quote"])))
            for flag in suggested["flags"] if change == suggested else ():
                top.markdown(f":yellow[:small[{t(f'change_{flag}')}]]")
    if has_plan:
        st.caption(t("change_plan_stays"))
    if not ticked:
        label = t("change_save_none")
    elif result == now:
        label = t("change_save_same")
    else:
        label = t("change_save_one") if ticked == 1 else t("change_save_many", n=ticked)
    if st.button(
        label,
        type="primary",
        key="change-save",
        width="stretch",
        disabled=wrong or not ticked or result == now,
    ):
        save(now, result, has_plan)
    if st.button(t("change_reword"), key="change-reword", type="tertiary"):
        memory["proposal"] = None
        st.rerun()


def save(before: dict, after: dict, has_plan: bool) -> None:
    """Save, unless the free time is no longer what the user was shown."""
    memory = state()
    backend = account.backend()
    try:
        fresh = backend.get_constraints()
        if any(fresh[k] != before[k] for k in before):
            memory["now"], memory["moved"] = fresh, True
            st.rerun()
        backend.save_constraints(after)
    except api.NotLoggedIn:
        account.end_session("session_ended")
    except api.BackendError as exc:
        st.error(error_message(exc))
    else:
        del st.session_state["change"]
        dialogs.notify(t("change_saved_plan" if has_plan else "hours_saved"))
