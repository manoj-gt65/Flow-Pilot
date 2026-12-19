# System architecture

FlowPilot separates persisted workflow state from the execution adapters. FastAPI validates submissions and stores a batch/candidate/task DAG in SQLAlchemy-backed SQLite or PostgreSQL. Workers and the Kubernetes controller use the same persistent database as the scheduling ledger.

```mermaid
sequenceDiagram
  participant U as User/API client
  participant A as FastAPI
  participant D as SQL database
  participant S as Scheduler
  participant W as Worker or Kubernetes Job
  participant O as Artifact store
  U->>A: POST /api/v1/batches
  A->>D: Persist batch, candidates, tasks, dependencies
  S->>D: Resolve DAG readiness and reserve capacity/licenses
  S->>W: Assign eligible work (or create a task Job)
  W->>D: Mark RUNNING, persist attempt/result
  W->>O: Store content-addressed output
  W->>D: Mark terminal state and release lease
  U->>A: GET batch, metrics, decisions, events
```

The application-level scheduler selects a worker/node; Kubernetes still schedules the resulting Job pod. The Kubernetes controller reconciles scheduled DB rows to idempotently named Jobs, passes database/object-store references through Secret/ConfigMap references, and recovers a task when a Job terminates before reporting a terminal result.

The current relational model is in `app/models/entities.py`. Alembic migration `0001_initial` is the baseline. Foreign keys and uniqueness constraints protect dependency edges and per-task license leases. SQLite uses `check_same_thread=False`; it is intended for local use, while PostgreSQL is the multi-process deployment target.


## Component view (FlowPilot)

```mermaid
flowchart TB
  subgraph Clients
    UI[Dashboard<br/>app/static]
    CLI[curl / API client]
  end
  subgraph ControlPlane[FastAPI control plane - app/main.py]
    R[REST endpoints]
    V[Validation<br/>schemas.py]
    EH[Error handlers<br/>503 / 500 / 422]
    ST[Status + comparison<br/>scheduler/status.py, comparison.py]
  end
  subgraph Core[Scheduling core]
    E[engine.py<br/>refresh_ready, dispatch, recover_stale]
    SEL[_select_worker<br/>CARS, FIFO, Round Robin, Least Loaded]
  end
  subgraph Execution
    W[Worker agents<br/>workers/runtime.py]
    K[Kubernetes controller<br/>orchestration/kubernetes.py]
    AD[Adapters<br/>synthetic, ngspice, openEMS]
  end
  DB[(SQLite / PostgreSQL)]
  ART[(Artifact store<br/>files / MinIO)]
  LIC[Licence leases]
  UI --> R
  CLI --> R
  R --> V
  R --> DB
  R --> ST
  ST --> DB
  E --> SEL
  E <--> DB
  W <--> DB
  K <--> DB
  W --> AD
  W --> ART
  W --> LIC
```

Worker processes started by `flowpilot api` run `run_worker`, which loops: recover stale workers, `dispatch`, execute reserved tasks. Since FlowPilot, an exception inside one loop iteration is logged and retried instead of ending the worker.
