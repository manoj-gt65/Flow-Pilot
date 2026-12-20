# FlowPilot – Intelligent Job Scheduling Platform

> **FlowPilot is an adapted and extended version of [CIRRUS-K](#attribution-and-license)**, an open-source (MIT) scheduling platform by the *CIRRUS-K contributors*. The original architecture, scheduler core, DAG engine, worker runtime and infrastructure files come from that project and remain under its MIT license. My own changes are listed separately in [Development Contributions – Manoj M.](#development-contributions--manoj-m) and in [`docs/MODIFICATIONS.md`](docs/MODIFICATIONS.md).

FlowPilot accepts batches of simulation jobs, expands each one into a five-stage workflow (a DAG), decides **which worker runs which task and why**, executes the tasks, and records everything so you can inspect it through a REST API and a browser dashboard.

## Contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [Quick start](#quick-start)
- [Using the dashboard](#using-the-dashboard)
- [API overview](#api-overview)
- [Scheduling strategies](#scheduling-strategies)
- [Project structure](#project-structure)
- [Configuration](#configuration)
- [Testing](#testing)
- [Docker, Kubernetes and cloud files](#docker-kubernetes-and-cloud-files)
- [Development Contributions – Manoj M.](#development-contributions--manoj-m)
- [Known limitations](#known-limitations)
- [Screenshots](#screenshots)
- [Documentation index](#documentation-index)
- [Attribution and license](#attribution-and-license)

## What it does

- Accepts a **batch** of *candidates* and expands each into `screen → circuit → em → extraction → evaluation` tasks with dependencies.
- Stores batches, tasks, workers, licence leases, artifacts, execution attempts, scheduling decisions and events in SQLite (local) or PostgreSQL.
- Picks a worker for every ready task using one of four strategies: **CARS** (best fit), **FIFO**, **Round Robin**, or **Least Loaded** (added in FlowPilot).
- Reserves worker CPU, memory, concurrency slots, tool capability and simulated floating-licence tokens *before* work starts.
- Runs tasks in worker processes, retries transient failures with back-off, recovers work from workers that stop sending heartbeats, and reuses results through a SHA-256 artifact cache.
- Shows everything in a local dashboard and exposes OpenAPI docs and Prometheus metrics.

The local demo uses a deterministic *synthetic* adapter, so Python 3.11+ is all you need. ngspice and openEMS adapters exist but are optional.

## Architecture

![FlowPilot architecture](docs/images/architecture.svg)

```mermaid
flowchart LR
  Client[Browser dashboard / API client] --> API[FastAPI control plane<br/>app/main.py]
  API -->|validates| SCH[Schemas<br/>app/schemas.py]
  API --> DB[(SQLite / PostgreSQL)]
  API --> STAT[Status + comparison<br/>app/scheduler/status.py<br/>app/scheduler/comparison.py]
  DB --> ENG[Scheduler engine<br/>app/scheduler/engine.py]
  ENG -->|FIFO · Round Robin · CARS · Least Loaded| W[Worker agents<br/>app/workers/runtime.py]
  ENG -->|optional| K[Kubernetes Job controller]
  W --> LIC[Licence leases]
  W --> ART[Artifact store<br/>local files / MinIO]
  W --> DB
  API --> PROM[Prometheus /metrics]
```

Details: [`docs/architecture/system.md`](docs/architecture/system.md), [`docs/architecture/scheduling.md`](docs/architecture/scheduling.md).

## Quick start

Requirements: **Python 3.11 or newer**. No Docker, Redis, PostgreSQL or Kubernetes needed for the local demo.

```bash
git clone https://github.com/manoj-gt65/FlowPilot.git
cd FlowPilot

python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env                 # Windows PowerShell: Copy-Item .env.example .env

flowpilot api --port 8000            # starts the API and two local workers
```

Open <http://127.0.0.1:8000> for the dashboard and <http://127.0.0.1:8000/docs> for the interactive API docs.

Submit a batch and watch it finish (second terminal):

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/batches \
  -H 'Content-Type: application/json' \
  -d '{"name":"rc-screening","scheduler":"least_loaded","synthetic_duration_seconds":0.05,
       "candidates":[{"name":"candidate-a","parameters":{"resistance_ohm":1000}},
                     {"name":"candidate-b","parameters":{"resistance_ohm":2200}}]}'

# copy the "id" from the response, then poll:
curl -s http://127.0.0.1:8000/api/v1/batches/<BATCH_ID>/status
curl -s "http://127.0.0.1:8000/api/v1/scheduler/decisions?limit=3"
```

Windows users can double-click `start.bat` instead (inherited from the original project; **not run by me**, because my test machine is Linux). Full instructions, including troubleshooting: [`docs/INSTALLATION.md`](docs/INSTALLATION.md).

## Using the dashboard

| Page | What you see |
|---|---|
| Overview | Counters, task lifecycle, worker capacity, recent batches |
| Submit workload | Form to create a batch (choose any of the four schedulers) |
| Simulation batches | Every batch with **status and progress bar** |
| Task monitor | Tasks of one batch; **Details** opens a timeline: why the scheduler chose a worker, each attempt, events |
| Scheduling decisions | Latest decisions with score breakdown and why other workers were not chosen |
| Compare schedulers | Statistics per strategy from batches that really ran, plus a one-click demo |
| Workers · Licenses · Artifacts · Execution logs · Benchmarks · System settings | Inherited pages |

## API overview

Interactive reference: `/docs`. Written reference: [`docs/api/overview.md`](docs/api/overview.md).

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/batches` | Create a batch (validated) |
| GET | `/api/v1/batches/{id}` | Full batch detail, now including `status` and `progress_percent` |
| GET | `/api/v1/batches/{id}/status` | **New** – lightweight status, counts, failed-task reasons |
| GET | `/api/v1/tasks/{id}/timeline` | **New** – attempts, scheduler decisions and events of one task |
| GET | `/api/v1/scheduler/decisions` | Placement reasoning |
| GET | `/api/v1/scheduler/comparison` | **New** – per-strategy statistics from real runs |
| GET | `/api/v1/metrics`, `/metrics`, `/health` | Metrics and liveness |

## Scheduling strategies

| Strategy | Rule | Good for |
|---|---|---|
| `cars` | Best-fit score: `2×cpu_fit + memory_fit + 0.25×tool_affinity + 0.2/free_slots − 0.1×failures` | Packing work tightly, avoiding unreliable workers |
| `fifo` | First eligible worker by ID | Simple baseline |
| `round_robin` | Rotates across eligible workers | Even-ish spreading |
| `least_loaded` | Worker with the largest fraction of CPU still free (**added in FlowPilot**) | Spreading load away from busy workers |

## Project structure

```text
FlowPilot/
├── app/
│   ├── main.py            FastAPI app: all REST endpoints, error handlers, dashboard hosting
│   ├── schemas.py         Request validation (Pydantic)
│   ├── api_models.py      Response models for the endpoints added in FlowPilot
│   ├── cli.py             `flowpilot` command (api, worker, execute-task, k8s-controller)
│   ├── scheduler/
│   │   ├── engine.py      DAG readiness, worker selection, dispatch, stale-worker recovery
│   │   ├── strategies.py  The list of strategy names (single source of truth)
│   │   ├── status.py      Batch status / progress from task states
│   │   └── comparison.py  Per-strategy statistics
│   ├── workers/runtime.py Worker loop and task execution
│   ├── workflows/dag.py  DAG validation
│   ├── models/            SQLAlchemy tables
│   ├── artifacts/ licensing/ adapters/ queue/ orchestration/ database/ core/
│   └── static/            Dashboard (index.html, app.js, styles.css)
├── tests/                 unit/, integration/, kubernetes/
├── docs/                  Architecture, API, install, testing, learning guides
├── benchmarks/            Deterministic simulated benchmark (inherited)
├── infrastructure/        Kubernetes, Terraform, Ansible, Prometheus/Grafana (inherited, renamed)
├── migrations/            Alembic
└── workloads/             Sample ngspice / openEMS inputs
```

## Configuration

All settings are environment variables with the prefix `FLOWPILOT_` (or a `.env` file). See `.env.example`.

| Variable | Default | Meaning |
|---|---|---|
| `FLOWPILOT_DATABASE_URL` | `sqlite:///./flowpilot.db` | SQLite locally, PostgreSQL for multi-process deployments |
| `FLOWPILOT_ARTIFACT_DIR` | `./artifacts` | Local artifact storage |
| `FLOWPILOT_SCHEDULER` | `cars` | Default strategy when a batch does not choose one |
| `FLOWPILOT_AUTO_WORKERS` | `2` | Workers started by `flowpilot api` (`0` to run workers yourself) |
| `FLOWPILOT_API_TOKEN` | *(empty)* | Set to require a bearer token / `X-API-Key` on `/api/*` |
| `FLOWPILOT_LICENSE_POOLS` | `{"ngspice":2,"openems":1}` | Simulated licence tokens |
| `FLOWPILOT_DB_STARTUP_RETRIES` | `60` | How many times the API/controller retry the database connection at startup before exiting |
| `FLOWPILOT_DB_STARTUP_RETRY_DELAY_SECONDS` | `2.0` | Pause between those retries |

> ⚠️ The original project renamed here used the prefix `CIRRUS_`. An old `.env` using that prefix is **ignored** by FlowPilot.

## Testing

```bash
python -m pytest            # 76 tests
ruff check app tests benchmarks
mypy app
```

What was actually run, and what was not, is recorded in [`docs/TESTING.md`](docs/TESTING.md).

## Docker, Kubernetes and cloud files

`Dockerfile`, `docker-compose.yml`, `infrastructure/kubernetes/`, `infrastructure/terraform/` and `infrastructure/ansible/` come from the original project. In FlowPilot they were **renamed consistently** (image names, namespace, labels, metric names) and checked for valid YAML/JSON syntax; the Kubernetes Job-manifest unit test passes. I did **not** run Docker, a Kubernetes cluster, Terraform or Ansible, so treat these paths as inherited and unverified by me.

## Development Contributions – Manoj M.

This section lists only changes that exist in this repository and are covered by the test run in [`docs/TESTING.md`](docs/TESTING.md). Everything else is inherited from CIRRUS-K. The adaptation was developed with AI assistance (Claude, by Anthropic); the full, file-level list is in [`docs/MODIFICATIONS.md`](docs/MODIFICATIONS.md).

1. **Rebrand and attribution** – renamed CIRRUS-K to FlowPilot everywhere (package metadata, CLI `flowpilot`, `FLOWPILOT_` environment prefix, UI, docs, Kubernetes/Docker/Ansible/Terraform/Grafana names) while keeping the original copyright line; completed the MIT licence text, which was cut off in the supplied archive.
2. **Scheduling-decision visibility** – decisions now explain themselves: the CARS score is broken into its terms, and every worker that was *not* chosen gets a strategy-specific reason. This fixes a misleading message in the original, which said "lower CARS score" even under FIFO and Round Robin.
3. **New `least_loaded` strategy** – chooses the worker with the most free CPU fraction. Strategy names now live in one module, `app/scheduler/strategies.py`, instead of being repeated.
4. **Request validation** – malformed `parameters.adapters` / `licenses` / `scripts` now return a clear HTTP 422 (they caused HTTP 500 before), mistyped stage names are rejected instead of silently ignored, blank names and tool-less workers are refused.
5. **Execution status tracking** – derived batch status (`QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `PARTIAL`, `CANCELLED`) with progress percentage, `GET /batches/{id}/status`, and `GET /tasks/{id}/timeline`.
6. **Error handling** – database errors return safe JSON (503 / 500) without leaking internals; an invalid workflow graph returns 422; the worker loop now survives transient errors instead of dying; unknown scheduler names in stored data log a warning before falling back.
7. **Scheduler comparison dashboard** – `GET /scheduler/comparison` and a *Compare schedulers* page that aggregates real runs per strategy, with a demo that runs the four strategies one after another.
8. **Dashboard fixes** – fixed an original bug where `render()` was never defined (the header always read "Backend unavailable" and pages never refreshed); status badges now have colours; API errors are shown as readable sentences; per-task error column and timeline view.
9. **Tests** – 60 new tests (16 → 76), including regression tests that I confirmed fail when the original bugs are re-introduced.
10. **Documentation** – this README, installation guide, architecture diagram, beginner code walkthrough, interview guide, testing report, changelog and contribution guide.

## Known limitations

- The local comparison measures real runs on one machine with 0.25 s worker polling. Differences between strategies on small synthetic batches are **noise**, not evidence that one strategy is better. See the note on the Compare page.
- The simulated benchmark (`benchmarks/run.py`, inherited) does not include `least_loaded`.
- Round Robin rotates by the total number of recorded decisions (including "no worker" decisions), so the rotation is approximate. This is inherited behaviour.
- **MinIO image:** MinIO, Inc. withdrew its community container images from Docker Hub and quay.io (anonymous pulls fail with `401 Unauthorized`). The Kubernetes manifest and `docker-compose.yml` now use Chainguard's free `cgr.dev/chainguard/minio:latest`. The free tier only publishes `latest`, so for production pin an image digest or build/mirror your own image, and consider an actively released S3-compatible store.
- SQLite is for local use. Use PostgreSQL when several processes share state.
- If `FLOWPILOT_API_TOKEN` is set, the REST API requires the token but the dashboard does not send one, so the dashboard cannot load data (verified: `/api/*` returns 401 without a token). Leave the token empty for local use. This is inherited behaviour.
- Tested on Python 3.12.3 only; the project declares 3.11+ and the inherited CI uses 3.11.
- Redis, MinIO, Docker, Kubernetes, Terraform and Ansible paths were not exercised against real services by me.

## Screenshots

Placeholders only – add your own after running the app locally. See [`docs/screenshots/README.md`](docs/screenshots/README.md).

| Overview | Compare schedulers | Task timeline |
|---|---|---|
| *(add `docs/screenshots/overview.png`)* | *(add `docs/screenshots/compare.png`)* | *(add `docs/screenshots/timeline.png`)* |

## Documentation index

[Installation](docs/INSTALLATION.md) · [Modifications](docs/MODIFICATIONS.md) · [Testing report](docs/TESTING.md) · [Code walkthrough](docs/learning/code-walkthrough.md) · [Interview guide](docs/learning/interview-guide.md) · [Architecture](docs/architecture/system.md) · [Scheduling](docs/architecture/scheduling.md) · [API](docs/api/overview.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Notice](NOTICE.md)

## Attribution and license

FlowPilot is released under the **MIT License** (see [`LICENSE`](LICENSE)). The licence keeps the original line *"Copyright (c) 2026 CIRRUS-K contributors"* and adds a line for the FlowPilot modifications. Details and the list of what is inherited versus changed: [`NOTICE.md`](NOTICE.md).
