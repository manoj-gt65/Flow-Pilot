# Interview and portfolio guide

## 1. Describe it honestly (this protects you)

Interviewers will open the repository and the commit diff. The strongest position is the true one:

> "FlowPilot is my extended version of an open-source MIT-licensed scheduler called CIRRUS-K. I studied the architecture, then added scheduling-decision explanations, a fourth strategy, request validation, batch status tracking, error handling, a comparison dashboard and about sixty tests. I used an AI assistant while developing it and verified the work by running the tests and the app."

**Do not say** you designed the original scheduler, the DAG engine, the worker runtime or the Kubernetes/Terraform files. They are inherited (see `NOTICE.md`). **Do not quote** benchmark numbers as your results; the benchmark is the original's, and the local comparison is noisy.

## 2. Pitches

**30 seconds.** "It's a job scheduling platform. You submit batches of simulation jobs, each becomes a five-stage dependency graph, and a scheduler decides which worker runs each task. I extended it so every scheduling decision explains itself, added a least-loaded strategy, a status/progress API and a dashboard that compares strategies using real run data. Built with FastAPI, SQLAlchemy and pytest."

**2 minutes.** Add: the problem (matching tasks to workers under CPU, memory, tool and licence constraints), the task state machine, the retry/recovery model (heartbeat watchdog), and one change you can talk about deeply (pick from section 4).

## 3. Resume bullets you can defend

Use only what is true for you after you have read the code:

- "Extended an open-source FastAPI/SQLAlchemy job-scheduling platform: added a Least-Loaded strategy and per-decision explanations (CARS score breakdown, reason each worker was not chosen)."
- "Added batch status/progress tracking and task-timeline endpoints; wrote Pydantic validation that turned several HTTP 500 cases into clear 422 errors."
- "Hardened worker loop and API error handling (503/500 JSON handlers, retrying worker loop); added 60 pytest tests (suite 16 → 76) including regression tests verified to fail when the original bugs are restored."
- "Found and fixed a dashboard bug (undefined `render()`) by running the original app in headless Chromium."

Avoid numbers you cannot reproduce (throughput, speed-ups).

## 4. Deep-dive topics (be ready to whiteboard)

1. **Task state machine** – draw the FSM from the walkthrough; explain why a failed prerequisite cancels downstream tasks.
2. **Why decisions need reasons** – debugging and trust; show the original bug where FIFO claimed "lower CARS score", and how the `Placement` dataclass fixes it.
3. **CARS vs Least Loaded** – CARS packs (tight fit keeps other workers free for big tasks); Least Loaded spreads (lower contention per worker). Show the test where the same cluster gives different answers.
4. **Pure functions for testability** – `summarize_batch` and `compare_strategies` take plain data, so tests need no database.
5. **Validation at the boundary** – bad input should be rejected with a precise message before touching the database; the original returned 500 for some inputs.
6. **Failure handling** – watchdog (heartbeat) recovery, retry with exponential back-off, and why the worker loop must not die on a transient database error.
7. **Cache pitfalls in measurement** – identical workloads hit the artifact cache, making the second strategy look faster; the demo avoids it with a unique `comparison_group`; there is a test demonstrating the problem.
8. **Mutation checking** – how you confirmed tests can fail (temporarily re-introducing a bug).

## 5. Questions you should expect, with honest answers

**Is the comparison scientifically valid?** "No. It measures real runs on one machine with 0.25-second worker polling; small differences are noise. I show the sample sizes and a note on the page. The simulated benchmark from the original is deterministic, but it does not include my new strategy."

**Why is `least_loaded` useful?** "It spreads work across workers, which reduces contention when tasks are similar; CARS packs tightly, which preserves large free blocks. Which is better depends on the workload; I have not proven either is faster."

**What happens if a worker dies?** "Heartbeats stop; `recover_stale` marks it unhealthy, returns `SCHEDULED` tasks to `READY`, moves `RUNNING` tasks to `RETRYING` or `FAILED` after the attempt limit, releases licences and records events."

**What would you improve next?** Persist per-state transition times (the timeline is built from attempts, decisions and events, not every transition); test the PostgreSQL path (the inherited scheduler uses row locks, `FOR UPDATE SKIP LOCKED`, which SQLite ignores, so my SQLite-only tests cannot prove them); give the dashboard token support; add the new strategy to the simulated benchmark; add a browser-level test; fix Round Robin's rotation counter.

**What did you not test?** "Docker, Kubernetes, Terraform, Ansible, Redis/MinIO against real services, Windows `start.bat`, and Python 3.11 specifically; I tested Python 3.12." (see `docs/TESTING.md`)

**What was the hardest bug?** A good, true answer: the original dashboard called `render()` but never defined it, so the header always said "Backend unavailable"; the cause was hidden by a `try/catch` that reported every error as a backend outage. The fix also separated render errors from network errors.

**Did you write this yourself?** Answer with section 1. If asked about specific code, be able to explain it; practise with the exercises at the end of the walkthrough.

## 6. Five-minute demo script

1. `flowpilot api` → open the dashboard (Overview).
2. **Submit workload** → scheduler *Least Loaded*, 4 candidates, submit.
3. **Simulation batches** → point at status and progress bar.
4. **Task monitor → Details** on a task → read the decision reason and "not chosen" list.
5. **Compare schedulers → Run demo** → explain sequential runs, the unique group, and why the differences are noise.
6. Open `/docs` → try `GET /api/v1/batches/{id}/status` and an invalid POST to show the 422.
7. Show the test run (`python -m pytest`) and one mutation example if time allows.

## 7. Things to read before an interview

`app/scheduler/engine.py` (`dispatch`, `_select_worker`, `recover_stale`), `app/scheduler/status.py`, `app/schemas.py`, `app/workers/runtime.py` (`run_worker`), and the tests for each. Re-read `docs/MODIFICATIONS.md` so you can state, per stage, the *before*, the *after* and the *evidence*.
