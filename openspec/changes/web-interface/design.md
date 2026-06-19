# Design: Web Interface

## Technical Approach

New `web/` package as a single-file FastAPI application (`web/app.py`). All routes inline for v1 simplicity — extract to modules only when routes exceed 5.

Scan execution runs as `asyncio.create_task()`; `run_check()`'s `progress_callback` (sync) bridges status onto an `asyncio.Queue` per task. An async generator reads the queue and yields manually-formatted SSE events via `StreamingResponse` — no `sse-starlette` dependency.

Jinja2 templates with HTMX handle dynamic DOM updates (auto-trigger SSE, swap results). Alpine.js manages ephemeral client state (disable button during scan, show/hide sections).

Zero changes to `main.py`, `linkrot/checker.py`, or `linkrot/reporter.py`.

## Architecture Decisions

| Decision | Choice | Alternatives | Rationale |
|----------|--------|-------------|-----------|
| App structure | Single `web/app.py` | `routes.py`, `scan_manager.py` | v1 simplicity; <300 LOC. Extract when routes exceed 5 |
| SSE library | Manual format via `StreamingResponse` | `sse-starlette` | Avoid extra dep. Wire format is trivial: `data: {json}\n\n` |
| Scan concurrency | `asyncio.Semaphore(1)` | 3 concurrent (proposal), unlimited | Simplest for v1. 429 when busy |
| State store | In-memory `dict[str, ScanTask]` | SQLite (deferred per proposal) | Scans last minutes; restart loss acceptable |
| Template engine | Jinja2 (Starlette built-in) | None | Ships with FastAPI, zero setup |
| Client reactivity | HTMX + Alpine.js | Vanilla JS, React | HTMX for DOM swaps; Alpine for button state, progress bar. Zero build step |
| Report serving | Write to `reports/` then serve static | In-memory | Reuses `generate_report()` unchanged |
| Progress bridge | Sync callback → `asyncio.Queue` | Pass queue directly | `run_check()` expects sync `progress_callback`; closure writes to queue |
| Orphan cleanup | None in v1 | TTL timer (proposal) | Acceptable — scan is minutes, user reconnects or task dies naturally |

## Data Flow

```
Browser                     FastAPI/app.py                      run_check()
  │                              │                                 │
  │  POST /scan {url, deep}      │                                 │
  │────────────────────────────>│                                 │
  │                              │  create_task(scan)              │
  │                              │────────────────────────────────>│
  │  302 → /scan/{task_id}       │                                 │
  │<────────────────────────────│                                 │
  │                              │                                 │
  │  GET /scan/{task_id}         │                                 │
  │────────────────────────────>│                                 │
  │  HTML (hx-trigger → /stream) │                                 │
  │<────────────────────────────│                                 │
  │                              │                                 │
  │  GET /scan/{task_id}/stream  │                                 │
  │────────────────────────────>│                                 │
  │                              │  progress_callback(msg)         │
  │                              │<────────────────────────────────│
  │  SSE: progress {"msg":…}     │  reads Queue                    │
  │<────────────────────────────│  …                               │
  │  SSE: complete {"stats":…}  │  scan done                       │
  │<────────────────────────────│  generate_report() → file        │
  │                              │                                 │
  │  hx-get="/scan/{id}/report"  │                                 │
  │────────────────────────────>│                                 │
  │  HTML report (static)        │                                 │
  │<────────────────────────────│                                 │
```

## Routes

| Method | Path | Returns | Behavior |
|--------|------|---------|----------|
| GET | `/` | Jinja2 HTML | Index with scan form |
| POST | `/scan` | 302 redirect | Validates URL, acquires semaphore (429 if busy), creates task, starts scan, redirects to status |
| GET | `/scan/{task_id}` | Jinja2 HTML | Status page; HTMX triggers `/stream` on load |
| GET | `/scan/{task_id}/stream` | `text/event-stream` | SSE: `progress`, `complete` (with stats), `error` events |
| GET | `/scan/{task_id}/report` | Static HTML | Serves generated report from `reports/` dir |

## File Changes

| File | Action | Description |
|------|--------|-------------|
| `web/__init__.py` | Create | Empty package marker |
| `web/app.py` | Create | FastAPI app: lifespan, 5 routes, SSE generator, ScanTask dataclass, semaphore. ~250 LOC |
| `web/templates/base.html` | Create | HTML5 skeleton: HTMX + Alpine.js from CDN, `{% block content %}` |
| `web/templates/index.html` | Create | Scan form: URL input, deep checkbox, submit button. Alpine `x-data` for form state, disable on submit |
| `web/templates/scan.html` | Create | Progress bar, status line (Alpine `x-text`), results section. HTMX `hx-trigger="load"` for SSE |
| `requirements.txt` | Update | Add `fastapi>=0.110.0`, `uvicorn>=0.27.0`, `jinja2>=3.1.0`, `python-multipart>=0.0.7` |

No `sse-starlette` (manual SSE). No `aiosqlite` (deferred). `httpx` already present.

## Data Structures

```python
@dataclass
class ScanTask:
    id: str                     # uuid4 hex
    start_url: str
    deep: bool
    status: str                 # pending | running | done | error
    progress_queue: asyncio.Queue
    cancel_event: asyncio.Event
    results: list | None = None
    stats: CrawlStats | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.monotonic)

scan_tasks: dict[str, ScanTask] = {}
scan_semaphore = asyncio.Semaphore(1)
```

## Interfaces / Contracts

**SSE event format** (sent as `text/event-stream`):

```
event: progress
data: {"msg": "Checking: https://..."}

event: complete
data: {"task_id": "...", "stats": {"total_links": 42, "broken_links": 2, ...}}

event: error
data: {"error": "Scan failed: connection timeout"}
```

**POST /scan** form payload: `url` (required), `deep` (optional checkbox).

## Testing Strategy

| Layer | What | Approach |
|-------|------|----------|
| Integration | POST/scan → SSE stream | Manual: `curl -N http://localhost:8000/scan/{id}/stream` |
| Unit | URL validation | Inline in app.py; trivial |
| E2E | Full scan workflow | Browser + `uvicorn web.app:app --reload` |

No test framework installed (per `openspec/config.yaml`). Manual testing for v1:
1. `uvicorn web.app:app --reload`
2. Open `http://localhost:8000`, submit a known URL
3. Verify progress messages stream in real time
4. Submit second scan → confirm 429 or busy state
5. Open generated report at `/scan/{id}/report`

## Migration / Rollout

No migration required. Rollback: `rm -rf web/` + revert `requirements.txt`.

## Open Questions

- [ ] Report path convention: `reports/` relative to project root, or temp directory? (Decision: `reports/` relative to CWD — simple, visible, cleanup manual)
- [ ] Should failed-to-send events (disconnected client) cancel the scan? (Decision: No — let it finish, client can reconnect)
