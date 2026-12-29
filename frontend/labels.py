"""How tasks are put into words: names, icons and due dates, in the user's language."""

import string
from datetime import date, datetime

import api
from texts import date_time, t

TYPES = ["exam", "submission", "online_quiz", "homework", "project", "other"]
STATUSES = ["todo", "in_progress", "done"]
FINISHED = ("done", "past")  # no more work needed: sorted last, folded away

# One very light pastel per course, the same on every screen. After eight courses they repeat.
COURSE_COLORS = [
    "#FCE4EC",  # pink
    "#DFF0FA",  # light blue
    "#FDF3D0",  # yellow
    "#E2F4E9",  # mint
    "#ECE7F9",  # lavender
    "#FEE9DA",  # peach
    "#DEF2F2",  # aqua
    "#F5E6F5",  # lilac
]

# Every ASCII punctuation mark, prefixed with a backslash.
MARKDOWN_ESCAPES = str.maketrans({c: "\\" + c for c in string.punctuation})


def plain(text: str) -> str:
    """Escape Markdown so user text is shown, not interpreted."""
    return text.translate(MARKDOWN_ESCAPES)


def course_colors(courses: list[api.Course]) -> dict[int, str]:
    """A color name ("c0", "c1"...) for each course id, in the order the courses
    were added, so a new course never changes the colors of the others."""
    ids = sorted(course["id"] for course in courses)
    return {cid: f"c{n % len(COURSE_COLORS)}" for n, cid in enumerate(ids)}


def color_css() -> str:
    """--course holds the color inside anything keyed or classed with its name."""
    return "\n".join(
        f'.{name}, [class*="st-key-{name}-"] {{ --course: {color}; }}'
        for name, color in [
            *((f"c{n}", color) for n, color in enumerate(COURSE_COLORS)),
            ("cx", "#F6F3EC"),  # a course that no longer has this name
        ]
    )


def type_name(code: str) -> str:
    return t(f"type_{code}")


def task_type_name(task: api.Task) -> str:
    """The user's own name for the type, if they gave one. May hold Markdown."""
    return task.get("custom_type") or type_name(task["type"])


def status_name(code: str) -> str:
    return t(f"status_{code}")


def is_link(text: str) -> bool:
    return text.startswith(("http://", "https://"))


def when(task: api.Task) -> str:
    return date_time(datetime.fromisoformat(task["due_at"]))


def countdown(task: api.Task, today: date) -> str:
    """How soon the task is due, in words, coloured by urgency."""
    if task["status"] == "done":
        return f":gray[{t('due_done')}]"
    if task["status"] == "past":  # an exam whose date has passed
        return f":gray[{t('due_past')}]"
    days = (datetime.fromisoformat(task["due_at"]).date() - today).days
    if days == -1:
        return f":red[{t('overdue_one')}]"
    if days < 0:
        return f":red[{t('overdue_many', n=-days)}]"
    if days == 0:
        return f":yellow[**{t('due_today')}**]"
    if days == 1:
        return f":yellow[**{t('due_tomorrow')}**]"
    return f":gray[{t('due_in_days', n=days)}]"
