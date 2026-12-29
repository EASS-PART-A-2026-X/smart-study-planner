# EX3 evidence

Every official requirement, where to check it, and what is still missing. Checked on 2026-12-23; the AI rows and the settings on 2026-12-28; the runbook and a clean clone on 2026-12-29.

Sources: the course's [assignments and rules](https://github.com/EASS-PART-A-2026-X/lecture-notes/blob/9c605f8/guides/assignments-and-rules.md) (last changed 2026-12-14), [submission evidence](https://github.com/EASS-PART-A-2026-X/lecture-notes/blob/main/guides/submission-evidence.md) and [final demos](https://github.com/EASS-PART-A-2026-X/lecture-notes/blob/main/lectures/11-13-clinics-and-demos.md).

## Requirements

| Requirement | Evidence | State |
|---|---|---|
| Browser workflows with loading, empty and error states; the frontend calls only the backend | `frontend/api.py` is the only HTTP client; `frontend/tests/`, `frontend/e2e/` | done |
| FastAPI backend, Pydantic validation, the only owner of the data | `backend/app/`; the [API table](../README.md#api) | done |
| Pydantic AI in a separate service, with an HTTP contract; the backend checks its answers | [AI service](../README.md#ai-service); `answer_problems` in `backend/app/ai_contract.py`; `backend/tests/test_contract.py` | done |
| Docker Compose runs all three; the database fills itself; data survives a restart | `docker-compose.yml`; `scripts/check_stack.py` replaces every container and reads the plan again | done |
| Health checks | `/health` on the backend and the AI service, `/_stcore/health` on the frontend | done |
| Automated tests, with no paid calls and no key | `uv run pytest` in each service | done |
| Failure tests | `scripts/check_stack.py` stops the AI service: a new plan gets `503`, the saved plan and the tasks keep working | done |
| Basic CI | [`ci.yml`](../.github/workflows/ci.yml): Ruff, pytest, the whole stack and the browser tests | done |
| AI evaluation dataset with dated results | [15 cases](../README.md#evaluation), the [baseline of 2026-12-23](../ai-service/evals/results/2026-12-23-baseline.md) and [`groq:openai/gpt-oss-120b` on 2026-12-28](../ai-service/evals/results/2026-12-28-groq-openai-gpt-oss-120b.md) | done: the model got 11 of 15 in one run, the baseline 3 |
| Short runbook: setup, failure drills, restart, reset, roll back, restore | [Runbook](../README.md#runbook) | done |
| Separate instructions for a real model | [Run with a real model](../README.md#run-with-a-real-model-optional) | done: used with a Groq key on 2026-12-28, through the site too |
| `.env.example` lists every setting; no secrets in Git | [`.env.example`](../.env.example), and [`railway.env.example`](../deploy/railway.env.example) for hosting; `.env` is ignored | done |
| AI-use note | [AI-use note](../README.md#ai-use-note) | done |
| Three merged pull requests in projects with more than 10,000 stars | [Open-source contributions](../README.md#open-source-contributions) | done: 3 of 3 |
| Recorded demo, about five minutes, narrated in English by the student | the [script](demo-script.md) is ready | **not recorded** |
| `v1.0.0` on a commit with green CI, started from a clean clone of the tag | rehearsed on 2026-12-29 on a clean clone of `53a0f0b`, with green CI: `check_stack.py`, the whole [demo script](demo-script.md), backup, restore, roll back and reset | **`v1.0.0` is not tagged** |
| Live demo and individual discussion | the same script | on 2027-01-11 |

A public site and PostHog analytics were announced by the lecturer, but are not in the course repository: the official page calls cloud hosting optional, and a search on 2026-12-23 found no mention of PostHog. The [public site](https://smartstudyplanner.up.railway.app/) is live on Railway, and `scripts/check_hosted.py` passed on it on 2026-12-29; [Hosting on Railway](railway.md#after-publishing) lists what else to check there. The backend can send [anonymous events](../README.md#anonymous-events) to PostHog. It is off until a key is set, and was not yet seen in a real PostHog project.

## What each check does not prove

- **Green tests** use a test model or fixed answers. They show that the services work together and that bad answers are refused, not that a model's answers are good.
- **15 of 15 in `tests/test_evals.py`** comes from scripted answers. It shows that the cases can be solved, and is not a score.
- **3 of 15** is the score of simple word searches, with no AI. It is what a real model has to beat.
- **11 of 15** is one run of one model on short synthetic texts, before the last changes to its instructions. It does not show that the model is reliable: the same text can get a different answer.
- **`/health`** shows that a service answers, not that data was kept. `check_stack.py` checks that by reading the plan back.

## Check a clean clone

This needs Docker, Python and free ports 8000 and 8501. The project name gives the clone its own empty volume. **Without it, the clone uses the same data as your usual stack**, and the last command would delete it.

In Git Bash, macOS or Linux:

```bash
git clone https://github.com/EASS-PART-A-2026-X/smart-study-planner.git fresh-check
cd fresh-check
export COMPOSE_PROJECT_NAME=fresh-check
docker compose up --build --wait
python scripts/check_stack.py
docker compose down --volumes
unset COMPOSE_PROJECT_NAME
```

In PowerShell, set the name with `$env:COMPOSE_PROJECT_NAME = "fresh-check"` and remove it with `Remove-Item Env:COMPOSE_PROJECT_NAME`. For a release, add `--branch v1.0.0` to `git clone`.
