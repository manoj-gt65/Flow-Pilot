# Contributing

1. Use Python 3.11+ and install with `python -m pip install -e ".[dev]"`.
2. Keep scheduling decisions and state transitions covered by focused, deterministic tests.
3. Before opening a pull request run `ruff check app tests benchmarks`, `mypy app` and `pytest`; all three must pass.
4. Do not commit `.env`, credentials, generated database files, local artifacts, or measured benchmark outputs unless requested.
5. Update the relevant architecture/API/deployment documentation (and `CHANGELOG.md`) for behaviour changes.
6. Infrastructure changes must keep secrets external and explain any required cloud permissions.

## Adding a scheduling strategy

1. Add its name to `app/scheduler/strategies.py` (`SUPPORTED_STRATEGIES`, `STRATEGY_LABELS`).
2. Add a branch in `_select_worker` (`app/scheduler/engine.py`) that returns a `Placement` with a `reason` and a `not_chosen` explanation for every other eligible worker.
3. Add the option to the dashboard (`SCHEDULERS` in `app/static/app.js` and the `<select>` in `submitPage`).
4. Add tests in `tests/unit/test_scheduler_strategies.py`.

## Honesty rules for this repository

- Only document features that exist in the code and tests that were actually run.
- Never commit invented benchmark numbers, screenshots or test results.
- Keep `LICENSE` and `NOTICE.md`; credit the original CIRRUS-K contributors.
