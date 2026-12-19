# FlowPilot modifications (relative to CIRRUS-K)

This is the authoritative list of what differs from the original. It was produced by applying the *same rename* to a pristine copy of CIRRUS-K and diffing it against this repository, so anything not listed here is unchanged apart from names.

**Development approach:** implemented with AI assistance (Claude, by Anthropic) at the request of Manoj M., then verified by running the test suite and the application (see [TESTING.md](TESTING.md)). Understand each stage below before presenting it as your own work; the [code walkthrough](learning/code-walkthrough.md) and [interview guide](learning/interview-guide.md) are written for that.

## Scale of the change

| Area | Files | Change |
|---|---|---|
| New source modules | `app/api_models.py`, `app/scheduler/strategies.py`, `status.py`, `comparison.py` | 279 lines |
| Modified source | `app/main.py` (+207/−27), `app/scheduler/engine.py` (+142/−42), `app/schemas.py` (+77/−7), `app/workers/runtime.py` (+53/−44, mostly re-indentation), `app/cli.py` (+3/−1) | |
| Dashboard | `app/static/app.js` (+97/−16), `index.html` (+4/−3), `styles.css` (+17/−1) | |
| New tests | 8 new test files | 598 lines, 59 tests; +1 in `test_dashboard.py`; shared fixture in `conftest.py` |
| Rename + formatting | `app/orchestration/kubernetes.py` (renamed labels; reformatted with `ruff format`) |
| Rename only | `infrastructure/**`, `Dockerfile`, `docker-compose*.yml`, `.github/`, `migrations/`, `workloads/`, `benchmarks/`, `docs/` (old pages), other tests | names/labels only |

## Stage 0 – Rename and attribution

- **Existing:** project named CIRRUS-K, env prefix `CIRRUS_`, CLI `cirrus`, `LICENSE` text truncated after the warranty disclaimer.
- **Change:** mechanical, ordered rename (95 files rewritten, 3 paths renamed); original copyright line kept; standard MIT liability paragraph restored; `NOTICE.md`, `CONTRIBUTORS.md` added; LF line endings (`start.bat` stays CRLF).
- **Verified:** after the rename the original 16 tests, ruff and mypy still pass; `alembic upgrade head` works with the new prefix; the inherited benchmark reproduces its checked-in numbers exactly.

## Stage 1 – Scheduling decision visibility *(priority 1)*

- **Existing:** `_select_worker` returned `(worker, score, reason)`; for *every* strategy the workers not chosen were recorded as `"lower CARS score than <worker>"`, which is false for FIFO and Round Robin. The CARS score was a single number with no breakdown.
- **Change (`app/scheduler/engine.py`):** `_select_worker` now returns a `Placement` (worker, score, reason, `not_chosen`). CARS computes its five terms once (`cars_terms`) and the reason string shows them; each strategy writes its own `not_chosen` explanations. The CARS formula and tie-break are unchanged (existing scheduler test still passes).
- **Tests:** `test_cars_decision_records_score_breakdown_and_runner_up_reason`, `test_non_cars_strategies_never_blame_a_cars_score` (×3 strategies). *Mutation check:* re-introducing the old message makes the FIFO case fail.

## Stage 2 – New `least_loaded` strategy and single strategy list

- **Existing:** the set `{"cars","fifo","round_robin"}` was written separately in the API layer and in `dispatch`.
- **Change:** `app/scheduler/strategies.py` holds the names; `engine.py`, `schemas.py` and the dashboard use it. `least_loaded` picks the worker with the highest free-CPU fraction (`free_cpu / cpu_capacity`), tie-break on free-memory fraction, then worker ID, and says so when there is a tie. `dispatch` logs a warning when a stored batch has an unknown scheduler before falling back to CARS.
- **Tests:** `test_least_loaded_picks_idle_worker_while_cars_packs_onto_busy_one` (same cluster, two strategies, two different answers), the tie test, and the unknown-scheduler warning test.

## Stage 3 – Request validation *(priority 3)*

- **Existing:** `BatchCreate.scheduler` was any string checked by hand in the endpoint; `parameters` was an unchecked dict. Measured on the original code: `adapters: ["ngspice"]` → **HTTP 500**; `adapters: {"circut": …}` (typo) → accepted and silently ignored.
- **Change (`app/schemas.py`):** Pydantic validators for `scheduler` (normalised to lower case), `parameters.adapters/licenses/scripts` (type, valid stage names, known adapters), blank names (stripped, ≥1 char) and worker `tools` (non-empty, no blanks). The hand-written checks in `app/main.py` were removed (single source of truth).
- **Behaviour change:** invalid input now returns FastAPI's standard 422 (a list with `loc` and `msg`). Stage-name typos that used to be ignored are now rejected.
- **Tests:** `tests/unit/test_schemas.py` (14), `tests/integration/test_api_validation.py` (6) including "invalid requests leave no partial batch".

## Stage 4 – Execution status tracking *(priority 4)*

- **Existing:** only per-task states and a raw count; the client had to work out whether a batch was finished or failed. Attempt history was stored but never exposed.
- **Change:** `app/scheduler/status.py` (`summarize_batch`, a pure function) derives `QUEUED / RUNNING / SUCCEEDED / FAILED / PARTIAL / CANCELLED` and `progress_percent`. Added to the batch detail; new `GET /api/v1/batches/{id}/status` and `GET /api/v1/tasks/{id}/timeline` with response models in `app/api_models.py`.
- **Tests:** `test_status.py` (12 table-driven cases), `test_status_tracking.py` (7: queued → running → succeeded, permanent failure, pruning → `PARTIAL`, retries visible in the timeline, 404s).

## Stage 5 – Error handling *(priority 5)*

- **Existing:** `run_worker`'s loop had no protection: one transient exception ended the worker thread. Database/DAG errors reached clients as bare 500s.
- **Change:** `run_worker` catches, logs and backs off (`error_backoff_seconds`) per iteration; `app/main.py` handlers: `OperationalError` → 503, other `SQLAlchemyError` → 500 JSON, `DAGError` → 422; none leak SQL or credentials.
- **Tests:** `test_error_handling.py` (4). *Mutation check:* removing the worker `try/except` makes the resilience test fail.

## Stage 6 – Scheduler comparison dashboard *(priority 2)*

- **Existing:** a *simulated* benchmark page only; nothing compared real runs.
- **Change:** `app/scheduler/comparison.py` (`compare_strategies`, pure) and `GET /api/v1/scheduler/comparison` aggregate per strategy: batches, tasks, succeeded/failed/cancelled, cache hits, mean queue wait, mean execution time, mean batch time. The **Compare schedulers** page shows them and has a demo that submits one batch per strategy *sequentially* with a unique `comparison_group` so the artifact cache cannot answer one strategy with another's results.
- **Tests:** `test_comparison.py` (hand-calculated expected values, naive vs aware datetimes), `test_scheduler_comparison.py` (one batch per strategy; and a test showing identical workloads hit the cache, which is why the demo varies them).
- **Caveat:** results are measurements of one local machine and are noisy; see README "Known limitations".

## Stage 7 – Dashboard fixes and UI (priority "improve the dashboard")

- **Existing bugs found by running the original in headless Chromium:** `render()` was called but never defined (header always "Backend unavailable", pages never refreshed); badge classes were upper-case in CSS but lower-case in the HTML (no colours); the benchmark chart used an invalid CSS property.
- **Change:** defined `render()` (skips the Submit and Benchmarks pages so a form is never wiped), readable API errors, batch status + progress bars, task error column, **Details** timeline, decision reasons, *Compare schedulers* page, `least_loaded` option.
- **Tests:** `test_dashboard_script_defines_render_and_every_nav_page_has_a_title` (fails if `render` is removed). The dashboard was also driven manually in headless Chromium (no JS errors, demo completed); no automated browser test is included.

## Stage 8 – Documentation *(priority 7)*

README, `NOTICE.md`, `CONTRIBUTORS.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/INSTALLATION.md`, `docs/TESTING.md`, this file, `docs/learning/*`, architecture diagram (`docs/images/architecture.svg`), updated `docs/architecture/*.md` and `docs/api/overview.md`, `docs/screenshots/README.md` (placeholders).

## Deliberately not changed

Capacity/licence reservation, retry and recovery logic, artifact cache, database models and migrations, Kubernetes controller, Terraform/Ansible, the simulated benchmark and its results. The Python package is still named `app`.
