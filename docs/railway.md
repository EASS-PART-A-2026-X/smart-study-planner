# Hosting on Railway

How to put the three services on Railway. **The site is live at <https://smartstudyplanner.up.railway.app/>**; the student deployed it. The images were first rehearsed on one computer (see [What was checked](#what-was-checked)). Railway's limits below were read in its documentation on 2026-12-28 and can change.

```
browser --https/wss--> frontend (public) --private network--> backend (volume) --private network--> ai-service
```

## Plan limits

| | Trial (new accounts) | Free (after the trial) | This project needs |
|---|---|---|---|
| Credit | $5 once, for up to 30 days | $5 of usage a month | see [Memory and cost](#memory-and-cost) |
| Services in a project | 5 | 3 | 3 |
| Memory per service | 1 GB | 0.5 GB | at most 268 MB measured |
| Volumes | 3, of 0.5 GB | 1, of 0.5 GB | 1, under 1 MB so far |
| Sleeps when idle | no | yes, after 5 to 10 minutes | better awake |
| Credit card | no | no | |

Sources: [Free plan and trial](https://docs.railway.com/pricing/free-plan), [plans](https://docs.railway.com/pricing/plans), [volume limits](https://docs.railway.com/volumes/reference).

It is **not free without limits**:

- When the credit runs out, the services stop. After the trial they stay stopped until the account moves to Free or a paid plan and they are deployed again.
- Railway deletes a trial account's volumes 30 days after its credit expires.
- An account that Railway cannot verify through GitHub gets a limited trial, with [restricted outbound network](https://docs.railway.com/pricing/free-plan). The check is automatic and Railway does not answer requests about it. The app itself does not need outbound network, but a hosted AI model such as Groq does.
- On Free, a service [sleeps](https://docs.railway.com/deployments/serverless) when it has sent nothing for 5 to 10 minutes, and a request wakes it, also one from another service. The first request can fail with 502 or take longer than the 2 seconds this app waits for a connection. The page then shows an error, and a second try should work. Healthchecks do not keep such a service awake.

## Settings

Set these in Railway's dashboard. There is no `railway.toml` on purpose: [new services cannot use it](https://docs.railway.com/infrastructure-as-code#iac-vs-config-as-code), and Railway stops reading existing files on 2027-01-01.

| | ai-service | backend | frontend |
|---|---|---|---|
| Service name | `ai-service` | `backend` | `frontend` |
| Root directory | `/ai-service` | `/backend` | `/frontend` |
| Build | its `Dockerfile` | its `Dockerfile` | its `Dockerfile` |
| Start command | leave empty | leave empty | leave empty |
| Healthcheck path | `/health` | `/health` | `/_stcore/health` |
| Volume | none | mount path `/app/data` | none |
| Public domain | **none** | **none** | generate one, port 8080 |
| Restart policy | On Failure | On Failure | On Failure |
| Replicas | 1 | 1 (a volume allows only one) | 1 |

The variables, with placeholder values, are in [`deploy/railway.env.example`](../deploy/railway.env.example).

- **Order:** start from three empty services. Set the names, root directories, variables and the volume, then connect the repository, so that the first build already has everything. Generate the domain last.
- **Ports:** Railway checks health on `PORT`, and every image listens on it. The ports are fixed so that the private addresses are known.
- **Volume and root:** Railway mounts volumes as root and [asks for `RAILWAY_RUN_UID=0`](https://docs.railway.com/volumes#permissions). `backend/start.sh` then gives the folder to `appuser` and starts the server without root's rights.
- **Restarts:** Railway [keeps checking health](https://docs.railway.com/deployments/healthchecks#continuous-healthchecks) after a deployment, and restarts a service that does not answer, [at most 10 times](https://docs.railway.com/deployments/restart-policy#plan-limitations) on Trial and Free. So the backend's `/health` answers even when every worker thread is busy.
- **Region:** if a region can be chosen, use the same one for all three. Calls between regions are slower.
- **WebSocket:** Streamlit needs one, and [Railway supports it](https://docs.railway.com/networking/public-networking/specs-and-limits) over HTTP/1.1. The proxy always sends `X-Forwarded-Proto: https`, which is what makes the login cookie `Secure`. Streamlit's origin check stays on: a page from the same address is accepted and another site gets 403. Do not turn off `enableCORS` or `enableXsrfProtection`. If the page stays blank, compare the `Origin` and `Host` headers first.
- **No demo account.** Only Docker Compose creates it. Never run `scripts/demo_data.py` against the public site: its password is in this repository.

## A real model, or not

The site can be published without a model. This is a decision for the owner:

| | `AI_MODEL=test` | `AI_MODEL=groq:openai/gpt-oss-120b` |
|---|---|---|
| Weekly plans | made by the planning rules | the model arranges the week, and the rules check it |
| Importing tasks, describing a change | says that the feature is not available here yet | works, with a preview to confirm |
| Key | none | `GROQ_API_KEY`, on `ai-service` only |
| What leaves the site, apart from [anonymous events](../README.md#anonymous-events) if they are on | nothing | titles, courses, dates, notes and pasted text go to Groq |
| Limit | none | shared by all visitors |

With a real model:

- **The quota is shared, and anyone can use it up.** A free Groq account had 100 requests a day and 8,000 tokens a minute for this model on 2026-12-28. The limit belongs to the [organization, not to the key](https://console.groq.com/docs/rate-limits), so a second key adds nothing, and work on your computer uses the same quota. A plan takes about two requests, an import or a change usually one. Sign-up is open and there is no limit per user.
- **At the limit** plans are made by the rules, and the other two features do not work until the limit resets. Saved data stays.
- **How good it is:** 11 of 15 cases fully right in one run on synthetic texts, where simple word searches got 3 ([results](../ai-service/evals/results/2026-12-28-groq-openai-gpt-oss-120b.md)). The instructions were changed after that run and the full set was not run again. The model can miss an item without saying so, which is why nothing is saved without a preview.
- **The key:** the owner types it into Railway's page, on `ai-service` only, and then chooses **Seal** in the variable's 3-dot menu. The service still gets a [sealed value](https://docs.railway.com/variables#sealed-variables), but nobody can read it again in Railway, and it cannot be unsealed. Use a separate key for the site, so that it can be deleted without touching the others.
- **To switch it off,** set `AI_MODEL=test` and deploy the change. The data is not affected.

## Before publishing

On this computer, with Docker running (under a minute after the build):

```bash
docker compose -f deploy/compose.hosted.yml up --build --wait
python scripts/check_hosted.py --rehearsal
docker compose -f deploy/compose.hosted.yml down --volumes     # deletes the rehearsal's own data only
```

Then, in Railway:

- [ ] CI on `main` is green.
- [ ] `backend` and `ai-service` have no public domain and no TCP proxy.
- [ ] The volume is on `backend`, at `/app/data`.
- [ ] No variable still holds a placeholder, and the staged changes were deployed: Railway [applies variables only then](https://docs.railway.com/variables).
- [ ] With a real model: the key is only on `ai-service`, and sealed.
- [ ] No payment method was added, unless that was a decision.

## After publishing

A deployment is verified only when these pass on its own address:

```bash
python scripts/check_hosted.py https://SITE
cd frontend && uv run pytest e2e/test_e2e.py e2e/test_refresh.py --base-url https://SITE --browser-channel chrome
```

The second line signs up a few throwaway accounts (`e2e-...@example.com`) with made-up data, which stay there. It adds, finishes and deletes a task, and checks that a refresh keeps the login and that its cookie is `Secure` and `HttpOnly`. By hand:

- [ ] All three services show a passed healthcheck.
- [ ] Build a plan, then redeploy `backend`: the plan is still there. A short break is expected, because a volume allows only one running copy.
- [ ] `demo@example.com` cannot log in.
- [ ] Open the address on a phone, on mobile data.
- [ ] With a real model, and made-up text only: import one task, describe one change, and build a plan whose details say `The AI model arranged this week`. This takes about four requests. A passed healthcheck does not show that the key works.
- [ ] With a real model: the log of `ai-service` has no `provider: status=` line.
- [ ] After a day, compare the usage page with the estimate below, and try a manual backup. Railway allows [10 per volume, up to half its size](https://docs.railway.com/volumes/backups#volume-backup-limits); its pages do not say whether Trial and Free include them.

**Roll back:** in the service's Deployments tab, choose the previous deployment. Railway keeps its image for 24 hours on Trial and Free; after that, redeploy the older commit. Rolling back code does not change the data.

## What stands in the way

| | State | Blocks publishing? |
|---|---|---|
| Railway account, connected to GitHub | done by the student | no |
| Sign-up is open to anyone, with no limit on login attempts, email check, password reset or account deletion | known limits | a decision: fine for a course demo with made-up data, not for real users |
| Hosted AI model | the student connected Groq on the public site; a test there is not recorded yet | no, but a decision: see [A real model, or not](#a-real-model-or-not) |
| PostHog analytics | written, off until `POSTHOG_KEY` is set on `backend`; see [Anonymous events](../README.md#anonymous-events) | no, but the lecturer asked for it |
| Backups | manual only | no, but data can be lost |

## Memory and cost

Measured on 2026-12-23 with Docker, with 512 MB and 1 CPU for each service and no swap:

| | Idle, just started | Highest |
|---|---|---|
| frontend | 71 MB | 92 MB |
| backend | 102 MB | 268 MB |
| ai-service | 87 MB | 125 MB |

"Highest" covers 100 people signing up at once, 20 users building plans with 10 open browsers, and 5 PDF files of 4.7 MB at once. With the client of a hosted model loaded, the AI service reached 118 MB; no real model was called in these measurements. On 2026-12-28, with Groq's package added, the AI service held 92 MB after a few plans by the rules.

The first run of this test killed the backend at 20 logins at once. Password hashing now takes turns and gives its memory back.

**Estimate, not a promise.** Idle, with a health request every 5 seconds, the three services together held 0.27 GB and used 0.02 of a processor. At [Railway's prices](https://docs.railway.com/pricing/plans#resource-usage-pricing) ($10 per GB and $20 per vCPU a month) that is about $2.70 + $0.40 = **$3.10 a month**, before any use, storage and traffic. This assumes that Railway's machines behave like this one. $5 leaves room for a demo, not for steady traffic.

Bursts of requests: 100 sign-ups in the same second on one CPU took 7 seconds, and all succeeded. Before, 60 requests at once could lock the backend for 30 seconds and end in `500`: every thread was waiting for one of 15 database connections, and the requests that held them were waiting for a thread. Each request now opens its own connection (`backend/app/db.py`).

## What was checked

On one computer, with [`deploy/compose.hosted.yml`](../deploy/compose.hosted.yml) (0.5 GB and 1 CPU each, ports from `PORT`, only the frontend reachable):

- A real browser over HTTPS and a domain name, through a small proxy: sign up, a secure cookie, a course, a task, a plan, a refresh.
- Restarting and then replacing every container: tasks, plan and login stayed.
- A volume owned by root: without the change the backend cannot open the database; with it, it can, and the server runs without root's rights.
- Names with both IPv4 and IPv6 addresses.
- `SIGKILL` in the middle of writing, four times: all 39 confirmed tasks were there after the restart, and SQLite's integrity check passed.
- WebSocket: `101` from the site's own address, `403` from another one.

`scripts/check_hosted.py --rehearsal` repeats what can be automated, here and in CI on every pull request: the root-owned volume, `PORT`, 0.5 GB, only the frontend published, the API hidden, the origin checks, no demo account, and data that survives replacing every container.

**With a real model,** on 2026-12-28, through the three services on this computer and not in this rehearsal: importing a task and describing a change in a browser, in English and Hebrew, on a desktop and at a phone's width, and a plan arranged by the model, in English on a desktop. All with `groq:openai/gpt-oss-120b` and made-up data.

**On the public site,** on 2026-12-29, `python scripts/check_hosted.py` passed: the page and its health check answer, the API is not reachable through the site, another site cannot open its connection, and the login cookie needs a real ticket. This check does not log in, so it does not show that saving data or making a plan works there.

The rest of [After publishing](#after-publishing) is not recorded yet. **Not checked:**

- Railway's private network and volume, waking from sleep, and the real cost.
- Groq from Railway: a plan, an import and a change that show the model answering there.
- Several people using a real model at once, and what the AI service needs in memory then.
- The site on a real phone. A phone's width was checked in a desktop browser.
