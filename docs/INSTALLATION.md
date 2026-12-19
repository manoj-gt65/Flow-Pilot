# Installation guide

Everything in the "Local install" section was executed from a clean virtual environment on Linux (Python 3.12.3) while preparing this repository; see [TESTING.md](TESTING.md). Windows and macOS steps use the same commands with the shell differences shown.

## 1. Prerequisites

| Need | Version | Check |
|---|---|---|
| Python | 3.11 or newer | `python --version` |
| pip | any recent | `python -m pip --version` |
| Git | any | `git --version` |

Docker, Redis, PostgreSQL, Kubernetes, ngspice and openEMS are **optional** and not needed for the local demo.

## 2. Local install

```bash
git clone https://github.com/manoj-gt65/FlowPilot.git
cd FlowPilot
python -m venv .venv
```

Activate the virtual environment:

| Shell | Command |
|---|---|
| Linux / macOS | `source .venv/bin/activate` |
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` |
| Windows cmd | `.venv\Scripts\activate.bat` |

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"     # app + pytest, ruff, mypy
cp .env.example .env                   # PowerShell: Copy-Item .env.example .env
```

Dependencies are pinned in `pyproject.toml` (FastAPI 0.115.12, SQLAlchemy 2.0.38, Pydantic 2.10.6, Uvicorn 0.34.0 and others).

## 3. Run

```bash
flowpilot api --port 8000
```

This starts the API and `FLOWPILOT_AUTO_WORKERS` (default 2) local worker processes. Open:

- Dashboard: <http://127.0.0.1:8000>
- Interactive API docs: <http://127.0.0.1:8000/docs>
- Health: <http://127.0.0.1:8000/health> → `{"status":"ok"}`

Prefer to run workers yourself? Set `FLOWPILOT_AUTO_WORKERS=0` in `.env`, start the API, then in a second terminal:

```bash
flowpilot worker --count 2 --cpu 2 --memory-mb 4096 --concurrency 2
```

Windows alternative: double-click `start.bat` (inherited from the original project; not run by me).

## 4. Verify the install

```bash
python -m pytest             # expect: 76 passed
ruff check app tests benchmarks
mypy app
```

Then try the quick start in the [README](../README.md#quick-start) or use **Compare schedulers → Run demo** in the dashboard.

## 5. Database options

| Option | How |
|---|---|
| SQLite (default) | Nothing to do; creates `flowpilot.db` in the working directory |
| PostgreSQL | `FLOWPILOT_DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/flowpilot` (driver is installed with the project). *Not exercised by me.* |
| Migrations | `alembic upgrade head` (verified on a fresh SQLite file: creates all 12 tables) |

## 6. Optional: Docker Compose

```bash
cp .env.example .env     # then change the demo passwords
docker compose up --build
```

Inherited from the original project and renamed; **not run by me** (no Docker in my environment).

## 7. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `flowpilot: command not found` | Virtual environment not activated, or `pip install -e .` not run |
| `requires-python` / syntax errors | Python older than 3.11 |
| Settings from an old `.env` ignored | The prefix changed from `CIRRUS_` to `FLOWPILOT_` |
| `Address already in use` | Another process uses port 8000: `flowpilot api --port 8001` |
| Dashboard says "Backend unavailable" | The API is not running, or `FLOWPILOT_API_TOKEN` is set (the dashboard does not send a token, so `/api/*` answers 401; leave it empty locally) |
| Batch stays `QUEUED`/`RUNNING` | No workers are running (`FLOWPILOT_AUTO_WORKERS=0` and no `flowpilot worker`), or a task needs a tool/licence no worker/pool provides |
| `database is locked` (SQLite) | Many processes writing at once; use PostgreSQL. FlowPilot's worker loop now logs and retries this instead of dying |

## 8. Publishing to GitHub (repository `FlowPilot`, owner `manoj-gt65`)

### 8.1 Before you start

1. On GitHub: **New repository** → name `FlowPilot` → owner `manoj-gt65` → **do not** add a README, `.gitignore` or licence (the project already has them) → Create.
2. Suggested description: *FlowPilot – intelligent job scheduling platform (adapted from the MIT-licensed CIRRUS-K): FastAPI, SQLAlchemy, DAG workflows, four scheduling strategies, live dashboard.*
3. Suggested topics: `fastapi` `scheduler` `job-scheduling` `dag` `sqlalchemy` `python` `kubernetes` `docker`.
4. Never put a password or token in a file. Authenticate with the GitHub CLI (`gh auth login`), an SSH key, or a personal access token entered when Git asks.
5. In the project folder check that `.env` and `*.db` are **not** present in `git status` (they are in `.gitignore`).

### 8.2 Option A – simple (one commit)

```bash
cd FlowPilot
git init -b main
git add .
git status                       # review the list; no .env, no *.db
git commit -m "FlowPilot: adapt CIRRUS-K with scheduling visibility, comparison dashboard and tests"
git remote add origin https://github.com/manoj-gt65/FlowPilot.git
git push -u origin main
```

### 8.3 Option B – recommended for a portfolio (honest history)

This makes your real changes visible as a diff, which is what interviewers like to see.

```bash
# 1. Baseline: the untouched original
mkdir FlowPilot-repo && cd FlowPilot-repo
unzip ../CIRRUS-K-GitHub-Ready.zip -d .            # then move the files up out of the CIRRUS-K/ folder
git init -b main
git add -A
git commit -m "Import CIRRUS-K (MIT) as baseline - original code, unmodified"

# 2. Replace the working tree with FlowPilot (keep only the .git folder)
#    Linux/macOS:  find . -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
#    PowerShell:   Get-ChildItem -Force | Where-Object Name -ne ".git" | Remove-Item -Recurse -Force
#    then copy the contents of the FlowPilot folder in (including hidden files such as .github and .gitignore)

git add -A
git status
git commit -m "FlowPilot: rename, scheduling visibility, least_loaded, validation, status tracking, comparison dashboard, tests, docs"
git remote add origin https://github.com/manoj-gt65/FlowPilot.git
git push -u origin main
```

Then on GitHub, open the second commit to see exactly what you changed against the original.

### 8.4 Smaller commits (optional)

If you want a history per feature, re-create the stages yourself with `git add -p` or by committing file groups, for example: rename → `strategies.py` + `engine.py` + `test_scheduler_strategies.py` → `schemas.py` + validation tests → `status.py` + endpoints + tests → error handling → `comparison.py` + dashboard → docs. Do this only if you can explain each step; do not claim commit dates that did not happen.

### 8.5 After pushing

- Open the repository and confirm `LICENSE`, `NOTICE.md` and the README render.
- Fill in the original-source line in `NOTICE.md` (`<ORIGINAL_REPOSITORY_URL>`) if you know it.
- Take real screenshots into `docs/screenshots/` and update the README table.
- Check the **Actions** tab: the inherited CI workflow (`.github/workflows/ci.yml`) runs on push with four jobs: `python` (ruff, mypy, pytest on Python 3.11), `docker` (image build and scan), `infrastructure` (Terraform, Ansible and Kubernetes manifest validation) and `kind-integration` (deploys to a throw-away Kubernetes cluster). I did not run any of them (I tested the Python checks on 3.12.3), so a failure there is information to investigate, not necessarily a code bug.
