# Demo and recording script

For the rehearsal on 2027-01-04, the recording and the live demo. It covers the five points the [course requires](https://github.com/EASS-PART-A-2026-X/lecture-notes/blob/main/guides/assignments-and-rules.md#ex3-recorded-demo-in-english-required) in about five and a half minutes. The student narrates it in their own voice: change any sentence that does not sound like you, and say only what is on the screen.

The steps on the site and in the terminal were run in this order on 2026-12-29, on a clean clone and with the test model. Run by a program they took under a minute, so most of the time is speech. The tag `v1.0.0` does not exist yet, and nobody has timed the narration: about 500 words is roughly four minutes of speech, plus the clicks.

## Before recording

1. Start the release from a clean clone ([how](evidence.md#check-a-clean-clone)), but leave it running.
2. In that folder, start the demo account over, so that its dates count from today:
   `docker compose run --rm demo-data python scripts/demo_data.py http://backend:8000 --start-over`
3. Open and log in to nothing else. Prepare four windows: the site at http://localhost:8501, a terminal in the clone, the green CI run of the release, and `ai-service/evals/results/` on GitHub.
4. Hide bookmarks, notifications and other tabs. Never show `.env`.
5. Choose the lines marked **test model** or **real model**, whichever is true. Say 15 of 15 for no model: that number comes from scripted answers.
6. For a **real model**, put the key in the clone's `.env` before step 1 and check the provider's usage page. Starting an empty stack, starting the demo account over and the plans of this script take about eight requests, and a free Groq account had 100 a day on 2026-12-28. If the plan's details do not say that the model arranged the week, use the test-model lines or record another day.

## Script

### 1. Purpose and architecture (0:00 to 0:50)

**Show:** the site's first page, then the diagram in the README under [The study plan](../README.md#the-study-plan).

> Hi, I'm ______, and this is Smart Study Planner. Students get exams, assignments and projects from many courses, and it's hard to see what to work on today. This app keeps them in one place and turns free hours into a weekly study plan.
>
> There are three separate services. The browser uses a Streamlit frontend. The frontend talks only to a FastAPI backend. The backend is the only service that reads and writes the database. For a plan, it calls a third service, built with Pydantic AI. That service stores nothing, and the backend checks every answer before saving it.

### 2. A workflow that is really saved (0:50 to 2:10)

**Do:** log in to the demo account. Click **Add a task or exam**. Course: **Statistics**. Type: **Homework**. Title: `Exercise 7: hypothesis tests`. Due date: six days from today. Estimated hours of work: 3. Click the gold button in the window. Refresh the page.

> This is a demo account with made-up data. On top I see today: what the plan holds, and how much I studied. Below are my tasks by due date.
>
> I'll add a homework task that needs three hours. After I add it, it appears in my list. I refresh the page, I'm still logged in, and the task is still there.

**Do:** in the terminal, `docker compose down`, then `docker compose up --wait`. Go back to the site and refresh.

> A refresh alone doesn't prove much, so I'll remove every container and start new ones. The task came back, because the database is on a Docker volume that belongs to the backend.

*Cut the waiting time in the recording, and say so: "I cut the wait here."*

### 3. The AI request and a checked result (2:10 to 3:20)

**Do:** open **Weekly study plan**. Point at the note that the plan is out of date. Click **Update study plan**. Show the new task in the week. Open the line that starts with **Made** at the bottom.

> The app noticed that my tasks changed, and it plans again only when I ask. Now the backend sends my open tasks and free hours to the AI service.
>
> The new homework is in the week. No day has more hours than I'm free, and nothing is planned on its due day.

**Test model:**

> I'm using a test model here, not a real one. The details say so honestly: the model's suggestion broke the rules, so the planning rules calculated this plan. That is the design. The model may suggest an arrangement, but code decides whether it is allowed, and the user always gets a valid plan.

**Real model** (only after a real run was checked; name the model):

> This is a real model, ______. The details say that the model arranged the week and that the planning rules checked it. If it broke a rule, it would be asked again, and then the rules would make the plan.

### 4. Failure and recovery (3:20 to 4:20)

**Do:** `docker compose stop ai-service`. On the plan page, under the same **Made** line, click **Plan the week again** and wait about 15 seconds. The message appears above the button.

> Now I'll break something on purpose, and stop the AI service. The backend tries three times and then gives up. The message says that a plan couldn't be created right now and that my previous plan is kept. It's still here, and my tasks still work.

**Do:** open **Tasks and exams** and back. Then `docker compose up --wait`, open the **Made** line again and click **Plan the week again**.

> I start the service again, ask once more, and the plan is updated.

### 5. Verification and a limit (4:20 to 5:20)

**Show:** `git describe --tags` in the terminal, the CI run of that commit, then the evaluation results.

> This is release v1.0.0, and this is the CI run for exactly this commit. It runs the tests of each service, starts the whole stack, stops the AI service, and uses the app in a real browser.
>
> I also have fifteen evaluation cases for the AI features, including prompt injections.

**Test model:**

> This result is from December 23rd. It's a baseline of simple word searches, with no AI: three of fifteen fully right. It's the score a real model has to beat. On December 28th a real model, gpt-oss-120b on Groq, got eleven of fifteen. In this demo I'm using the test model, and without a real one, importing tasks from text doesn't work.

**Real model:** read the date, the model and the score from the saved results file, then one case it got wrong.

> Thanks for watching.

## After recording

- [ ] Between 4 and 7 minutes, and the student's voice is clear.
- [ ] No key, `.env`, personal email or other people's data is visible.
- [ ] The commit in the video is the one that is submitted.
- [ ] The link opens in a private window, with no request for access.
- [ ] The link is in the README and in the submission message.
