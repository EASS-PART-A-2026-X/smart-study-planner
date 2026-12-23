"""Create a demo account with a full week to show, through the running API.

    uv run python scripts/demo_data.py                # backend at http://127.0.0.1:8000
    uv run python scripts/demo_data.py URL            # another address
    uv run python scripts/demo_data.py --start-over   # the demo account again, from today

The account is for local demos only, and everything in it is made up. Running it
again does nothing if the account already exists. --start-over deletes the courses
and tasks of the demo account only, and creates them again with fresh dates.
"""

import argparse
from datetime import date, timedelta

import httpx

DEMO_EMAIL = "demo@example.com"
DEMO_PASSWORD = "demo-planner-2026"

WEEKLY_HOURS = {
    "sunday": 3,
    "monday": 3,
    "tuesday": 4,
    "wednesday": 3,
    "thursday": 3,
    "friday": 2,
    "saturday": 2,
}

# course, title, type, days from today, time due, estimated hours, other fields
TASKS = [
    ("Automata", "Exercise 4: regular expressions", "homework", 3, "23:59", 4)
    + ({"status": "in_progress", "link": "https://example.com/automata/ex4"},),
    ("Automata", "Final exam", "exam", 30, "09:00", 20)
    + ({"location": "Building 2, room 104"},),
    ("Software Engineering", "Project: final version", "project", 12, "23:59", 14)
    + ({"notes": "Working app, tests and a recorded demo"},),
    ("Software Engineering", "Project: first version", "project", -6, "23:59", 8)
    + ({"status": "done"},),
    ("Statistics", "Quiz 2: probability", "online_quiz", 1, "18:00", 1, {}),
    ("Statistics", "Lab report", "submission", 5, "23:59", 3)
    + ({"notes": "Ask the TA about question 4"},),
    ("Linear Algebra", "Midterm exam", "exam", 9, "09:00", 10)
    + ({"location": "Building 5, room 12"},),
    # No estimate: the plan says so instead of guessing.
    ("Linear Algebra", "Exercise 6: eigenvalues", "homework", 8, "23:59", None, {}),
]
STUDIED = {"Exercise 4: regular expressions": 60}  # minutes, today


def clear(api: httpx.Client) -> None:
    """Delete the courses and tasks of the account that is logged in."""
    for task in api.get("/tasks").raise_for_status().json():
        api.delete(f"/tasks/{task['id']}").raise_for_status()
    for course in api.get("/courses").raise_for_status().json():
        api.delete(f"/courses/{course['id']}").raise_for_status()


def fill(api: httpx.Client) -> bool:
    """Courses, tasks, study time, free time and a plan. False: there is no plan,
    because the AI service did not answer."""
    today = date.today()
    courses: dict[str, int] = {}
    for name, title, kind, days, time, hours, more in TASKS:
        if name not in courses:
            answer = api.post("/courses", json={"name": name}).raise_for_status()
            courses[name] = answer.json()["id"]
        task = {
            "title": title,
            "course_id": courses[name],
            "type": kind,
            "due_at": f"{today + timedelta(days=days)}T{time}",
            "estimated_hours": hours,
        }
        saved = api.post("/tasks", json=task | more).raise_for_status().json()
        if minutes := STUDIED.get(title):
            session = {"task_id": saved["id"], "minutes": minutes}
            api.post("/study/sessions", json=session).raise_for_status()
    limits = {"weekly_hours": WEEKLY_HOURS, "blocked_dates": [], "note": ""}
    api.put("/constraints", json=limits).raise_for_status()
    answer = api.post("/plan")
    if answer.status_code in (502, 503):
        return False
    answer.raise_for_status()
    return True


def create(api: httpx.Client, start_over: bool = False) -> str:
    """Make the demo account ready, and say in a sentence what was done."""
    account = {"email": DEMO_EMAIL, "password": DEMO_PASSWORD}
    signed_up = api.post("/auth/signup", json=account)
    exists = signed_up.status_code == 409
    if not exists:
        signed_up.raise_for_status()
    elif not start_over:
        return f"{DEMO_EMAIL} already exists; nothing to do."
    token = api.post("/auth/login", json=account).raise_for_status()
    api.headers["Authorization"] = f"Bearer {token.json()['access_token']}"
    if exists:
        clear(api)
    has_plan = fill(api)
    done = f"{DEMO_EMAIL} is ready, with {len(TASKS)} tasks"
    if has_plan:
        return f"{done} and a weekly plan."
    return f"{done} but no plan: the AI service did not answer."


def main() -> None:
    parser = argparse.ArgumentParser(description="Create the demo account.")
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--start-over",
        action="store_true",
        help="delete the demo account's courses and tasks, and create them again",
    )
    options = parser.parse_args()
    # Long, because the backend tries an AI service that is down three times.
    with httpx.Client(base_url=options.url, timeout=100) as api:
        print(create(api, options.start_over))


if __name__ == "__main__":
    main()
