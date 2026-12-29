"""The import window: tasks and exams from a pasted text or a PDF.

Two steps in one dialog. First the text, and the day it was written; then the items
found in it, each with the sentence it comes from. The user edits and ticks them,
and only then are they saved, all of them or none.
"""

import html
from datetime import date, datetime, time

import streamlit as st

import account
import api
import dialogs
from labels import TYPES, plain, type_name
from texts import day_label, error_message, is_rtl, separator, t

MAX_TEXT = 200_000  # the backend's limits
MAX_PDF_MB = 5
# Doubtful items start unticked: they are most likely not wanted.
UNLIKELY = {"may_exist", "unchanged", "in_the_past"}
CHECK_DATE = ("relative_date", "check_date")


def state() -> dict:
    """What the window remembers while it is open or closed by mistake."""
    return st.session_state.setdefault(
        "import",
        {"run": 0, "kind": "text", "text": "", "day": date.today(), "found": None},
    )


def found(preview: api.ImportPreview) -> None:
    memory = state()
    memory["found"] = preview
    memory["run"] += 1  # new widget keys, so edits of an earlier text do not return
    memory["repeated"] = {}  # by item: the values the backend called a duplicate
    st.rerun()


def source() -> None:
    """Step 1: the text or the file, and the day dates are counted from."""
    memory = state()
    kinds = {"text": "import_paste", "pdf": "import_pdf"}
    kind = st.segmented_control(
        t("import_source"),
        list(reversed(kinds)) if is_rtl() else list(kinds),
        default=memory["kind"],
        format_func=lambda code: t(kinds[code]),
        key="import-kind",
        label_visibility="collapsed",
    )
    kind = memory["kind"] = kind or "text"  # clicking the chosen one again clears it
    text, file = "", None
    if kind == "pdf":
        file = st.file_uploader(
            t("import_file"),
            type="pdf",
            max_upload_size=MAX_PDF_MB,
            key="import-file",
        )
    else:
        text = st.text_area(
            t("import_text"),
            memory["text"],
            height=220,
            max_chars=MAX_TEXT,
            placeholder=t("import_placeholder"),
            key="import-text",
        )
        memory["text"] = text  # kept for "Another text" and after a failure
    written_on = st.date_input(
        t("written_on"),
        memory["day"],
        format="DD/MM/YYYY",
        help=t("written_on_help"),
        key="import-date",
    )
    if written_on is not None:
        memory["day"] = written_on
    # A file's name shows before the file has arrived; a click until then would be lost.
    if not st.button(
        t("import_find"),
        type="primary",
        key="import-find",
        width="stretch",
        disabled=kind == "pdf" and file is None,
    ):
        return
    if kind == "text" and not text.strip():
        st.warning(t("import_need_text"))
        return
    if written_on is None:
        st.warning(t("import_need_day"))
        return
    try:
        with st.spinner(t("import_reading")):
            backend = account.backend()
            if file is not None:
                preview = backend.import_pdf(file.getvalue(), written_on)
            else:
                preview = backend.import_text(text, written_on)
    except api.BackendError as exc:
        dialogs.show_ai_error(exc, "import_failed", "import_failed_bad")
    else:
        found(preview)


def tags(names: list[str], warnings: list[str]) -> str:
    """Short facts, then what to check."""
    return '<div class="tags">' + "".join(
        f'<span class="tag{extra}">{html.escape(text)}</span>'
        for extra, texts in (("", names), (" warn", warnings))
        for text in texts
    ) + "</div>"  # fmt: skip


class Places:
    """Where each field of an item goes: a missing one in plain sight, so it can be
    filled in at once, and the others under "Edit details"."""

    def __init__(self, needs: set[str]) -> None:
        self.needs = needs
        self.head = st.container(gap="xxsmall")
        self.missing = st.container(horizontal=True) if needs else None
        self.details = st.expander(t("import_edit"))

    def pair(self, first: str, second: str) -> tuple:
        """Two fields side by side, each by what is missing without it."""
        columns = self.details.columns(2) if {first, second} - self.needs else ()
        return tuple(
            self.missing if need in self.needs else columns[n]
            for n, need in enumerate((first, second))
        )


def when_fields(places: Places, key: str, item: dict, usual: time | None) -> tuple:
    day_place, time_place = places.pair("no_date", "no_time")
    day = day_place.date_input(
        t("date"),
        date.fromisoformat(item["date"]) if item["date"] else None,
        format="DD/MM/YYYY",
        key=f"{key}-date",
    )
    at = time_place.time_input(
        t("time"),
        time.fromisoformat(item["time"]) if item["time"] else usual,
        step=60,
        key=f"{key}-time",
    )
    return day, at


def day_words(item: dict, day: date) -> str:
    """The day, with its year when the text gave none and it was assumed."""
    assumed = "assumed_year" in item["review"]
    return f"{day_label(day)} {day.year}" if assumed else day_label(day)


def to_check(
    item: dict, day: date | None, at: time | None, usual: time | None
) -> list[str]:
    """What still needs a look, given the values as they are now."""
    review, notes = item["review"], []
    if day is None:
        notes.append("no_date")
        if "check_date" in review:  # the text has one that was not read
            notes.append("date_in_text")
    elif day.isoformat() == item["date"]:  # a date the user changed is theirs
        notes += [flag for flag in CHECK_DATE if flag in review]
    if day and day < date.today():
        notes.append("in_the_past")
    if at is None:
        notes.append("no_time")
        if "check_time" in review:
            notes.append("time_in_text")
    elif not item["time"]:
        # The time shown is a usual one, not the text's, until the user changes it.
        if "check_time" in review and at == usual:
            notes.append("time_in_text")
        elif item["task"] is None and at == time(23, 59):
            notes.append("usual_time")
    elif at == time.fromisoformat(item["time"]) and "check_time" in review:
        notes.append("check_time")
    return notes


def identity(body: dict, day: date | None) -> tuple:
    """What makes a new item look like a saved task."""
    return body["title"], body["type"], body["course_id"], day


def may_exist(n: int, item: dict, body: dict, day: date | None) -> bool:
    """Whether a similar task is saved in the course chosen now. The backend decides
    what is similar: in the preview for the item as it was found, and when saving for
    an item the user edited."""
    now = identity(body, day)
    as_found = identity(
        {**item, "course_id": body["course_id"]},
        date.fromisoformat(item["date"]) if item["date"] else None,
    )
    return (now == as_found and body["course_id"] in item["exists_in"]) or (
        state()["repeated"].get(n) == now
    )


def new_fields(
    places: Places, key: str, n: int, item: dict, names: dict[int, str]
) -> tuple[dict, list[str], list[str]]:
    """The editable values of a new task, what to check in them, and its facts."""
    title = places.details.text_input(
        t("title"), item["title"], max_chars=200, key=f"{key}-title"
    )
    type_place, course_place = places.pair("type", "no_course")
    task_type = type_place.selectbox(
        t("type"),
        TYPES,
        index=TYPES.index(item["type"]),
        format_func=type_name,
        key=f"{key}-type",
    )
    course_id = course_place.selectbox(
        t("course"),
        list(names),
        index=list(names).index(item["course_id"])
        if item["course_id"] in names
        else None,
        format_func=names.get,
        placeholder=t("choose_course"),
        key=f"{key}-course",
    )
    # A deadline without a time is the end of that day, as when adding a task. An
    # exam's time is never assumed: a wrong one could make somebody miss it.
    usual = None if item["type"] == "exam" else time(23, 59)
    day, at = when_fields(places, key, item, usual)
    body = {"title": title.strip(), "type": task_type, "course_id": course_id}
    if task_type == "other":
        body["custom_type"] = dialogs.custom_type_field(places.details, key)
    if task_type == "exam":
        body["location"] = dialogs.or_none(
            places.details.text_input(
                t("location"),
                item["location"] or "",
                max_chars=200,
                key=f"{key}-location",
            )
        )
    body["due_at"] = datetime.combine(day, at).isoformat() if day and at else None
    notes = to_check(item, day, at, usual)
    if may_exist(n, item, body, day):
        notes.append("may_exist")
        body["duplicate_ok"] = True  # sent only if the user ticks it, seeing the tag
    if course_id is None:
        notes.insert(0, "no_course")
    if not body["title"]:
        notes.insert(0, "no_title")
    kind = body.get("custom_type") or type_name(task_type)
    facts = [names.get(course_id), kind, day and day_words(item, day)]
    facts += [at and f"{at:%H:%M}", body.get("location")]
    return body, notes, [fact for fact in facts if fact]


def moved_fields(
    places: Places, key: str, item: dict
) -> tuple[dict, list[str], list[str]]:
    """An existing task whose date moved: only its date and time change."""
    task = item["task"]
    was = datetime.fromisoformat(task["due_at"])
    day, at = when_fields(places, key, item, was.time())
    due = datetime.combine(day, at) if day and at else None
    facts = [task["course"]["name"]]
    if due:
        # The times matter only when the day stays the same.
        same_day = due.date() == was.date()
        new, old = day_words(item, due.date()), day_label(was.date())
        if same_day:
            new, old = f"{new}, {due:%H:%M}", f"{old}, {was:%H:%M}"
        facts.append(t("moved_to", new=new, old=old))
    body = {"task_id": task["id"], "due_at": due.isoformat() if due else None}
    notes = to_check(item, day, at, was.time())
    if due == was:
        notes.append("unchanged")
    return body, notes, facts


MISSING = {"no_title", "no_course", "no_date", "no_time"}


def item_row(n: int, item: dict, names: dict[int, str]) -> tuple[bool, dict, bool]:
    """One item found. Returns whether it is ticked, its values, and if any is missing."""
    key = f"import-{state()['run']}-{n}"
    needs = MISSING & set(item["review"])
    if item["task"] or item["type"] != "exam":
        needs -= {"no_time"}  # it has a usual value
    with st.container(key=f"{key}-item"):
        places = Places(needs)
        if item["task"]:
            body, notes, facts = moved_fields(places, key, item)
        else:
            body, notes, facts = new_fields(places, key, n, item, names)
        # Drawn last, so it shows the edited values, but placed first.
        # A doubtful item starts unticked, also when a choice made here (its course,
        # its date) makes it doubtful, and is ticked again when the doubt is gone.
        # In between the tick is the user's. Each case has its own checkbox: changing
        # the value of one would be undone by a click made before it is redrawn.
        doubt = bool(UNLIKELY & set(notes))
        with places.head:
            title = item["task"]["title"] if item["task"] else body["title"]
            ticked = st.checkbox(
                f"**{plain(title)}**" if title else t("title"),
                value=not doubt,
                key=f"{key}-anyway" if doubt else f"{key}-on",
            )
            st.html(tags(facts, [t(f"check_{note}") for note in notes]))
            st.caption(f"“{plain(item['quote'])}”")
    return ticked, body, bool(MISSING & set(notes))


def results(courses: list[api.Course]) -> None:
    """Step 2: check, edit and save what was found."""
    preview = state()["found"]
    items = preview["suggestions"]
    names = {course["id"]: course["name"] for course in courses}
    if not items:
        st.info(t("import_nothing"))
    else:
        st.markdown(
            t("import_found_one") if len(items) == 1
            else t("import_found_many", n=len(items))
        )  # fmt: skip
    if preview["partly_read"]:
        st.caption(t("import_partly"))
    create, move, incomplete = {}, [], []
    for n, item in enumerate(items):
        ticked, body, missing = item_row(n, item, names)
        if not ticked:
            continue
        if missing:
            incomplete.append(body.get("title") or t("untitled"))
        if item["task"]:
            move.append(body)
        else:
            create[n] = body
    count = len(create) + len(move)
    label = {0: "import_save_none", 1: "import_save_one"}.get(count, "import_save_many")
    if titles := state().pop("refused", None):
        st.warning(t("import_repeated", titles=titles))
    if items and st.button(
        t(label, n=count),
        type="primary",
        key="import-save",
        width="stretch",
        disabled=not count,
    ):
        save(create, move, incomplete)
    if st.button(t("import_again"), key="import-again", type="tertiary"):
        state()["found"] = None
        st.rerun()


def save(create: dict[int, dict], move: list[dict], incomplete: list[str]) -> None:
    if incomplete:
        listed = separator().join(plain(title) for title in incomplete)
        st.warning(t("import_incomplete", titles=listed))
        return
    try:
        saved = account.backend().confirm_import(list(create.values()), move)
    except api.BackendError as exc:
        if exc.code == "repeated":
            refuse([list(create)[place] for place in exc.details["repeated"]], create)
        st.error(error_message(exc))
        return
    del st.session_state["import"]
    dialogs.notify(
        t("import_saved_one") if len(saved) == 1
        else t("import_saved_many", n=len(saved))
    )  # fmt: skip


def refuse(repeated: list[int], create: dict[int, dict]) -> None:
    """Mark the items the backend called likely duplicates, and draw them again."""
    memory = state()
    for n in repeated:
        day = datetime.fromisoformat(create[n]["due_at"]).date()
        memory["repeated"][n] = identity(create[n], day)
    memory["refused"] = separator().join(plain(create[n]["title"]) for n in repeated)
    st.rerun()


def window(courses: list[api.Course]) -> None:
    if not courses:
        st.info(t("need_course_first"))
    elif state()["found"] is None:
        source()
    else:
        results(courses)
