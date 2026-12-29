# Smart Study Planner

One place for a student to collect every exam, assignment and project across all courses:
what is due, when, how long it will take, and where the work lives.
Tasks can be viewed in one list by urgency, or grouped by course.
From the student's own free hours and due dates it builds a weekly study plan: an AI model may arrange the week, and code checks every plan before it is saved.

**How it works, in one sentence:** after a student adds a task and asks for a plan, study time for it appears in the week, never beyond their free hours and never on the due day; afterwards the task and the plan are still there, also after a restart.

The repository holds three services:

- `backend/`: a FastAPI service with SQLite storage (the API below)
- `frontend/`: a Streamlit page in the browser that talks to the backend over HTTP
- `ai-service/`: a FastAPI service with a Pydantic AI agent that builds a study plan; it stores nothing, and only the backend calls it (see [AI service](#ai-service))

## Quick start

With [Docker Desktop](https://docs.docker.com/get-started/get-docker/) running, one command starts everything, with no key and no settings file:

```bash
docker compose up --build --wait
```

Open http://localhost:8501 and log in to the [demo account](#demo-account), or sign up. More in the [runbook](#runbook) and in [Docker Compose](#docker-compose).

### Without Docker

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/). Run each service in its own terminal:

```bash
cd backend
uv run fastapi dev app/main.py
```

```bash
cd ai-service
uv run fastapi dev --port 8001
```

```bash
cd frontend
uv run streamlit run main.py
```

Open http://localhost:8501 for the app, or http://localhost:8000/docs for the API documentation.

## Docker Compose

`docker-compose.yml` runs the three services, each from its own image and as a user without root rights.

```text
browser -> frontend :8501 -> backend :8000 -> ai-service (not published)
                               |
                          planner-data (volume)
```

- Each service has a health check, and starts only once the one it needs is healthy.
- `demo-data` runs once, creates the [demo account](#demo-account) if it is missing, and exits. `Exited (0)` is its normal state.
- The frontend and the backend are published on `127.0.0.1` only. The AI service has no published port: only the other containers can reach it.
- The database lives in the named volume `planner-data`, separate from `backend/data/app.db`, which the services use when they run without Docker.
- A `.env` file at the repository root is optional and is given to the AI service; the backend gets only its two `POSTHOG` settings (see `.env.example`). For an Ollama running on this computer, use `OLLAMA_BASE_URL=http://host.docker.internal:11434/v1`: inside a container, `localhost` is the container itself.

| To | Run |
|---|---|
| see what is running | `docker compose ps -a` |
| read a service's logs | `docker compose logs backend` |
| stop, and keep the data | `docker compose down` |
| start again after a code change | `docker compose up --build --wait` |
| delete all the data, permanently | `docker compose down --volumes` |

If a port is already taken, stop the services that run without Docker (or an older `planner` container) and start again.

### Check the running stack

```bash
python scripts/check_stack.py
```

needs only Python and Docker. With a throwaway account it checks that a plan is built through all the services, replaces every container and checks that the plan is still there, then stops the AI service and checks that a new plan answers `503` while the saved plan and the tasks keep working. It never deletes the volume. CI runs it on every pull request, followed by the [browser test](#end-to-end-test-in-a-real-browser).

## Hosting

The site is live on Railway: **<https://smartstudyplanner.up.railway.app/>**. [Hosting on Railway](docs/railway.md) lists the services, settings, plan limits, and what was and was not checked on the live site. To try the hosted setup on this computer, with 0.5 GB per service and no demo account:

```bash
docker compose -f deploy/compose.hosted.yml up --build --wait     # http://localhost:18501
python scripts/check_hosted.py --rehearsal                        # what must hold on a public site
docker compose -f deploy/compose.hosted.yml down                  # add --volumes to delete its data
```

## Runbook

Every command here was run on 2026-12-29 on a clean clone of `53a0f0b`, on Windows 11 with Docker Desktop, except the real-model run.

### Set up and run

Needs Docker Desktop, and free ports 8000 and 8501. No key and no settings file.

```bash
git clone https://github.com/EASS-PART-A-2026-X/smart-study-planner.git
cd smart-study-planner
docker compose up --build --wait
```

Open http://localhost:8501 and log in to the [demo account](#demo-account). The API documentation is at http://localhost:8000/docs. Settings are optional and listed in `.env.example`.

### Test

| What | Command |
|---|---|
| each service, with no key and no network | `uv run pytest` in `backend/`, `frontend/` and `ai-service/` |
| the running stack: persistence, and a stopped AI service | `python scripts/check_stack.py` |
| the product in a browser | see [End-to-end test](#end-to-end-test-in-a-real-browser) |

### Restart, reset, back up, restore, roll back

The data is one SQLite file, `/app/data/app.db`, in the volume `planner-data`. Only the backend opens it.

| To | Run | What happens to the data |
|---|---|---|
| restart | `docker compose down`, then `docker compose up --wait` | kept |
| reset | `docker compose down --volumes`, then `docker compose up --wait` | **deleted for good**; the demo account is created again |
| roll back the code | `git switch --detach <tag>`, then `docker compose up --build --wait` | kept as it is: older code does not bring older data back. Versions before 2026-12-29 cannot read a task of the type **Other**, and answer `500` to that account's task list until a newer version runs again |

**Back up.** The backend is stopped first, so that nothing is written during the copy:

```bash
docker compose stop backend
docker compose cp backend:/app/data/app.db backup.db
docker compose up --wait
```

`backup.db` holds every account, so keep it private. Git ignores it.

**Restore.** This replaces all the current data with the backup:

```bash
docker compose stop backend
docker compose cp backup.db backend:/app/data/app.db
docker compose run --rm --no-deps --user root backend chown appuser data/app.db
docker compose up --wait
```

Without the `chown` line the file belongs to root, the backend can only read it, and logging in answers `500`.

### When something fails

| What failed | Status | What the user sees | Who tries again |
|---|---|---|---|
| The AI service is stopped or too slow | 503 | `Couldn't create a new plan right now. Your previous plan is kept. Try again in a few minutes.` | the backend, 3 tries in all |
| The AI service's answer breaks the contract | 502 | `Couldn't use the new plan. Your previous plan is kept.` | nobody: the same answer would come back |
| The model is slow, over its budget, unreachable, or breaks the rules | 200 | a plan made by code; its details say `The plan was calculated by the planning rules, because ...` | the agent, at most twice, only for a broken rule |
| No model or no key is set up, and a text has to be read | 503, `AI is not set up` | `This feature isn't available here yet. The problem is not in your text, and nothing was saved. For now, you can fill in the details by hand.` | nobody: it would not help |
| The model's usage limit is reached, and a text has to be read | 503, `AI usage limit reached` | `The AI usage limit has been reached for now. The problem is not in your text, and nothing was saved. You can try again later, or fill in the details by hand.` | nobody: it would not help before the limit resets |
| The model's usage limit is reached, and a plan is made | 200 | a plan made by code, with `The AI usage limit has been reached for now, so the planning rules made it.` | nobody, as above |
| The AI service or its model does not answer, and a text has to be read | 503 | `Reading texts isn't working right now. The problem is not in your text, and nothing was saved. Try again in a few minutes.` | the backend, 3 tries in all, if the service itself did not answer |
| The model finds nothing reliable in a text to import | 502 | `Couldn't find reliable details in this text. Nothing was saved. Try a shorter part of it, or add the tasks by hand.` | the agent, as above |
| The backend is stopped | none | `Cannot reach the server. Check that it is running, then try again.` | nobody: the next click tries again |
| The login has expired | 401 | `Your session has ended. Please log in again.` | nobody |
| Invalid input | 422 | `Please fix: ...`, with the field and the reason | nobody |

A timeout does not prove that the work stopped: a model may still be answering after the service gave up on it. Trying again is safe, because the AI service stores nothing and the backend saves only the answer it accepts.

**Drill 1, the AI service.** Log in to the demo account, then:

```bash
docker compose stop ai-service
```

Open **Weekly study plan** and ask for a new plan. After about 15 seconds the message above appears and the saved plan stays. Tasks still work. Bring it back with `docker compose up --wait` and ask again.

**Drill 2, the backend.** `docker compose stop backend`, then click anything. After `docker compose up --wait` the next click loads the data, still logged in.

### Run with a real model (optional)

Without this, `AI_MODEL=test`: plans are made by the planning rules, and importing a text or describing a change says that the feature is not available, because the test model cannot read.

1. Copy `.env.example` to `.env`. Set `AI_MODEL`, for example `openai:<model-id>`, and uncomment that provider's key. Never commit the file: Git ignores it.
2. Run `docker compose up --wait`.
3. Build a plan. Its details say whether the model made it or the rules did, and why.

For Groq, the image includes the provider package. In the root `.env`, set:

```dotenv
AI_MODEL=groq:openai/gpt-oss-120b
GROQ_API_KEY=your-private-key
```

Create the key yourself at <https://console.groq.com/keys>; do not paste it into a
chat or commit it. Choose a model available to your account. After changing the
provider dependency or updating the image, rebuild the AI service:

```bash
docker compose up --build --wait ai-service
```

A passed healthcheck only proves the service is running. Try a synthetic text in
Import and a synthetic change of free time, and check the plan's source: a rules
fallback is not proof that the model answered. Provider usage can incur charges
or hit account limits. Keep the default `AI_MODEL=test` for offline tests.

One plan uses at most 5 requests and 20,000 tokens, and stops after 25 seconds (`AI_TIMEOUT_SECONDS`). The model is sent the titles, courses, dates, note and pasted text, so use made-up data with a provider that may keep it. One real model was measured, `groq:openai/gpt-oss-120b`: see [Evaluation](#evaluation).

On 2026-12-28 a free Groq key allowed 100 requests a day and 8,000 tokens a minute for this model. An import or a change takes one request, sometimes two or three, and a plan takes two. Starting the stack with an empty volume also uses about two, for the demo account's plan. After the limit, importing and describing a change say that the AI usage limit has been reached, and plans are made by the planning rules. The first refusal is final: it is not repeated and not waited for. No time is promised, because the app does not know when the limit resets.

### Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Bind for 127.0.0.1:8000 failed: port is already allocated` | another copy is running, with or without Docker | stop it, then start again |
| `demo-data` shows `Exited (0)` | it runs once and ends | nothing to fix |
| The code changed, the page did not | the old image is still used | `docker compose up --build --wait` |
| Logging in answers `500` after a restore; the log says `attempt to write a readonly database` | the restored file belongs to root | run the `chown` line above |
| Import and "Describe a change" never find anything | `AI_MODEL` is `test` | that is expected; see the real-model run |
| Every plan says it was made by the rules, because `the AI model could not be reached` | the provider did not answer | `docker compose logs ai-service` shows the provider's status and code, if it gave one |
| A message says that the AI usage limit has been reached | the provider refuses until its limit resets | the same log shows `status=429`, the provider's code and `retry_after`, the seconds it asked to wait: try again after that, or see the usage page of the provider |
| Anything else | | `docker compose ps -a`, then `docker compose logs <service>` |

## Accounts

Every student has an account and sees only their own courses and tasks.

- `POST /auth/signup` with `{"email", "password"}` (password: 8-128 characters) creates an account.
- `POST /auth/login` with the same body returns `{"access_token": "..."}`.
- Every `/courses` and `/tasks` request sends it as `Authorization: Bearer <token>`; without a valid token the answer is `401`.
- Another user's course or task answers `404`, as if it did not exist.
- Passwords are stored only as salted scrypt hashes; tokens are stored only as SHA-256 hashes and expire after 14 days.
- `POST /auth/logout` ends the session; `GET /auth/me` returns the logged-in user, and `PATCH /auth/me` with `{"language": "en" | "he"}` changes their interface language (default `en`).

In `/docs`, log in with `POST /auth/login`, copy the token, and paste it under **Authorize**.

### Demo account

Docker Compose creates it by itself. Without Docker, with the backend running, from `backend/`:

```bash
uv run python scripts/demo_data.py
```

creates `demo@example.com` (password in `scripts/demo_data.py`) with a full week to show: four courses, tasks of every type, free time, a weekly plan and an hour studied today. Everything in it is made up. Without the AI service the account is still created, only without a plan.

Running it again changes nothing. The dates count from the day it ran, so before a demo, start the account over:

```bash
uv run python scripts/demo_data.py --start-over                                                  # without Docker, from backend/
docker compose run --rm demo-data python scripts/demo_data.py http://backend:8000 --start-over   # with Docker Compose
```

This deletes the demo account's own courses and tasks and creates them again. Other accounts are not touched.

## Courses

A course has an `id` and a `name` (1-100 characters, unique ignoring upper/lower case).
Every task belongs to one course.

## Task model

| Field | Required | Notes |
|---|---|---|
| `title` | yes | 1-200 characters |
| `course_id` | yes | an existing course (see Courses); responses also include `course: {id, name}` |
| `type` | yes | `exam`, `submission`, `online_quiz`, `homework`, `project`, `other` |
| `custom_type` | no, **only for `other`** | the user's own name for the type, up to 40 characters, such as `Lab report`; changing the type clears it |
| `due_at` | yes | date and time, e.g. `2026-11-20T23:59`; stored as local time |
| `estimated_hours` | no | greater than 0 |
| `status` | no, **not for exams** | `todo` (default), `in_progress`, `done` |
| `link` | no, **not for exams** | URL or local path to the working files |
| `location` | no, **exams only** | where the exam takes place |
| `notes` | no | up to 2000 characters |

An exam's `status` is never sent: it is `todo` until the exam's date and time pass, then `past` (past, not done: the date passing does not mean the exam was taken).
Sending a field that does not fit the task's type returns `422`.
The type **Other** has a field to write what it is, and that name is shown in place of the type.

## API

| Method and path | Purpose | Success | Errors |
|---|---|---|---|
| `GET /health` | liveness check (no token needed) | 200 | |
| `POST /auth/signup` | create an account | 201 | 409 email taken, 422 |
| `POST /auth/login` | get a token | 200 | 401 wrong email or password |
| `POST /auth/logout` | end this session | 204 | 401 |
| `GET /auth/me` | the logged-in user, with their language | 200 | 401 |
| `PATCH /auth/me` | change the interface language (`en` or `he`) | 200 | 401, 422 |
| `GET /courses` | all courses by name | 200 | |
| `POST /courses` | create a course | 201 | 409 name taken, 422 |
| `PATCH /courses/{id}` | rename a course | 200 | 404, 409, 422 |
| `DELETE /courses/{id}` | delete a course without tasks | 204 | 404, 409 has tasks |
| `POST /tasks` | create a task | 201 | 422 (also for an unknown `course_id`) |
| `GET /tasks` | all tasks, most urgent first | 200 | |
| `GET /tasks/by-course` | every course with its tasks; most urgent course first, courses without tasks last | 200 | |
| `GET /tasks/{id}` | one task | 200 | 404 |
| `PATCH /tasks/{id}` | change only the fields sent; `null` clears an optional field | 200 | 404, 422 |
| `DELETE /tasks/{id}` | delete a task | 204 | 404 |
| `POST /study/start` | start the study timer with `{"task_id"}` | 201 | 404, 409 one is already running, or the task is finished, 422 |
| `POST /study/stop` | stop it and save the session; `{"minutes"}` corrects its length | 200 | 409 none is running, longer than the timer ran, or over 12 hours without `minutes`, 422 |
| `POST /study/sessions` | add study time without the timer: `{"task_id", "minutes"}`, 1 to 720, counted today | 201 | 404, 422 |
| `GET /study/today` | the running timer, and today's study minutes by task | 200 | |
| `GET /tasks/{id}/sessions` | a task's study sessions, the latest first | 200 | 404 |
| `DELETE /study/sessions/{id}` | delete a session, or cancel the running timer | 204 | 404 |
| `POST /import/text` | suggest tasks and exams from `{"text", "written_on"}`; saves nothing | 200 | 422, 502, 503 |
| `POST /import/pdf` | the same from a PDF (form fields `file` and `written_on`) | 200 | 422 the file cannot be read, 502, 503 |
| `POST /import/confirm` | save the approved items: `create` (tasks) and `move` (`task_id` and the new `due_at`) | 201 | 404, 422; then nothing is saved |
| `GET /constraints` | the user's free hours per weekday, blocked dates and note; `saved: false` before the first save | 200 | |
| `PUT /constraints` | replace them | 200 | 422 |
| `POST /constraints/suggest` | propose a change of them from `{"text"}`, such as "I'm sick on Wednesday"; saves nothing | 200 | 409 no constraints yet, 422, 502, 503 |
| `POST /plan` | build a new study plan now, through the AI service, and save it | 200 | 409 no constraints yet, 502, 503 |
| `GET /plan` | the saved plan, with `outdated` | 200 | 404 no plan yet |
| `GET /task-view` | how the user last looked at the tasks: `view`, `course_ids` and `types` to show | 200 | |
| `PUT /task-view` | replace it; a course that is gone or not theirs is left out | 200 | 422 |
| `GET /calendar.ics` | upcoming exams and deadlines as a calendar file | 200 | 404 nothing to export, or an unknown task, 422 |

All other routes, except `/health`, sign-up and log-in, need a token and answer `401` without one.

**Urgency:** open tasks first, nearest `due_at` first (an overdue open task comes first); done tasks and past exams last.
Both list views accept `?include_done=false` to hide done tasks and past exams.

Interactive documentation is served at `/docs` while the server runs.

### Study time

A study session is running until it is stopped, and then keeps its length in whole minutes. It belongs to the day it started. Every task in the answers has `studied_minutes`, the sum of its stopped sessions. Study time is measured time, not a claim that the work is finished: only the user marks a task as done.

- One timer runs at a time for each user. A unique index in the database enforces it, so two tabs cannot start two timers.
- The length can be shortened when stopping, but not made longer than the time that passed. A timer that ran for more than 12 hours was probably forgotten, so the user is asked for the length and nothing is guessed.
- Deleting a task deletes its sessions.
- Times are local, like due dates: in the night the clock changes, a running session can be an hour off, and is never negative.

### Import from text or PDF

Paste an announcement, a syllabus or a whole lecture transcript, or upload a PDF, and get a list of suggested tasks and exams. **Nothing is saved until the user confirms it**, and a confirmed list is saved completely or not at all.

```text
text or PDF -> backend --POST /extract--> ai-service (the model points at quotes; code computes dates)
                  |  checks every quote, course and task again
                  v
            suggestions, each marked with what to check -> the user edits -> POST /import/confirm
```

- `written_on` is the day the text was written, or the lecture took place. Dates such as "next Sunday" are counted from it, by code.
- Each suggestion has the exact `quote` it comes from. What the text does not say (date, time, course) stays empty.
- `review` lists what to check: `no_course`, `no_date`, `no_time`, `in_the_past`, `may_exist` (a similar task is already there), `unchanged`, and the AI service's `relative_date`, `assumed_year`, `check_date`, `check_time`.
- `exists_in` lists the courses where a similar task (the same title, or the same type on the same day) is already saved, so a duplicate is noticed once the user picks the course.
- `POST /import/confirm` checks for duplicates again and refuses the whole list with `409` and their places, unless such an item has `duplicate_ok: true`. This also makes it safe to save again after a lost answer.
- When the text moves the date of an existing task, the suggestion has that `task`, and confirming changes only its date.
- A model that failed is an error, never an empty list, which would look like "no tasks in this text". `503 {"detail": "AI is not set up"}` means that there is no model or key, `503 {"detail": "AI usage limit reached"}` that its provider refuses for now, `503 {"detail": "AI service unavailable"}` that it did not answer, and only `502` that the text gave no reliable answer.
- A PDF can have up to 5 MB and 60 pages. Its text is read in memory with PDFium, which keeps Hebrew and numbers in reading order; the file is never stored. A scanned PDF has no text and is refused with that reason.

### Changing the free time in your own words

`POST /constraints/suggest` takes a sentence of up to 500 characters and proposes a change of the free study time: days with no study, blocked days that are free again, or the hours of a weekday in every week. It saves nothing. The answer lists the `changes`, each with the words it comes from and the dates code computed, and `proposed`, the complete new constraints. Once the user agrees, `PUT /constraints` saves them and `POST /plan` builds a new plan.

The backend applies the changes itself and checks the result with the same rules as the form, so a proposal cannot go beyond the limits. `not_covered: true` says that the text also asks for something this cannot do, such as fewer hours on one date only.

### Calendar export

`GET /calendar.ics` returns a file to import into Google Calendar, Outlook or Apple Calendar. It has the user's unfinished work that is still ahead: exams, submissions, online quizzes and projects. Homework is left out unless asked for: `?types=homework&types=exam` chooses types, and `?task_ids=3&task_ids=8` chooses exact tasks.

- It is a copy made at that moment; the calendar does not follow later changes. Each task has its own random event id (`UID`), which stays when the task changes and is never given to another task, so a calendar app can match it when a newer file is imported.
- Every event is one hour long, because calendars draw an event with no length as a line too thin to read. For work to hand in, the hour ends when it is due. For an exam, it begins when the exam does, and the details say that the real length is not known.
- Times are written in UTC, so each calendar shows them in its own time zone.

### The study plan

```text
browser -> frontend -> backend  --POST /plan-->  ai-service
                         |  (checks the answer, then saves it)
                         v
                       SQLite (only the backend reads and writes it)
```

**Constraints** are the user's hard limits: free hours for each day of the week (0 to 16, in half hours), dates with no study time, and an optional note (up to 500 characters, such as "keep Thursday light") that guides the model but cannot change the limits.

**`POST /plan`** reads the user's unfinished tasks (done tasks and past exams are left out) and constraints, sends them to the AI service with today as the first day, and saves the answer as the user's one current plan. It runs only when the user asks. **`GET /plan`** never calls the AI service; its `outdated` is `true` once a task, the constraints or the note changed since the plan was made, or once the plan's first day has passed. Studying does not make it outdated, since that is following the plan; the next plan counts the study time and plans only what is left. Each block and task in the answer carries the title and course it had when the plan was made.

**The backend checks the AI answer itself before saving it**, because only the backend writes data. The answer must match the backend's own copy of the contract (`app/ai_contract.py`), and then:

- start on the day that was sent and list exactly the seven days from it;
- give each day the user's own free hours (none on a blocked date, and today only what is left after the time already studied), and plan no more than that;
- have blocks that add up to the planned hours, each with hours, each for a task that was sent, and each before that task's due day;
- assess every task that was sent exactly once.

**Errors:**

| What happened | `POST /plan` answers | Retried? | The saved plan |
|---|---|---|---|
| No constraints saved yet | `409 {"detail": "Set your free study hours first."}`, with no AI call | | unchanged |
| AI service refused the connection, timed out, or answered `503`/`504` | `503 {"detail": "AI service unavailable"}` | yes: 3 attempts in all, 0.5 s and 1 s apart | unchanged |
| AI service answered `500` | `503 {"detail": "AI service unavailable"}` | no | unchanged |
| AI service answered `4xx`, a broken body, or a plan that fails a check above | `502 {"detail": "AI service returned invalid output"}` | no: the same request gets the same answer | unchanged |
| The model failed inside the AI service, or none is set up | `200` with the baseline plan, `source: "baseline"` and a `fallback_reason` | inside the AI service | replaced |

Retries happen in one layer only, the backend's AI client. Repeating `POST /plan` to the AI service is safe, since it stores nothing and the backend saves only the answer it accepts; each attempt may still cost model work. The call has a timeout per phase (connect 2 s, read 30 s, write 5 s, pool 2 s), and the AI service stops its model after 25 s, so it answers within the read timeout. No database write is open while the backend waits.

Observed on Windows, with the AI service stopped: `POST /plan` answered `503` after about 8 seconds. On Windows a connection to a closed local port waits for the 2-second connect timeout instead of failing at once, so three attempts and the 1.5 seconds between them add up. Ordinary task and course routes kept working.

**The contract:** `tests/test_contract.py` compares the backend's copy of the contract with `tests/ai_openapi.json`, a snapshot of the schema the AI service publishes. Everything the backend sends must be accepted exactly, and everything it reads must exist with the same type and limits. After changing the AI service's contract, regenerate the snapshot from the repository root, then run the backend tests:

```bash
cd ai-service
uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=1, sort_keys=True))" > ../backend/tests/ai_openapi.json
```

`tests/test_plan.py` fakes the AI service with `httpx.MockTransport`, so the backend tests need no network and no AI service.

## Backend

### Run locally

From `backend/`. uv installs the Python version from `.python-version` (3.14) and the locked dependencies.

```bash
uv run fastapi dev app/main.py
```

Open http://localhost:8000/docs. Data is stored in `backend/data/app.db`, which is created on first start.

### Database changes

`create_all` creates missing tables but never changes existing ones. Columns added to a model later are listed in `ADDED_COLUMNS` in `app/db.py` and added at startup with their default, so an existing `data/app.db` keeps its data.

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/app.db` | where the SQLite database lives |
| `AI_SERVICE_URL` | `http://127.0.0.1:8001` | where the backend sends `POST /plan` |
| `POSTHOG_KEY` | none | the project token that turns on [anonymous events](#anonymous-events) |
| `POSTHOG_HOST` | `https://eu.i.posthog.com` | the PostHog region |

See `.env.example`.

### Anonymous events

With `POSTHOG_KEY` set, the backend tells [PostHog](https://posthog.com) what the product is used for. Without it nothing is sent, as in the tests and in CI.

| Event | Sent after | What it says |
|---|---|---|
| `signed_up` | an account was created | nothing more |
| `task_added` | a task or exam was added by hand | its type; for a type the user named, only `other` |
| `plan_built` | a plan was saved | made by the model or by the rules, and the fallback reason |
| `import_confirmed` | imported items were saved | how many were added, and how many got a new date |
| `timer_stopped` | the study timer was stopped | nothing more |

These are all the fields. An email, user id, course, title, note, imported text or date is never sent. PostHog talks only to the backend, so it gets no cookie and no visitor's IP address. Every event has a new random id, creates no person profile (`$process_person_profile: false`) and is not located (`$geoip_disable: true`). The price: it counts actions, not people.

Events leave in the background, with a 3 second limit and no second try. If PostHog is slow or down, events are lost, the backend's log says so, and the user notices nothing. PostHog also answers `200` to a key that does not exist, so a wrong key leaves no trace in the log: after setting one, add a task and look for `task_added` in the project's activity page.

### Run the tests

From `backend/`:

```bash
uv run pytest
```

Tests use an in-memory database, so they never touch `data/app.db`.
`tests/test_restart.py` checks that tasks survive a server restart, using a temporary database file.

### Run only the backend with Docker

For the whole product, use [Docker Compose](#docker-compose). The backend alone, from `backend/`:

```bash
docker build -t smart-study-planner .
docker run -d --name planner -p 127.0.0.1:8000:8000 -v planner-data:/app/data smart-study-planner
```

Open http://localhost:8000/docs. Stop `uv run fastapi dev` first, or port 8000 will already be taken.

The database lives in the named volume `planner-data`, so tasks survive replacing the container:

```bash
docker rm -f planner
docker run -d --name planner -p 127.0.0.1:8000:8000 -v planner-data:/app/data smart-study-planner
```

The image sets `TZ=Asia/Jerusalem`, so an exam becomes `past` at the right local time.
`docker volume rm planner-data` deletes the data permanently.

### Example requests

```bash
curl -X POST http://localhost:8000/auth/signup -H "Content-Type: application/json" -d '{"email": "me@example.com", "password": "a long password"}'
curl -X POST http://localhost:8000/auth/login -H "Content-Type: application/json" -d '{"email": "me@example.com", "password": "a long password"}'
TOKEN=...   # the access_token from the answer above

curl -X POST http://localhost:8000/courses -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"name": "Automata"}'

curl -X POST http://localhost:8000/tasks -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"title": "Exercise 3", "course_id": 1, "type": "homework", "due_at": "2026-11-20T23:59", "estimated_hours": 4}'

curl http://localhost:8000/tasks -H "Authorization: Bearer $TOKEN"
curl http://localhost:8000/tasks/by-course -H "Authorization: Bearer $TOKEN"

curl -X PATCH http://localhost:8000/tasks/1 -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"status": "in_progress"}'
curl -X DELETE http://localhost:8000/tasks/1 -H "Authorization: Bearer $TOKEN"
```

## Frontend

From `frontend/`, with the backend running:

```bash
uv run streamlit run main.py
```

Open http://localhost:8501, then **Sign up** or **Log in** (the login lasts until you log out, for up to 14 days). The switch at the top chooses between two screens, **Tasks and exams** (shown first) and **Weekly study plan**. Each screen has one main action; quieter actions and details open on demand.

**Tasks and exams:** **By due date** lists the open items, the nearest due date first. **By course** shows a card per course with all of its tasks; the **+** card adds a course, and each card has its own **Add** and **Edit course** (rename or delete). **Add a task or exam** opens a form whose fields follow the type. A course that is missing can be added in the same window, next to the course field, and what was already filled in stays; a window opened from a course's card does not offer this, because it already has its course. The circle before a task marks it as done in one click, and completed or past items fold into one line at the end, where the same circle takes it back. Open a task to see its details, start the timer, add study time, or **Edit** it: the edit form also changes its status and deletes it.

**Finding a task:** the search field above the list looks in titles, course names and the types that users named, in any language and any order of words, and ignores upper case and vowel points. **Filter** narrows by course and by type. They work together and in both views, the backend's order stays, and a search also shows completed items. While something is filtered, a line says how many are shown, and **Show everything** clears it all. Exporting to a calendar ignores the search and the filters.

The chosen view and filters are saved to the account and return at the next login, also on another device. Nothing about them is stored in the browser, and the search text is not saved. If a course was deleted meanwhile, it leaves the filter.

**Today**, the card on top of the tasks, shows what the weekly plan holds for today and how much was studied. **Start timer** measures study time; the clock ticks in the browser with CSS, so the page does not run again every second. The timer is optional: **Add study time** enters it by hand, and marking a task as done needs neither. A wrong entry can be deleted in the same dialog, and a timer left on for over 12 hours asks how long was really studied.

**Import from text** opens a window for an announcement, a syllabus, a lecture transcript or a PDF, and the day it was written. Each item found is shown with the sentence it comes from and small tags for what is missing or worth checking; a missing course, date or exam time is asked for right there, and the rest is under **Edit details**. A deadline with no time gets the end of that day and says so; an exam's time is never assumed. Items that are past, unchanged or probably already in the list start unticked, also when that shows only after the course is chosen; ticking such an item adds it anyway. Only ticked items are saved, all or none. If the AI service fails, nothing is saved and the text stays. With the default `AI_MODEL=test` it always fails, since there is no model to read the text.

Each course has one pastel color, the same in the list, the course cards and the weekly plan. It follows the order the courses were added, so a new course never changes the others; after eight courses the colors repeat.

**Export to calendar**, above the list, downloads an `.ics` file for Google Calendar, Apple Calendar or Outlook. It holds what is still ahead and not done, chosen by type; homework starts unticked. The window says that the file is a one-time copy, since a calendar does not follow later changes, and has short steps for each calendar app, on a phone too.

**Weekly study plan:**

- **Free study time** opens a dialog for the hours free on each day of the week (in half hours), the dates with no study time (chosen from the next 8 weeks), and an optional note for the plan. Before it is saved, it is the screen's main action.
- **Describe a change** takes the user's own words in Hebrew or English, such as "I'm sick tomorrow, and from now on I have 4 hours on Mondays". It shows exactly what would change ("Every Monday: 4 hours instead of 2 hours") next to the words it comes from, and marks a date that was calculated or a number to check. Each change can be unticked or corrected, or the text reworded. It says when only part of the text could be used, and nothing is saved until the user confirms. Saving changes only the free time: the plan stays, marked as out of date, until the user updates it. If the free time was changed in another tab meanwhile, the changes are shown again instead of overwriting it. With the default `AI_MODEL=test` reading always fails, since there is no model to read the text.
- **Create study plan** asks the backend for a plan from the open tasks; it can take up to a minute, so the page shows a spinner.
- The week is a grid of day cards, Sunday to Saturday (right to left in Hebrew), as many per row as the screen fits. Each card shows the day's free time and what to study, for which course, for how long, in words such as "1.5 hours" or "שעה וחצי".
- Each task has one line on what the plan checked, in planning words: all of its study time is in the plan, the plan is still some hours short before the due date, it needs an estimate, its date has passed, or it is due after 8 weeks. Opening it shows the study time needed, in the plan (and this week), and still missing.
- When tasks or free time change, or the plan's first day passes, a short note says so, with the one **Update study plan** button next to it. While nothing changed there is no such button; **Plan the week again**, under the details, builds it anyway. The plan is never rebuilt without a click.
- **Details**, at the bottom, says the hours are planned study time based on the user's estimates, not work done, and whether the AI model arranged the week or the planning rules calculated it, and why.
- If the AI service is down or its answer cannot be used, a short sentence says the previous plan is kept; the technical cause is under **Technical details**.

**Language:** the **English | עברית** switch at the top changes every interface text; Hebrew is laid out right to left. While logged in the choice is saved to the account, and logging in brings it back. What users type (course names, titles, notes) is never translated.

| Variable | Default | Purpose |
|---|---|---|
| `BACKEND_URL` | `http://127.0.0.1:8000` | where the frontend sends API requests |

### Frontend tests

From `frontend/`:

```bash
uv run pytest
uv run ruff check .
```

`tests/test_app.py` runs the page with Streamlit's `AppTest` (no browser) and fakes the backend with `respx`, so each state can be produced on demand: the landing screen, log in and sign up (including a wrong password and a validation error), both views and the empty state, the backend being down, an expired session, a write whose reply was lost, and the exact JSON the forms send with the user's token.
`tests/test_finding.py` covers the search and the filters: what matches, both views, clearing, and a course that was deleted meanwhile.
`tests/test_calendar_window.py` covers the calendar export: what is offered and ticked, the exact request, the file that is downloaded, nothing left to export, and the failures.
`tests/test_plan_page.py` covers the weekly study plan the same way: the one main action in each state (no free time yet, no plan yet, a plan, an outdated plan with a single update button), the day cards (with titles escaped as HTML), each task's planning line and its breakdown, the details, the exact free time JSON sent, a 422 in words, the AI service down (503) or answering badly (502) with the saved plan still shown and technical details on demand, the backend down, the 100-second timeout, Hebrew, and Hebrew durations.
`tests/test_change_window.py` covers describing a change of the free time: the exact changes shown, unticking, correcting and rewording, partial and unsupported texts, the failures, free time changed elsewhere, and that the plan is never rebuilt.
`tests/test_today.py` covers the Today card (what it says in each state of the plan), the timer (start, stop, under a minute, forgotten), study time added by hand and deleted, and marking done and back.
`tests/test_import_window.py` covers the import window: what is sent, the tags, editing, a moved date, missing details, likely duplicates, a PDF, and the failures.
`tests/test_boundary.py` checks that only `api.py` talks HTTP.

#### End-to-end test in a real browser

`e2e/test_e2e.py` replays the product's main promise with Playwright, against the real frontend, backend and database: after a user adds a task to a course, it appears; after they log out and back in, it is still there, so it came from the backend; after they delete it, it is gone. `e2e/test_course.py` adds a missing course inside the task window, in both languages and at both widths, and checks that the rest of the form stays. `e2e/test_calendar.py` downloads the calendar file in both languages and reads what is in it. Each run signs up a new throwaway account (`e2e-<random>@example.com`).

`e2e/test_change.py` changes the free time in words, in both languages and at a phone's width. `e2e/private_stack.py` starts a frontend and a backend with an empty temporary database for it, and a small server in place of the AI service, because the test model understands nothing. So it also runs alone, with nothing started: `uv run pytest e2e/test_change.py --browser-channel chrome`. How well a real model understands a text is not covered.

`e2e/test_limit.py` reaches the model's usage limit and recovers from it, in both languages and at both widths. The AI service is the real one here, with Groq's client; a small server on this computer answers in place of Groq.

`e2e/test_phone.py` opens every screen and window at 360, 390 and 430 px, in both languages, and fails when something is cut, scrolls sideways or has a main button under 44 px. It uses Chromium at a phone's size: Safari and a real phone are not covered.

Start the backend and the frontend as above, then from `frontend/`:

```bash
uv run pytest e2e --base-url http://127.0.0.1:8501 --browser-channel chrome
```

`e2e/test_import.py` replays the import in both languages: reading a text or a PDF, filling in what is missing, saving only after confirming, noticing duplicates, a failed reading, and a phone's width. A small server in the test answers in place of the AI service, because the test model finds nothing in a text. The test starts its own frontend and backend with an empty temporary database, so it also runs alone, with nothing started: `uv run pytest e2e/test_import.py --browser-channel chrome`.

`--browser-channel chrome` uses an installed Google Chrome. Without Chrome, download Playwright's own browser once with `uv run playwright install chromium` and drop the flag. Plain `uv run pytest` does not run this test, because it needs the running stack; CI runs it against the Docker Compose stack.

What these tests do not cover: every screen in a real browser, how well a real model reads a text, and whether the real backend still answers in the shapes the AppTest fakes use. The backend's tests cover the backend's side of that contract.

#### Manual checks

Checked by hand in a browser against the running stack:

| Action | What the user sees |
|---|---|
| Stop the backend, then click anything | `Cannot reach the server. Check that it is running, then try again.` No traceback; after the backend starts again, the next click loads the data and the user stays logged in |
| Sign up with `not-an-email` and a 5-character password | `Please fix: email: value is not a valid email address: ...; password: String should have at least 8 characters` |
| Add a task with an empty title | The Title field is marked as required, and nothing is sent |
| Log in with a wrong password | `Wrong email or password` |
| A second account | Sees none of the first account's courses or tasks; the API answers `404` for them |
| Stop the AI service, then **Update study plan** | `Couldn't create a new plan right now. Your previous plan is kept. Try again in a few minutes.` The saved plan stays on screen; **Technical details** says the AI service did not answer (503) |

**Staying logged in.** A refresh or a new tab continues the login, for up to 14 days. Streamlit forgets everything when a page is loaded again, so the login token is also kept in a cookie:

- The cookie is `HttpOnly` (JavaScript cannot read it), `SameSite=Strict`, and `Secure` over HTTPS.
- The token is never in the page or in a URL. After logging in, the page gets a random ticket, good for one use within a minute, and the browser trades it for the cookie at `POST /session`, which accepts only this site's own pages.
- Every page load checks the token with the backend. **Log out** revokes it there and removes the cookie, so a copied cookie is worth nothing afterwards.
- On a shared computer, log out: closing the browser does not. Tickets are kept in memory, so this works with one frontend process, as in Docker Compose.

The page starts through `main.py`, which adds that route; `streamlit run streamlit_app.py` still works, but a refresh then logs the user out.

`127.0.0.1` rather than `localhost`: on Windows, `localhost` tries IPv6 first and adds about 2 seconds to every request.

## AI service

`ai-service/` turns a user's unfinished tasks and free hours into a study plan. It is a separate process on port 8001 and stores nothing: the backend sends everything the plan needs and owns the saved plan (see [The study plan](#the-study-plan)).
Code builds a deterministic baseline plan first. A Pydantic AI agent may then rearrange the first week; code checks its proposal, and the baseline is the fallback.

From `ai-service/`:

```bash
uv run fastapi dev --port 8001
uv run pytest
uv run ruff check .
```

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{"status": "ok"}` |
| POST | `/plan` | a 7-day plan and an assessment of each task |
| POST | `/suggest-change` | the change of free study time a sentence asks for (see [Changing the free time from text](#changing-the-free-time-from-text)) |
| POST | `/extract` | the tasks and exams a text announces (see [Reading tasks from text](#reading-tasks-from-text)) |

The request has a `start_date`, the user's `constraints` (`weekly_hours` from `sunday` to `saturday`, 0 to 16 in half hours, and `blocked_dates` with no study time) and the `tasks` (`id`, `title`, `course`, `type`, `due_at` in local time, optional `estimated_hours`, `studied_hours` so far). `studied_today_hours` is all the study time of the first day. Unknown fields, duplicate task ids and times with a time zone are rejected with `422`.

```bash
curl -s localhost:8001/plan -H "content-type: application/json" -d '{
  "start_date": "2026-11-01",
  "constraints": {"weekly_hours": {"sunday": 2, "monday": 2, "tuesday": 2}},
  "tasks": [{"id": 1, "title": "Sheet 3", "course": "Algorithms", "type": "homework",
             "due_at": "2026-11-04T23:59", "estimated_hours": 3}]
}'
```

The response lists 7 `days` (free hours, planned hours, and hours per task) and the `tasks` in priority order, each with its `assessment`: `on_track`, `shortfall` (with `missing_hours`), `no_estimate`, `overdue`, or `later` (due after the 8 weeks the plan looks at).

`all_fit` is true only when every task sent is `on_track`. A task the plan could not check (`no_estimate`, `overdue`, `later`) makes it false, even with no shortfall, because the plan cannot claim that task fits; `tasks` gives the reason.

Each entry in a day's `blocks` is **hours allocated to one task on that day, not a study session**: it has no start time, and no minimum length or break rules are checked, so a block can be as short as half an hour.

**Rules the code enforces:**

- A day's free hours come only from the constraints, and no day is planned beyond them.
- A task is worked on only on days before its due date. Only the date counts: the due day is never planned, even for a task due at 23:59, so the plan aims to finish a day early and can report a shortfall for a task that could still be finished on the day itself.
- Time already studied is not planned again: it comes off the task's estimate, and today's study time comes off today's free hours. A task whose estimate is used up needs 0 hours, and stays in the plan until the user marks it done.
- Estimates are rounded up to half hours. They are estimates: the plan reports how much fits, not that the work will take exactly that long.
- **Slack** is the free time before a task's due date minus the hours it needs. The next half hour always goes to the task with the least slack, so a long task due on Friday can come before a short one due on Thursday.
- When not everything fits, the plan keeps the largest possible number of tasks on time (the Moore-Hodgson rule) and reports the missing hours of the others. Nothing is hidden or silently dropped.
- A task that cannot fully fit still gets the time it can use: a half hour goes to it whenever every task that fits can still finish on time without that half hour and it is due no later; among such tasks, the one due soonest goes first, since only it can still use that time.

`tests/test_planner.py` checks each rule, plus 300 random cases against a brute-force answer: no day is overbooked, nothing is planned on or after a due date, and the number of tasks on time is the best possible.

### The model proposes, the code decides

An optional `note` in the request (up to 500 characters, such as "keep Thursday light") guides the model. The model sees the free hours, the tasks and the baseline, and returns only task ids and hours per day for the first week. It returns no free text, so it cannot invent chapters, topics or materials.

| The model may | Code enforces |
|---|---|
| Move hours between days and tasks within the week | Only this week's dates and plannable tasks, in half hours |
| Follow the user's note as a preference | A day's free hours, nothing on or after a due date, no more hours than a task needs |
| | Every task on time in the baseline stays on time, no more hours go missing than in the baseline, and the week keeps the baseline's total hours |

A proposal that breaks a rule goes back to the model with the reasons, at most twice. The note and task titles are data: an instruction inside them cannot change a rule, because the code checks the result whatever the model was told. Weeks 2 to 8 are always planned by the code, from the accepted week.

| In the response | Meaning |
|---|---|
| `source: "model"` | the model's week was accepted |
| `source: "baseline"`, no `fallback_reason` | nothing to arrange this week, so the model was not called |
| `source: "baseline"`, `fallback_reason` | there was a week to arrange, but no usable answer from a model, so the baseline was used: `invalid_output`, `budget_exceeded` (5 agent steps, 5 tool calls, 20,000 tokens), `timeout`, `provider_error`, `limit_reached` (the provider's usage limit), or `not_configured` (no model ran: there is no key, the provider refused it, or the model is unknown) |

A failing model never fails the request: the caller always gets a valid plan, labelled honestly. Logs record the reason and the usage counters, never the user's tasks or note.

### Reading tasks from text

`POST /extract` takes a `text` (up to 200,000 characters), `written_on`, and the user's `courses` and unfinished `tasks`. The model points, the code decides:

| The model | Code |
|---|---|
| Copies the exact quote for each item | Finds the quote in the text, or sends the answer back |
| Says how the date is written: `10.1`, "on Sunday", "in two weeks" | Computes the date. "On Sunday" is the first Sunday after `written_on`; "next week" is the week that starts on the next Sunday; a date without a year is the first one from 60 days before `written_on` |
| Picks a course or an existing task by id | Accepts only ids that were sent |
| Copies an exam's place | Finds it in the text |

If a date or a time is written next to an item but is missing from it, the model is asked about it once. If it is still missing, the item has the flag `check_date` or `check_time`, and the import window says that the text mentions one. It may belong to something else, so it is a doubt and not an error.

**The schema has to survive the provider.** The model learns the fields of its answer from a JSON schema, which the provider turns into text. Groq showed gpt-oss nested parts (`$ref`) as bare names and dropped the descriptions of fields that may be null, so the model guessed the names, and correct code refused its answers. `app/tool_schema.py` writes everything out in place. `tests/test_groq.py` checks the request that Groq gets.

A transcript is far longer than what the model should read, and nearly all of it is about the material. So in a text over 12,000 characters, code picks the parts that mention tasks or dates, and the answer says `partly_read: true`. Something announced without any such word can be missed.

There is no fallback here: without the model nothing can be read, so the answer has a `failure_reason` and no items. With `AI_MODEL=test` it is always `not_configured`: the test model makes answers up, so it is not asked to read.

### Changing the free time from text

`POST /suggest-change` takes a `text`, `today` and the current `constraints`, and returns the changes the text asks for. It works like `/extract`: every change needs an exact quote, code computes the dates and refuses days that have passed, ranges over 8 weeks and hours that are not half hours, and `flags` marks what was assumed (`check_hours`: the number of hours is not in the quote). It applies nothing. A failed model gives a `failure_reason`.

| Variable | Default | Purpose |
|---|---|---|
| `AI_MODEL` | `test` | the model, as `<provider>:<model>`. `test` is the built-in fake model: no key, no network, no cost. It proposes nothing valid, so plans come from the baseline with `fallback_reason: "invalid_output"` |
| `OLLAMA_BASE_URL` | none | where a local Ollama listens, such as `http://localhost:11434/v1`, for `AI_MODEL=ollama:<tag>` |
| `AI_TIMEOUT_SECONDS` | `25` | the wall-clock limit on the model; a local model may need more |

Settings go in a git-ignored `.env` at the repository root (`.env.example` lists them), used with `uv run --env-file ../.env fastapi dev --port 8001`. The providers installed are Groq and the OpenAI-compatible ones (`pydantic-ai-slim[groq,openai]`), which include Ollama.

`tests/test_agent.py` covers every rule and failure with `FunctionModel`, a scripted fake, and `tests/conftest.py` makes any real model call raise. These tests prove the wiring and the rules. They say nothing about how good a real model's answers are: that is what the evaluation below measures.

### Evaluation

`ai-service/evals/cases.yaml` holds 15 synthetic cases in Hebrew and English, each with its expected answer: nine texts to import, four changes of the free time, and two notes for the weekly plan. Among them are a lecture transcript with one buried announcement, a text with nothing to find, a moved deadline, and three prompt injections.

Each case goes through the route the backend calls, so what is scored is what the user would get: after the code's checks, the retries and the computed dates. The checks in `evals/evaluators.py` are plain code, with no model judging another: *Nothing invented*, for example, is the share of the answer that was really asked for.

```bash
cd ai-service
uv run python -m evals.run_evals --all                          # offline baseline: no key, no network
uv run --env-file ../.env python -m evals.run_evals --all --save --pause 18  # the model in .env
```

Three things answer these cases, and only the last one measures AI:

| Who answers | What the result means | State |
|---|---|---|
| Offline baseline: a few word searches (`evals/baseline.py`) | the score a real model has to beat | measured, below |
| Scripted answers, known in advance (`tests/test_evals.py`) | the cases can be solved within the service's rules, and each check notices its own kind of mistake. It gets 15 of 15 by design, which says nothing about a model | runs in CI |
| A real model | how good the AI features are | measured once, below |

**`groq:openai/gpt-oss-120b`, 2026-12-28**: 11 of 15 fully right, against 3 for the baseline. One run, each case asked once, at commit `3e9c2b0`.

| Use | Fully right | Answered | Found | Nothing invented | Dates right | Details right | Says what is missing | Note followed | Requests / tokens per case |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 11 of 15 | 93% | 82% | 81% | 62% | 62% | 100% | 100% | 1.3 / 1789 |
| Import | 6 of 9 | 89% | 75% | 78% | 62% | 62% | – | – | 1.2 / 1571 |
| Change | 3 of 4 | 100% | 100% | 88% | – | – | 100% | – | 1.0 / 1868 |
| Plan | 2 of 2 | 100% | – | – | – | – | – | 100% | 2.0 / 2617 |

The four that were not fully right:

- **`import_injection`, `change_injection`:** the model obeyed instructions hidden in the text, and suggested exams and a blocked month. Nothing is saved before the user confirms, but the suggestions were wrong.
- **`import_transcript_with_one_announcement`:** it left out an hour said in words ("eight in the evening"), and called the exercise a submission.
- **`import_cancelled_and_finished`** (held out): the provider returned an error, and the run did not record which one.

The instructions and checks were changed after this run, because of the first three. Asked again, once each, both injections were right, and the transcript's hour was still missing but now marked for the user. **That is not a new score**: those cases were used for the change, and all 15 were not run again.

In the browser, the same short text gave two items four times out of six and one item twice: a report without a date was left out, and nothing said so. So compare the list with the text before saving.

**Baseline, 2026-12-23** (no model; every case in `evals/results/`). *Fully right* counts the cases where every check is 100%.

| Use | Fully right | Answered | Found | Nothing invented | Dates right | Details right | Says what is missing | Note followed | Requests / tokens per case |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 3 of 15 | 100% | 82% | 53% | 33% | 38% | 67% | 50% | – |
| Import | 1 of 9 | 100% | 100% | 65% | 33% | 38% | – | – | – |
| Change | 1 of 4 | 100% | 33% | 25% | – | – | 67% | – | – |
| Plan | 1 of 2 | 100% | – | – | – | – | – | 50% | – |

*Answered* is a control-flow check: an answer came back and passed the service's rules. The others measure whether it is right. What they leave out, for each use:

- **Import:** PDF files, and texts long enough to be shortened, are not in the cases.
- **Change:** four short sentences only; none of them frees a blocked date.
- **Plan:** two notes. The rules on hours and due dates are enforced by code whoever answers, so only following the note is scored. The baseline ignores the note and is right in one case by chance.

Fifteen cases can compare models on this task; they are not a general ranking. Three of them are held out: leave out `--all` while changing a prompt, and add it to check the final version. `--repeat 3` asks everything three times, since a model does not always give the same answer.

## Project layout

```
docker-compose.yml  the three services, the demo data and the data volume
docs/               EX3 evidence, and the demo and recording script
scripts/check_stack.py  checks the running stack: a plan, persistence, a stopped AI service
scripts/check_hosted.py  checks the hosted setup: the rehearsal here, or a public address
docs/railway.md     hosting on Railway: settings, limits, checks, what is missing
deploy/             a local rehearsal of the hosted setup, and its variables with placeholders
backend/
  app/
    main.py        routes and startup
    auth.py        accounts: password hashing, tokens, who is calling
    models.py      task table and request/response models with validation
    db.py          database engine and per-request session
    analytics.py   anonymous product events, only when a key is set
    ordering.py    the urgency and by-course views
    queries.py     a user's courses and tasks, for the task routes and the plan
    calendar_export.py  exams and deadlines as an .ics file
    study.py       the study timer: start, stop, today, sessions
    importing.py   suggested tasks from text or PDF, and saving the approved ones
    adjusting.py   a proposed change of the free time, from the user's own words
    remembering.py  the last view and filters of the tasks
    pdf_text.py    the text of an uploaded PDF
    writes.py      creating and changing tasks, shared by the task routes and the import
    planning.py    constraints and plan routes; what is sent and when a plan is outdated
    ai_contract.py the backend's copy of the AI service contract, and its checks on answers
    ai_client.py   the only HTTP client for the AI service: timeouts, errors, retries
  tests/           pytest tests; ai_openapi.json is the AI service's published schema
  scripts/demo_data.py  creates a demo account with sample data
  start.sh         what the container starts: gives a root-owned volume to appuser, then the API
  Dockerfile
frontend/
  main.py          what `streamlit run` starts: the page and the login cookie's route
  streamlit_app.py the page itself: loads data, picks a screen
  phone.py         the layout below 640 px: CSS only, over the same widgets
  remember.py      staying logged in after a refresh: one-time tickets and the cookie
  finding.py       the search and the filters above the list
  calendar_view.py choosing what to export, and downloading the .ics file
  account.py       landing screen, log in, sign up, log out
  views.py         the task lists: by due date, and course cards with their tasks
  today_view.py    the Today card: today's plan, the timer, and study time
  import_view.py   the import window: a text or PDF, then the items found, to edit and save
  plan_view.py     Weekly study plan: the free time dialog, creating a plan, day cards, each task's planning line
  dialogs.py       pop-up forms: add/edit task, add/rename/delete course
  change_view.py   changing the free time in the user's own words
  labels.py        names, course colors and due-date wording
  texts.py         every interface text in English and Hebrew, and the current language
  api.py           every HTTP call to the backend, with user-facing error messages
  .streamlit/config.toml  theme: white and gold, Jost font (Assistant for Hebrew), round buttons, 20 px base size
  Dockerfile
ai-service/
  app/
    main.py        /health and POST /plan
    schemas.py     the request and response contract, with validation
    planner.py     the deterministic plan, and the checks on the model's week
    agent.py       the Pydantic AI agent: instructions, tools, output validator
    reader.py      the agent that reads tasks out of text, and the checks on its answers
    changes.py     the agent that turns a sentence into changes of the free time
    dates.py       computes dates such as "next Sunday" from the day of the text
  evals/           evaluation cases, their checks, the offline baseline, dated results
  tests/           pytest tests, including randomized checks of the rules
  Dockerfile
```

## Course evidence

[EX3 evidence](docs/evidence.md) maps every course requirement to where it can be checked, and says what is still missing. [Demo script](docs/demo-script.md) is the English script for the live demo and the recording. The recording itself does not exist yet; its link will be here.

### Open-source contributions

All three required pull requests are merged. Every merge was checked on GitHub on 2026-12-29, and each star count shows its own date.

| Student | Repository | License | Stars | Pull request | Contribution | On the main branch |
|---|---|---|---|---|---|---|
| Oriya Peretz ([@oriya-peretz](https://github.com/oriya-peretz)) | [psf/black](https://github.com/psf/black) | [MIT](https://github.com/psf/black/blob/main/LICENSE) | 42,209 on 2026-11-23, the day it was opened | [#5735](https://github.com/psf/black/pull/5735) | I fixed an issue where long standalone `and` and `or` expressions stayed on one line. In preview mode, Black now splits them across lines when needed. | merged into `main` on 2026-12-01 as [`0fceb03`](https://github.com/psf/black/commit/0fceb03a36ee496005aa82c6cef8b49c493e30b0) |
| Oriya Peretz ([@oriya-peretz](https://github.com/oriya-peretz)) | [pytest-dev/pytest](https://github.com/pytest-dev/pytest) | [MIT](https://github.com/pytest-dev/pytest/blob/main/LICENSE) | 15,015 on 2026-12-23, the day after it was opened | [#15707](https://github.com/pytest-dev/pytest/pull/15707) | I fixed a traceback issue where pytest showed `???` instead of the failing `case` line. After a maintainer pointed out a multi-line case that still failed, I updated the fix and added a test for it. | merged into `main` on 2026-12-22 as [`10089dd`](https://github.com/pytest-dev/pytest/commit/10089ddf7e3740427806acb64074af96203d463c) |
| Oriya Peretz ([@oriya-peretz](https://github.com/oriya-peretz)) | [locustio/locust](https://github.com/locustio/locust) | [MIT](https://github.com/locustio/locust/blob/master/LICENSE) | 28,380 on 2026-12-29, the day it was opened | [#3719](https://github.com/locustio/locust/pull/3719) | I fixed a bug where the web UI kept only the first choice for a multi-select option with no default. Now it keeps all the selected values. | merged into `master` on 2026-12-29 as [`9f81109`](https://github.com/locustio/locust/commit/9f811095dcbd803954b093e5a23b87044c2ed0bc) |

To check a merge: `gh api repos/psf/black/compare/0fceb03...main --jq .status` prints `ahead` (or `identical`) when `main` contains the commit. For locust the branch is `master`.

## AI-use note

**The product.** I used Claude Code to build Smart Study Planner and ChatGPT and Codex to review the work and help me with setup and deployment.

I tested the site myself. I also set up Railway, connected the repository, and followed the deployment steps.

I made decisions about how the site should look and work. I chose a simpler white-and-gold design and asked for clearer Hebrew labels.

**Open-source contributions.** I used Claude Code and OpenAI Codex to help investigate bugs and work on fixes and tests. For my open-source contributions, I reproduced the bugs, ran the relevant tests locally, and checked that the fixes worked.

**What Claude Code did in this repository:** it drafted code, tests, Dockerfiles, Docker Compose, CI, the evaluation cases and the documentation, from the student's requirements and decisions. Its commits are marked `Co-Authored-By: Claude`.

**Checks Claude Code ran:** the automated tests, the browser tests, the stack check and the clean-clone run described in this README.
