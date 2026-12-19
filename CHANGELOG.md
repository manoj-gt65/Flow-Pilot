# Changelog

All notable FlowPilot changes relative to the original CIRRUS-K code. Dates are the date of the adaptation work (2026-12). Commit hashes are intentionally absent: create your own commits (see `docs/INSTALLATION.md`, "Publishing to GitHub") and reference them if you wish.

## [0.2.0] – FlowPilot adaptation

### Added
- `least_loaded` scheduling strategy (most free CPU fraction; tie-break on free memory, then worker ID).
- `app/scheduler/strategies.py` – single list of supported strategies.
- Scheduling decisions record the CARS score breakdown and a strategy-specific reason for every worker that was not chosen.
- `app/scheduler/status.py` – batch `status` and `progress_percent`; added to `GET /api/v1/batches/{id}`.
- `GET /api/v1/batches/{id}/status` and `GET /api/v1/tasks/{id}/timeline` (with response models in `app/api_models.py`).
- `app/scheduler/comparison.py` and `GET /api/v1/scheduler/comparison`.
- Dashboard: *Compare schedulers* page and demo, batch status/progress bars, task *Details* timeline, error column, decision reasons.
- Request validation for `parameters.adapters`, `parameters.licenses`, `parameters.scripts`, stage names, blank names and worker tools.
- JSON error handlers for database errors (503/500) and invalid DAGs (422).
- Worker-loop resilience: a transient exception is logged and retried (`error_backoff_seconds`).
- 60 new tests (suite 16 → 76).
- README, `NOTICE.md`, `CONTRIBUTORS.md`, installation guide, testing report, modifications list, beginner code walkthrough, interview guide, architecture diagram, screenshot placeholders.

### Changed
- Project renamed CIRRUS-K → FlowPilot (see `NOTICE.md`). **Breaking for existing installs:** environment prefix `CIRRUS_` → `FLOWPILOT_`, CLI `cirrus` → `flowpilot`, default database file `cirrus.db` → `flowpilot.db`, Prometheus metric names `cirrus_*` → `flowpilot_*`.
- Invalid `scheduler` / adapter values now produce FastAPI's standard 422 body (a list of `{loc, msg}` items) instead of a one-string `detail`.
- Line endings normalised to LF (`start.bat` keeps CRLF).

### Fixed
- Original: dashboard called an undefined `render()`, so it always showed "Backend unavailable" and never refreshed.
- Original: dashboard badges for lower-case states (e.g. `succeeded`) had no colour.
- Original: the benchmark bar chart used an invalid CSS property (`align:end`); bars hung from the top instead of standing on the baseline (visible when bar heights differ). Replaced with `align-items:flex-end`.
- Original: malformed `parameters.adapters` / `licenses` caused HTTP 500.
- Original: FIFO and Round Robin decisions claimed "lower CARS score" for the workers not chosen.
- Original: `LICENSE` text was truncated; standard MIT text restored.

### Not changed
- Scheduler capacity/licence reservation, retry/recovery logic, artifact cache, database models and migrations, Kubernetes/Terraform/Ansible logic, the simulated benchmark.
