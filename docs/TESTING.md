# Testing report

Everything below was **executed**; nothing is estimated. Where something was not run, it is listed under "Not tested".

## Environment

Linux (sandbox), Python 3.12.3, pytest 8.3.4, ruff 0.9.7, mypy 1.15.0, FastAPI 0.115.12, SQLAlchemy 2.0.38, Pydantic 2.10.6, Uvicorn 0.34.0. Final run made in a **fresh virtual environment** from a clean copy of the repository (`python -m venv`, `pip install -e ".[dev]"`).

## How to reproduce

```bash
python -m pytest              # 76 passed (about 3 seconds)
ruff check app tests benchmarks
mypy app
python -m compileall -q app tests benchmarks migrations
```

## Results

| Check | Command | Result |
|---|---|---|
| Original baseline (untouched CIRRUS-K) | `pytest`, `ruff`, `mypy` | 16 passed; ruff clean; mypy clean |
| After rename only (stage 0) | same | 16 passed; ruff clean; mypy clean |
| Final FlowPilot | `pytest` | **76 passed, 0 failed** |
| Lint | `ruff check app tests benchmarks` | All checks passed |
| Types | `mypy app` | Success: no issues found in 34 source files |
| Syntax | `python -m compileall` | OK |
| JSON / YAML syntax | parsed every `*.json`, `*.yml`, `*.yaml` | 0 invalid |
| Secret scan | regex scan for tokens/keys/private keys | none found (only the original's obvious placeholder demo values in `.env.example` and `*.example` files) |

### Tests per file (final run)

| File | Tests | Origin |
|---|---|---|
| `integration/test_api_execution.py` | 4 | original |
| `integration/test_dashboard.py` | 2 | 1 original + 1 new (`render()` regression) |
| `integration/test_api_validation.py` | 6 | new |
| `integration/test_error_handling.py` | 4 | new |
| `integration/test_scheduler_comparison.py` | 3 | new |
| `integration/test_status_tracking.py` | 7 | new |
| `kubernetes/test_job_manifest.py` | 1 | original |
| `unit/test_artifacts.py`, `test_benchmark.py`, `test_licensing.py`, `test_recovery.py`, `test_redis.py`, `test_scheduler.py` | 1 each (6) | original |
| `unit/test_dag.py` | 4 | original |
| `unit/test_comparison.py` | 4 | new |
| `unit/test_scheduler_strategies.py` | 9 | new |
| `unit/test_schemas.py` | 14 | new |
| `unit/test_status.py` | 12 | new |
| **Total** | **76** | 16 original + 60 new |

## Can the new tests fail? (mutation checks)

A test that cannot fail proves nothing, so three fixes were temporarily undone and the matching test confirmed to fail, then restored:

| Bug re-introduced | Test that failed |
|---|---|
| FIFO says "lower CARS score…" again | `test_non_cars_strategies_never_blame_a_cars_score[fifo]` |
| Worker loop without `try/except` | `test_worker_loop_survives_a_transient_error_and_keeps_running` |
| `render()` removed from `app.js` | `test_dashboard_script_defines_render_and_every_nav_page_has_a_title` |

## Manual / end-to-end checks

| What | How | Outcome |
|---|---|---|
| Original dashboard behaviour | Ran unmodified CIRRUS-K, headless Chromium | Header said "Backend unavailable" while `/health` returned OK (the undefined `render()` bug) |
| FlowPilot dashboard | Ran FlowPilot, headless Chromium, clicked *Compare schedulers → Run demo* (4 candidates per strategy, 4 sequential batches on the real worker processes) | Header "Backend healthy"; demo finished; each strategy: 1 batch, 20 tasks, 20 succeeded, 0 cache hits; no JavaScript errors |
| Quick-start from the README | Clean venv, `flowpilot api`, `curl` POST of a `least_loaded` batch, polled `/status` | `/health` ok; batch went `RUNNING 0%` → `RUNNING 80%` → `SUCCEEDED 100%` in about 3 s; decision reason and "not chosen" text present; invalid scheduler returned the expected 422 |
| Before/after of validation | Probe script against original and FlowPilot | Malformed `adapters`/`licenses` gave HTTP 500 in the original and 422 in FlowPilot |
| Migrations | `alembic upgrade head` on a fresh SQLite file under the new `FLOWPILOT_` prefix | Applied; 12 tables created |
| Inherited benchmark | `python -m benchmarks.run --candidates 20 --seed 2026` into a temp file | Results identical to the checked-in `benchmark-results/latest.json` (apart from timestamp) |
| API token | `FLOWPILOT_API_TOKEN` set, requests without/with token | 401 / 401 (wrong) / 200; `/health` and the dashboard page stay open |
| Benchmark chart CSS | Original vs FlowPilot screenshots | Original bars hung from the top; FlowPilot bars stand on the baseline |

Dashboard screenshots taken during these checks were for my own verification and are **not** included in the repository.

## What the comparison numbers mean

In the demo run above, mean batch times were within about 1.3–1.6 s across the four strategies, with one run each. With 0.25 s worker polling and 0.05 s synthetic tasks this spread is **noise**; it does not show that any strategy is faster. The tests assert the *calculation* (hand-computed values), not any performance ranking.

## Not tested

- Docker build, Docker Compose, Kubernetes (including the `kind` integration), Terraform, Ansible (no Docker/cluster/cloud in the sandbox)
- PostgreSQL, Redis and MinIO against real servers (Redis has a unit test using a fake)
- ngspice and openEMS adapters with the real tools installed
- Windows (`start.bat`, PowerShell commands) and macOS
- Python 3.11 specifically (tested on 3.12.3; the project declares 3.11+)
- The inherited GitHub Actions workflow
- Load, concurrency stress and security testing
- Automated browser tests (the dashboard was exercised manually in headless Chromium)

## Known facts worth remembering

- Test runs use an in-memory SQLite database and write artifacts to `.test-artifacts/` in the working directory (git-ignored, removed by the fixtures).
- `ruff format --check` is not part of the project's workflow. In the original only `benchmarks/run.py` would be reformatted; I left that file alone. `app/main.py` and `app/orchestration/kubernetes.py` were formatted with `ruff format` after my edits/rename so they conform again.
