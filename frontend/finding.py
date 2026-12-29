"""Finding tasks: a search and two filters above the list, in both views.

Everything is matched here, on the tasks the page has already loaded, so the order
stays the backend's. The view and the filters are saved to the account; the search
text is not.
"""

import unicodedata
from typing import NamedTuple

import streamlit as st

import account
import api
from labels import TYPES, plain, type_name
from texts import t

TEXT = "find-text"

# The same mark typed on different keyboards: תרגיל ב' and תרגיל ב׳.
SAME_MARKS = str.maketrans({"׳": "'", "’": "'", "״": '"', "“": '"', "”": '"', "־": "-"})


def simple(text: str) -> str:
    """Without upper case, accents and vowel points, so "resume" finds "Résumé"."""
    letters = unicodedata.normalize("NFKD", text.translate(SAME_MARKS))
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


class Wanted(NamedTuple):
    words: tuple[str, ...] = ()
    courses: frozenset[int] = frozenset()  # empty: every course
    kinds: frozenset[str] = frozenset()  # empty: every type

    def fits(self, task: api.Task) -> bool:
        """Every word is in the title, the course name or the user's own name for the
        type, and the filters agree."""
        own_type = task.get("custom_type") or ""
        text = simple(f"{task['title']}\n{task['course']['name']}\n{own_type}")
        return (
            all(word in text for word in self.words)
            and (not self.courses or task["course_id"] in self.courses)
            and (not self.kinds or task["type"] in self.kinds)
        )

    def shows_empty(self, course: api.Course) -> bool:
        """Whether a course with no tasks belongs in what was asked for."""
        name = simple(course["name"])
        return (
            not self.kinds
            and all(word in name for word in self.words)
            and (not self.courses or course["id"] in self.courses)
        )


# The chosen filters are kept here and not in their widgets. Those are drawn only while
# their window is open: a value set from here does not reach the browser until then, and
# it would send the old choice again. So a change from here also gives them new keys.


def restore() -> None:
    """Once per login: the view and the filters of the last visit."""
    if "filters" not in st.session_state:
        saved = account.backend().get_task_view()
        st.session_state["last-view"] = saved["view"]
        st.session_state["filters"] = {
            "courses": saved["course_ids"],
            "types": [kind for kind in saved["types"] if kind in TYPES],
        }


def save() -> None:
    try:
        account.backend().save_task_view(
            {
                "view": st.session_state["last-view"],
                "course_ids": chosen()["courses"],
                "types": chosen()["types"],
            }
        )
    except api.BackendError:
        pass  # this page still shows the choice; only the next login will not


def view_switch(views: dict[str, str], options: list[str]) -> None:
    """By course | By due date. `views` holds the name of each one's text."""

    def changed() -> None:
        # Clicking the selected option again clears it: keep the view.
        if picked := st.session_state["view"]:
            st.session_state["last-view"] = picked
            save()
        else:
            st.session_state["view"] = st.session_state["last-view"]

    # Not drawn on the plan's page, and Streamlit forgets it then.
    st.session_state.setdefault("view", st.session_state["last-view"])
    st.segmented_control(
        t("view"),
        options,
        format_func=lambda code: t(views[code]),
        key="view",
        label_visibility="collapsed",
        width="content",
        on_change=changed,
    )


def chosen() -> dict[str, list]:
    return st.session_state["filters"]


def set_chosen(courses: list[int], types: list[str]) -> None:
    st.session_state["filters"] = {"courses": courses, "types": types}
    st.session_state["filters-round"] = st.session_state.get("filters-round", 0) + 1


def clear() -> None:
    st.session_state[TEXT] = ""
    set_chosen([], [])
    save()


def _pills(name: str, label: str, options: list, in_words) -> None:
    key = f"find-{name}-{st.session_state.get('filters-round', 0)}"

    def changed() -> None:
        chosen()[name] = list(st.session_state[key])
        save()

    st.pills(
        label,
        options,
        default=chosen()[name],
        selection_mode="multi",
        format_func=in_words,
        key=key,
        on_change=changed,
    )


def bar(courses: list[api.Course]) -> Wanted:
    """The search field, with the filters behind one quiet button."""
    names = {course["id"]: course["name"] for course in courses}
    # A chosen course may have been deleted since; Streamlit fails on an unknown option.
    known = [cid for cid in chosen()["courses"] if cid in names]
    if known != chosen()["courses"]:
        set_chosen(known, chosen()["types"])
    with st.container(
        key="find", horizontal=True, vertical_alignment="center", gap="small"
    ):
        text = st.text_input(
            t("find"),
            key=TEXT,
            max_chars=100,
            placeholder=t("find"),
            icon=":material/search:",
            label_visibility="collapsed",
        )
        count = sum(len(values) for values in chosen().values())
        label = t("filters_on", n=count) if count else t("filters")
        with st.popover(label, icon=":material/tune:", type="tertiary", key="filters"):
            _pills("courses", t("course"), list(names), lambda cid: plain(names[cid]))
            _pills("types", t("type"), TYPES, type_name)
    return Wanted(
        tuple(simple(text).split()),
        frozenset(chosen()["courses"]),
        frozenset(chosen()["types"]),
    )


def summary(found: int, total: int) -> None:
    """How much of the list is shown, with the one way back to all of it."""
    with st.container(
        key="found", horizontal=True, vertical_alignment="center", gap="small"
    ):
        words = t("found", n=found, total=total) if found else t("found_none")
        st.markdown(words, width="content")
        st.button(t("find_clear"), key="find-clear", type="tertiary", on_click=clear)
