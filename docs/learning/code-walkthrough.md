# Code walkthrough for beginners

Written for an Electronics and Communication Engineering student who knows C/Python basics but is new to backend software. Legend: **[orig]** = inherited from CIRRUS-K, **[FP]** = added or changed in FlowPilot.

## 1. The big picture in plain words

You submit a **batch** of **candidates** (think: design variants to simulate). Each candidate becomes **five tasks in a chain** (a *DAG*, a graph with no loops):

```
screen → circuit → em → extraction → evaluation
```

A task may only start when the task before it has **succeeded**. The **scheduler** decides *which worker* runs each ready task. **Workers** execute tasks and report back. Everything is saved in a **database**, so you can look at the state at any time through the **REST API** or the **dashboard**.

Hardware analogies that help in interviews:

| Software idea | Hardware idea |
|---|---|
| Task states (below) | A finite-state machine (FSM) |
| Scheduler choosing a worker | A bus **arbiter** choosing which master gets the bus |
| Worker | A processor core with limited resources (CPU, memory, slots) |
| DAG dependencies | Data/timing dependencies between pipeline stages |
| Licence tokens | A **semaphore** with N tokens (only N users at once) |
| Worker heartbeat + stale recovery | A **watchdog timer** |
| Artifact cache (hash of inputs) | Memoisation / a lookup table: same inputs → reuse the output |
| Retry with back-off | Re-transmission with exponential back-off in a network protocol |

### Task life cycle (the FSM)

```
PENDING ──deps done──▶ READY ──scheduler picks worker──▶ SCHEDULED ──worker starts──▶ RUNNING ──▶ SUCCEEDED
                         ▲                                                              │ error, attempts left
                         └───────────────── RETRYING (wait, then READY) ◀───────────────┘
RUNNING ──error, no attempts left──▶ FAILED          any non-finished task ──cancelled──▶ CANCELLED
```

Terminal states: `SUCCEEDED`, `FAILED`, `CANCELLED`. A failed or cancelled task cancels everything after it in the chain.

## 2. Module by module

For each module: **Purpose · Input · Processing · Output · Connections**.

### `app/main.py` – the REST API [orig, extended by FP]

- **Purpose:** the front door. Receives requests, saves/reads data, serves the dashboard.
- **Input:** HTTP requests (JSON bodies, URL parameters).
- **Processing:** `create_batch` validates the request, creates one `Batch`, a `Candidate` for each item, five `Task` rows per candidate (screen/circuit/em/extraction/evaluation with their CPU and memory needs), and the dependency rows; then calls `refresh_ready` so the first stage becomes `READY`. Read endpoints query the database and shape the JSON.
- **Output:** JSON responses; the dashboard HTML/JS/CSS; Prometheus text at `/metrics`.
- **Connections:** uses `schemas.py` (validation), `models` (tables), `scheduler.engine.refresh_ready`, `scheduler.status` **[FP]**, `scheduler.comparison` **[FP]**, `api_models.py` **[FP]**.
- **[FP] added here:** `GET /batches/{id}/status`, `GET /tasks/{id}/timeline`, `GET /scheduler/comparison`, three exception handlers (503 database unavailable, 500 database error, 422 invalid DAG), `status` and `progress_percent` in the batch detail.

### `app/schemas.py` – request validation [orig, extended by FP]

- **Purpose:** reject bad input *before* it touches the database.
- **Input:** the JSON body parsed into Python values.
- **Processing:** Pydantic checks types and ranges. **[FP]** validators also check: `scheduler` is one of the four names (any letter case); `parameters.adapters/licenses/scripts` are objects; stage names are valid (so `"circut"` is caught); adapter names are known; names are not blank; a worker advertises at least one tool.
- **Output:** a clean validated object, or an HTTP 422 explaining which field is wrong.
- **Connections:** imported by `main.py`; takes the list of strategies from `scheduler/strategies.py`.
- **Why it matters:** before this change, `"adapters": ["ngspice"]` crashed the server with HTTP 500.

### `app/models/entities.py` – database tables [orig]

- **Purpose:** the shape of the stored data (SQLAlchemy classes = tables).
- **Tables:** `batches`, `candidates`, `tasks`, `task_dependencies`, `workers`, `license_pools`, `license_leases`, `artifacts`, `execution_attempts`, `scheduling_decisions`, `system_events`.
- **Connections:** every other module reads/writes these. `TaskState` is the FSM above.
- **Good to know:** `execution_attempts` and `scheduling_decisions` hold the history that the **[FP]** timeline endpoint now exposes.

### `app/workflows/dag.py` – DAG validation [orig]

- **Purpose:** prove a workflow graph has no cycles and no missing nodes.
- **Input:** node names and `(from, to)` edges. **Processing:** topological sort (repeatedly remove nodes with no unmet dependencies; if some remain, there is a cycle). **Output:** a valid order, or `DAGError`.
- **Connections:** called by `create_batch`. **[FP]** `DAGError` now returns HTTP 422 instead of a crash.

### `app/scheduler/engine.py` – the scheduler core [orig core, FP changes in `_select_worker`/`dispatch`]

This is the most important file. Read it in this order:

1. **`refresh_ready(session)`** – *Input:* the database. *Processing:* for each `PENDING`/`RETRYING` task, look at its dependencies; all `SUCCEEDED` → `READY`; any `FAILED`/`CANCELLED` → this task becomes `CANCELLED`; a `RETRYING` task waits until its back-off time. *Output:* updated task states.
2. **`_worker_capacity`** – free CPU, free memory and free slots of a worker = its capacity minus what its `SCHEDULED`/`RUNNING` tasks reserved.
3. **`_candidate_workers`** – which workers *could* run a task: healthy, free slot, enough CPU and memory, has the required tool. Everyone else gets a written rejection reason ("insufficient CPU…").
4. **`_select_worker`** **[FP rewritten]** – among eligible workers, applies the chosen strategy and returns a `Placement` (worker, score, reason, and why every other eligible worker lost). Strategies:
   - *CARS:* `2×cpu_fit + memory_fit + 0.25×tool_affinity + 0.2/free_slots − 0.1×failures`; highest score wins (ties: higher worker ID). `cpu_fit` is high when the worker's free CPU is *close to* what the task needs (tight fit).
   - *FIFO:* first eligible worker by ID. *Round Robin:* rotate by the number of past decisions. **Least Loaded [FP]:** largest `free_cpu / capacity`.
5. **`dispatch(session)`** – for each `READY` task: choose the strategy (batch setting, with a logged fallback to CARS if unknown **[FP]**); reuse a cached result if one exists; check the licence pool; find eligible workers; call `_select_worker`; lease the licence; set the task `SCHEDULED` and save a `SchedulingDecision` with the reason. If nothing can run, save one "no worker available" decision with the rejection reasons.
6. **`recover_stale(session)`** – the watchdog: a worker with no heartbeat for `worker_stale_seconds` is marked unhealthy; its `SCHEDULED` tasks go back to `READY`; its `RUNNING` tasks go to `RETRYING` (or `FAILED` after the maximum attempts); licences are released; an event is recorded.

- **Connections:** called by the worker loop (`workers/runtime.py`) and the Kubernetes controller; uses `licensing`, `artifacts`, `models`, `strategies`.

### `app/scheduler/strategies.py` [FP]

- **Purpose:** the one place that lists strategy names and display labels. **Input:** none. **Output:** constants `SUPPORTED_STRATEGIES`, `STRATEGY_LABELS`, `DEFAULT_STRATEGY`, `is_supported`. **Connections:** `schemas.py`, `engine.py`, `comparison.py`.

### `app/scheduler/status.py` [FP]

- **Purpose:** answer "is my batch done, and did it work?".
- **Input:** the list of task-state strings. **Processing:** counts terminal and in-flight tasks; if all are terminal → `FAILED` (any failure), `CANCELLED` (all cancelled), `PARTIAL` (some cancelled, e.g. pruning) or `SUCCEEDED`; otherwise `RUNNING` if anything has started, else `QUEUED`. **Output:** `BatchProgress(status, progress_percent, total_tasks, completed_tasks)`.
- **Connections:** `main.py`. It is a *pure function* (no database), which is why it has 12 quick table-driven tests.

### `app/scheduler/comparison.py` [FP]

- **Purpose:** compare strategies using **real recorded timestamps**, not simulation.
- **Input:** `TaskRow` objects (batch, strategy, state, created/started/completed times, cache-hit flag). **Processing:** group by strategy then batch; queue wait = started − created; execution = completed − started (only for tasks that actually ran, so cache hits are excluded); batch time = last completion − first creation for finished batches. **Output:** one `StrategyStats` per strategy (`None` when there is no data, never a fake zero).
- **Connections:** `main.py` feeds it database rows; the dashboard draws the table.

### `app/workers/runtime.py` – workers [orig, loop hardened by FP]

- **Purpose:** actually run tasks.
- **`run_worker`:** register the worker, then loop: update heartbeat and licence leases, `recover_stale`, `dispatch`, mark reserved tasks `RUNNING` and run them in a thread pool, then sleep `poll_seconds`. **[FP]** each iteration is wrapped so a transient error is logged and the worker waits `error_backoff_seconds` and continues, instead of dying.
- **`_execute`:** run the adapter; on success store the result in the artifact store, mark `SUCCEEDED`, release the licence, update the candidate, optionally prune after `screen`; on failure either `RETRYING` with exponential back-off (2^attempt seconds, capped at 60) or `FAILED` after the maximum attempts.
- **Connections:** `engine` (dispatch/recover), `adapters`, `artifacts`, `licensing`, `models`, `queue`.

### `app/artifacts/store.py` – results cache [orig]

- **Purpose:** save task outputs by content and reuse them. **Input:** a result and metadata. **Processing:** JSON → canonical form → SHA-256 hash; `input_fingerprint` hashes the task's inputs (ignoring `candidate_id`, `seed`, `workdir`). **Output:** a digest; `find_cached` returns an earlier successful result with the same fingerprint, so identical tasks are not re-run.
- **Why you should know this:** it is why the comparison demo adds a unique `comparison_group`.

### `app/licensing/manager.py` – simulated licence tokens [orig]

- **Purpose:** limit how many tasks use a tool at once (e.g. 2 ngspice, 1 openEMS), like a counting semaphore. `acquire` / `heartbeat` / `release` manage leases that expire after a time-to-live.

### `app/adapters/` – what actually runs [orig]

- `synthetic.py` is a deterministic fake simulator: optional sleep, optional injected failures (`fail_first_attempts`), and a score derived from a hash. `ngspice.py` and `openems.py` call real tools if installed. `registry.py` picks the adapter by name.

### `app/queue/` – optional Redis events [orig]

- `publisher.py` sends events to Redis Streams only if `FLOWPILOT_REDIS_URL` is set; otherwise it does nothing.

### `app/orchestration/kubernetes.py` – optional Kubernetes mode [orig]

- A controller that turns each `SCHEDULED` task into a Kubernetes Job pinned to the chosen node. Not exercised by the local demo; only its manifest builder has a unit test.

### `app/database/session.py`, `app/core/config.py` [orig, names changed]

- `config.py` reads `FLOWPILOT_*` settings. `session.py` creates the SQLAlchemy engine and `get_session`, the per-request database session used by the endpoints.

### `app/static/` – the dashboard [orig, extended by FP]

- Plain HTML/CSS/JavaScript, no build tools. `app.js` keeps a `state` object, calls the API every 2 seconds in `refresh()`, and `render()` redraws the current page. **[FP]** `render()` was missing in the original; added the *Scheduling decisions*, *Compare schedulers* and *Task timeline* views.

## 3. Follow one request end to end

1. `POST /api/v1/batches` → `schemas.BatchCreate` validates it → `create_batch` stores 1 batch + 5 tasks per candidate → `refresh_ready` marks each `screen` task `READY`.
2. A worker loop calls `dispatch` → eligible workers found → strategy picks one → `SchedulingDecision` saved with the reason → task `SCHEDULED`, licence leased if needed.
3. The worker marks it `RUNNING`, runs the adapter, stores the artifact, marks `SUCCEEDED`; the next `refresh_ready` turns `circuit` to `READY`; repeat to `evaluation`.
4. `GET /batches/{id}/status` → `summarize_batch` → `SUCCEEDED, 100%`.
5. `GET /tasks/{id}/timeline` shows the attempts, the decision reasons and the events for any single task.

## 4. Where the tests live

| Area | Test files |
|---|---|
| Scheduling strategies and decision text | `tests/unit/test_scheduler_strategies.py` [FP], `tests/unit/test_scheduler.py` [orig] |
| Validation | `tests/unit/test_schemas.py`, `tests/integration/test_api_validation.py` [FP] |
| Status tracking | `tests/unit/test_status.py`, `tests/integration/test_status_tracking.py` [FP] |
| Error handling | `tests/integration/test_error_handling.py` [FP] |
| Comparison | `tests/unit/test_comparison.py`, `tests/integration/test_scheduler_comparison.py` [FP] |
| DAG, licences, artifacts, recovery, Redis, Kubernetes manifest, benchmark | the original unit tests [orig] |

## 5. Try it yourself (good learning exercises)

1. Run a batch with `"scheduler":"fifo"` and read the decision reasons in the dashboard.
2. Submit with `"fail_first_attempts":1` and open a task's **Details**: you will see attempt 1 failed, attempt 2 succeeded.
3. Add a fifth strategy (follow *Adding a scheduling strategy* in `CONTRIBUTING.md`), for example "most memory free", and write one test for it.
4. Set `FLOWPILOT_AUTO_WORKERS=0` and start one worker with `--cpu 1`; submit a batch and explain why the `em` task (2 CPUs) never gets scheduled (look at the decision's `rejected`).
