# Scheduling and DAG semantics

Tasks are eligible when all incoming dependency edges point to `SUCCEEDED`. A failed or cancelled prerequisite cancels dependent work rather than allowing an invalid downstream result. `validate_dag` uses topological sorting and rejects missing endpoints, self-edges, and cycles.

All strategies use the same compatibility and reservation checks:

1. Worker is healthy and has an available concurrency slot.
2. Remaining CPU/memory fit the task request.
3. Advertised tools include the adapter requirement.
4. A floating license token can be leased.
5. Capacity is reserved by changing the task to `SCHEDULED` before work starts.

FIFO selects the oldest eligible ready task and the lexically first eligible worker. Round Robin uses persisted decision count to rotate among eligible worker IDs. **Least Loaded** (added in FlowPilot) picks the worker with the largest fraction of CPU still free (`free_cpu / cpu_capacity`), breaking ties by free-memory fraction and then worker ID. CARS uses a transparent heuristic:

`score = 2 × CPU-fit + memory-fit + 0.25 × tool-affinity + 0.2 / free-slots − 0.1 × recorded-failures`

The fit terms favor workers whose remaining resources fit the task with less stranded capacity. Tool affinity rewards compatible workers; recorded failed attempts modestly penalize unreliable workers. Ties are stable by worker ID. This is an engineering heuristic, not a research claim. Each decision persists its score/reason and worker rejections.

## Reading a scheduling decision (FlowPilot)

Every decision row (`GET /api/v1/scheduler/decisions`, or `GET /api/v1/tasks/{id}/timeline` for one task) contains:

| Field | Meaning |
|---|---|
| `strategy` | The strategy that made the choice |
| `worker_id` | The chosen worker, or `null` when nothing could run yet |
| `score` | CARS score; Least Loaded stores the free-CPU fraction; FIFO/Round Robin store `0` |
| `reason` | Human-readable explanation. For CARS it shows the five terms: `cpu_fit`, `memory_fit`, `tool_affinity`, `free_slots`, `failures` |
| `rejected` | Why each *other* eligible worker was not chosen (strategy-specific), plus reasons workers/licences were unavailable when no placement was possible |

`CARS` and `Least Loaded` behave differently on purpose: CARS prefers the *tightest fit* (it will keep filling a partly used worker), while Least Loaded prefers the *emptiest* worker.

The strategy names are defined once in `app/scheduler/strategies.py`. An unknown scheduler stored on a batch falls back to CARS and logs a warning.

## Batch status

`app/scheduler/status.py` derives a batch status from its task states: `QUEUED` (nothing started), `RUNNING`, `SUCCEEDED` (all tasks succeeded), `FAILED` (finished and at least one task failed), `PARTIAL` (finished, none failed, some cancelled, e.g. pruning) and `CANCELLED`. `progress_percent` is the share of tasks in a terminal state.

License leases are acquired during scheduling, have a TTL, are renewed by workers, and are released on completion, failure, cancellation, or recovery. Counts are bounded by `FLOWPILOT_LICENSE_POOLS`. These are simulated tokens.

## Pruning

When enabled on a batch, a completed `screen` result below the configured score threshold marks the candidate `PRUNED`, cancels its pending/ready/retrying/scheduled downstream work, and stores the threshold reason. Screening result remains available. Pruning defaults off.

