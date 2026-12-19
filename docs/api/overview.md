# API overview

Base URL: `http://localhost:8000`. Interactive OpenAPI: `/docs`; machine-readable schema: `/openapi.json`. When `FLOWPILOT_API_TOKEN` is configured, send `Authorization: Bearer <token>` or `X-API-Key: <token>` on `/api/*`.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/batches` | Validate and persist a candidate batch/DAG |
| GET | `/api/v1/batches?limit=50&offset=0` | Paginated batches |
| GET | `/api/v1/batches/{id}` | Candidates, task states, results, rejection details |
| GET | `/api/v1/tasks/{id}` | Task, dependency IDs, result/error/artifact |
| DELETE | `/api/v1/tasks/{id}` | Cancel pending/ready/retrying/scheduled task |
| POST | `/api/v1/workers` | Register/update worker capacity and tools |
| POST | `/api/v1/workers/{id}/heartbeat` | Update health heartbeat |
| GET | `/api/v1/workers` | Worker health/capacity |
| GET | `/api/v1/licenses` | Simulated pool capacity and availability |
| GET | `/api/v1/batches/{id}/status` | **FlowPilot** – overall status, progress, task/candidate counts, failed-task errors |
| GET | `/api/v1/tasks/{id}/timeline` | **FlowPilot** – execution attempts, scheduler decisions and events for one task |
| GET | `/api/v1/scheduler/decisions` | Persisted placement reasoning (score breakdown, why other workers lost) |
| GET | `/api/v1/scheduler/comparison` | **FlowPilot** – per-strategy statistics from batches that really ran |
| GET | `/api/v1/events` | Persisted task and recovery events |
| GET | `/api/v1/metrics` | Measured execution summary |
| GET | `/metrics` | Prometheus exposition |
| GET | `/health` | Unauthenticated liveness endpoint |

Batch fields include `name`, one or more `candidates`, optional `scheduler` (`cars`, `fifo`, `round_robin`, `least_loaded`; case-insensitive), `pruning_enabled`, `pruning_threshold`, `synthetic_duration_seconds`, and `fail_first_attempts`. Candidate `parameters` are JSON. Optional `parameters.adapters` selects an adapter by stage, `parameters.licenses` overrides simulated license names, and openEMS may set `parameters.scripts.openems` to a file under `workloads/openems`. Metrics report state counts, retries, recovery events, cache-hit rate, queue/execution duration, resource availability/utilization, and accumulated simulated-license wait.


## Added in FlowPilot

**Batch status.** `GET /api/v1/batches/{id}` and `/status` return `status` (`QUEUED`, `RUNNING`, `SUCCEEDED`, `FAILED`, `PARTIAL`, `CANCELLED`) and `progress_percent` (terminal tasks ÷ all tasks × 100).

Example response (illustrative values):

```json
{
  "id": "…", "name": "rc-screening", "scheduler": "least_loaded",
  "status": "RUNNING", "progress_percent": 20.0,
  "total_tasks": 5, "completed_tasks": 1,
  "status_counts": {"succeeded": 1, "ready": 1, "pending": 3},
  "candidate_counts": {"ACTIVE": 1},
  "failed_tasks": []
}
```

**Validation.** Request bodies are validated before anything is saved. Examples that return **422**: unknown `scheduler`; `parameters.adapters` that is not an object or names an unsupported adapter; a mistyped stage name (valid stages: `screen`, `circuit`, `em`, `extraction`, `evaluation`); a blank batch/candidate name; a worker with no `tools`. The body is FastAPI's standard list, e.g. `{"detail":[{"loc":["body","scheduler"],"msg":"Value error, scheduler must be one of: cars, fifo, round_robin, least_loaded", …}]}`.

**Errors.** Database connection problems return `503 {"detail": "The database is temporarily unavailable. Please retry shortly."}`; other database errors return `500 {"detail": "Internal database error."}`; an invalid workflow graph returns `422`. Details are logged server-side only.

**Comparison.** `GET /api/v1/scheduler/comparison` returns one row per strategy that has data (`batches`, `finished_batches`, `tasks`, `succeeded_tasks`, `failed_tasks`, `cancelled_tasks`, `cache_hit_tasks`, `mean_queue_wait_seconds`, `mean_execution_seconds`, `mean_batch_seconds`) and a `note` explaining the limits. Values are `null` when no task contributed. Tasks answered from the artifact cache never ran, so they are excluded from the timing means. Submit comparable workloads with different `parameters` per strategy (for example a `comparison_group` value) so the cache does not answer one strategy's tasks with another's results.
