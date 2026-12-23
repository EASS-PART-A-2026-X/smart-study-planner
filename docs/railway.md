# Hosting on Railway

How to put the three services on Railway. **Nothing is deployed yet.** The images were rehearsed on one computer (see [What was checked](#what-was-checked)), not on Railway itself. Railway's limits below were read in its documentation on 2026-12-23 and can change.

```
browser --https/wss--> frontend (public) --private network--> backend (volume) --private network--> ai-service
```

## Plan limits

| | Trial (new accounts) | Free (after the trial) | This project needs |
|---|---|---|---|
| Credit | $5 once, for up to 30 days | $5 of usage a month | see [Memory and cost](#memory-and-cost) |
| Services in a project | 5 | 3 | 3 |
| Memory per service | 1 GB | 0.5 GB | at most 265 MB measured |
| Volumes | 3, of 0.5 GB | 1, of 0.5 GB | 1, under 1 MB so far |
| Sleeps when idle | no | yes, after 5 to 10 minutes | better awake |
| Credit card | no | no | |

Sources: [Free plan and trial](https://docs.railway.com/pricing/free-plan), [plans](https://docs.railway.com/pricing/plans), [volume limits](https://docs.railway.com/volumes/reference).

It is **not free without limits**:

- When the credit runs out, the services stop. After the trial they stay stopped until the account moves to Free or a paid plan and they are deployed again.
- Railway deletes a trial account's volumes 30 days after its credit expires.
- An account that Railway cannot verify through GitHub gets a limited trial, with restricted outbound network. The app itself does not need outbound network, but a hosted AI model does.
- On Free, the first request to a sleeping service can fail with 502 or take longer than the 2 seconds this app waits for a connection. The page then shows an error, and a second try should work.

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
- **WebSocket:** Streamlit needs one, and Railway supports it. Streamlit's origin check stays on: a page from the same address is accepted and another site gets 403. Do not turn off `enableCORS` or `enableXsrfProtection`. If the page stays blank, compare the `Origin` and `Host` headers first.
- **No demo account.** Only Docker Compose creates it. Never run `scripts/demo_data.py` against the public site: its password is in this repository.

## Before publishing

- [ ] CI on `main` is green.
- [ ] `backend` and `ai-service` have no public domain and no TCP proxy.
- [ ] The volume is on `backend`, at `/app/data`.
- [ ] No variable still holds a placeholder.
- [ ] No payment method was added, unless that was a decision.

## After publishing

- [ ] All three services show a passed healthcheck.
- [ ] Sign up with a made-up address, add a course and a task, build a plan.
- [ ] Refresh: still logged in. In the browser's tools, the `planner_session` cookie is `Secure` and `HttpOnly`.
- [ ] Redeploy `backend`: the task and the plan are still there. A short break is expected, because a volume allows only one running copy.
- [ ] `demo@example.com` cannot log in.
- [ ] Open the address on a phone, on mobile data.
- [ ] After a day, compare the usage page with the estimate below, and make a manual backup.

**Roll back:** in the service's Deployments tab, choose the previous deployment. Railway keeps its image for 24 hours on Trial and Free; after that, redeploy the older commit. Rolling back code does not change the data.

## What stands in the way

| | State | Blocks publishing? |
|---|---|---|
| Railway account, connected to GitHub | does not exist; the owner opens it | yes |
| Sign-up is open to anyone, with no limit on login attempts, email check, password reset or account deletion | known limits | a decision: fine for a course demo with made-up data, not for real users |
| Hosted AI model | no key; `AI_MODEL=test` | no: plans are built by the rules, but importing tasks and changing the free time in your own words show an error |
| PostHog analytics | not written, no key | no, but the lecturer asked for it |
| Backups | manual only | no, but data can be lost |

## Memory and cost

Measured on 2026-12-23 with Docker, with 512 MB and 1 CPU for each service and no swap:

| | Idle, just started | Highest |
|---|---|---|
| frontend | 71 MB | 92 MB |
| backend | 102 MB | 265 MB |
| ai-service | 87 MB | 125 MB |

"Highest" covers 40 people signing up and logging in at once, 20 users building plans with 10 open browsers, and 5 PDF files of 4.7 MB at once. With the client of a hosted model loaded, the AI service reached 118 MB; no real model was called.

The first run of this test killed the backend at 20 logins at once. Password hashing now takes turns and gives its memory back.

**Estimate, not a promise:** about 260 MB held around the clock costs about $2.60 a month at $10 per GB, plus processor time and storage. Use raises it. That is under $5, but not by much.

With 60 logins in the same second on one CPU, some requests waited 30 seconds for a database connection and failed. That limit was there before and is not fixed.

## What was checked

On one computer, with [`deploy/compose.hosted.yml`](../deploy/compose.hosted.yml) (0.5 GB and 1 CPU each, ports from `PORT`, only the frontend reachable):

- A real browser over HTTPS and a domain name, through a small proxy: sign up, a secure cookie, a course, a task, a plan, a refresh.
- Restarting and then replacing every container: tasks, plan and login stayed.
- A volume owned by root: without the change the backend cannot open the database; with it, it can, and the server runs without root's rights.
- Names with both IPv4 and IPv6 addresses.

**Not checked:** Railway's own builder, proxy, network and volume; waking from sleep; the real cost.
