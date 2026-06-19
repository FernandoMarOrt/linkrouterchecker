## Exploration: Web Interface for LinkRot Checker

### Current State

LinkRot Checker is a CLI-only Python async application. The entry point is `main.py` with argparse, which calls `linkrot/checker.py` (`run_check()`) for crawling + link checking, then `linkrot/reporter.py` (`generate_report()`) to produce a self-contained HTML file.

Key architectural points:
- **`run_check()`** is fully async (asyncio + httpx) and accepts an optional `progress_callback` for real-time updates.
- **`LinkResult`** dataclass holds per-link data (url, status, error, response_time_ms, etc.).
- **`CrawlStats`** dataclass holds aggregate stats.
- **`generate_report()`** produces a single-file HTML with inline CSS/JS — no Jinja2, no templates.
- No web server, no HTTP endpoints, no persistent storage exist.

The `progress_callback` pattern is **directly reusable** for SSE streaming — the scan already pushes status messages like `"Crawling: https://..."` and `"Checking: https://..."`.

### Affected Areas

- `linkrot/checker.py` — No changes needed. The existing `run_check()` API supports everything the web interface needs.
- `linkrot/reporter.py` — No changes needed. Can be called directly from the web layer.
- `linkrot/__init__.py` — No changes needed.
- `main.py` — No changes needed. CLI remains fully functional.
- `requirements.txt` — Add: `fastapi`, `uvicorn[standard]`, `jinja2`, `python-multipart`.
- `web/` (new) — New package for the FastAPI web application.
- `openspec/config.yaml` — Add web stack to config (optional).

---

### Approaches

#### 1. **Dedicated `web/` package with SSE streaming**

A new `web/` package alongside the existing `linkrot/` package. FastAPI app in `web/app.py`, routes in `web/routes.py`, Jinja2 templates under `web/templates/`, static files under `web/static/`.

**Scan flow:**
1. User submits URL form → POST to `/scan/start` → server creates a task ID, spawns `asyncio.create_task(run_scan(...))` that calls `run_check()` with a progress callback that writes to an in-memory `dict[task_id, dict]`.
2. Browser opens `EventSource` to `GET /scan/progress/{task_id}` — server streams JSON events (status updates, link results as they come in, final report URL).
3. When scan completes, a final event includes the report URL (served via FastAPI's `StaticFiles` or a dedicated route).

**Progress callback → SSE bridge:**
```python
async def progress_stream(task_id: str):
    """Async generator that yields SSE events from the task's progress queue."""
    while True:
        event = await progress_queues[task_id].get()
        yield f"data: {json.dumps(event)}\n\n"
        if event["type"] == "complete":
            break
```

- Pros: Clean separation of concerns, CLI untouched, SSE gives real progress, existing `progress_callback` interface reused directly, scalable to multiple concurrent scans.
- Cons: Need to manage task lifecycle (cleanup, cancellation), in-memory state doesn't survive server restart.
- Effort: Medium

#### 2. **Single-file `app.py` in project root**

A single `app.py` that creates the FastAPI app and defines routes inline. Templates directory at project root level.

```python
# app.py — simple but will grow
from fastapi import FastAPI, Request, Form
from fastapi.responses import HTMLResponse, StreamingResponse
...
```

- Pros: Minimal setup, quickest to ship.
- Cons: No separation of concerns, harder to maintain as features grow, same-level clutter with main.py, poor ergonomics for HTMX + SSE logic.
- Effort: Low (initial) / High (maintenance)

#### 3. **Plugin-style extension**

Define a plugin interface in `linkrot/__init__.py` that external web modules can register against. Web app is a separate installable package.

- Pros: Maximum decoupling, could be published independently.
- Cons: Massive overkill for a single-user CLI project, adds complexity with zero benefit, Python plugin infra is non-trivial.
- Effort: Very High

---

### Recommendation

**Approach 1: Dedicated `web/` package with SSE streaming.**

Reasons:
- The existing `progress_callback` in `run_check()` maps directly to SSE events — this is the path of least resistance.
- Zero changes to `linkrot/checker.py` or `linkrot/reporter.py` — the web layer imports and uses them as-is.
- `web/` package mirrors standard FastAPI project structure and stays maintainable.
- CLI workflow is completely unaffected (important for users who don't want the web UI).
- Adding concurrency limits and task isolation is straightforward with `asyncio.Semaphore` and per-task queues.

**File structure:**
```
linkrouterchecker/
├── main.py                    # CLI (unchanged)
├── linkrot/                   # Core lib (unchanged)
│   ├── __init__.py
│   ├── checker.py
│   └── reporter.py
├── web/                       # NEW: FastAPI web application
│   ├── __init__.py
│   ├── app.py                 # FastAPI app factory, lifespan, CORS
│   ├── routes.py              # Route handlers (scan, progress, report)
│   ├── scan_manager.py        # Background task orchestration + SSE
│   ├── templates/
│   │   ├── base.html          # Shared layout (Alpine.js + HTMX loaded here)
│   │   ├── index.html         # Main page: form + progress + results
│   │   └── report.html        # Full report (can embed existing HTML output)
│   └── static/
│       ├── style.css          # Overrides / additions
│       └── app.js             # Alpine.js components, HTMX extensions
├── requirements.txt           # +fastapi, uvicorn[standard], jinja2, python-multipart
└── openspec/
    └── changes/web-interface/ # SDD artifacts
```

### Risks

1. **Browser closure mid-scan**: The background `asyncio.Task` has no cancellation signal when the SSE connection drops. Solution — add a `weakref` or TTL-based cleanup that cancels orphan tasks after N minutes without a connected client. Also expose a `DELETE /scan/{task_id}` to cancel explicitly.

2. **Concurrent scans exhaustion**: Multiple scans can saturate network bandwidth and memory. Solution — limit concurrent scans with `asyncio.Semaphore(max_concurrent=3)`. Queue excess requests with a 503 or "try again later" response.

3. **In-memory state on server restart**: Current approach uses in-memory dicts for progress queues and results. A server restart loses active scans. Acceptable for v1 — the scan timeout is minutes, not hours. Can be mitigated later with aiosqlite or Redis.

4. **HTMX SSE limitations**: HTMX 1.x has limited native SSE support (`hx-trigger="sse:..."` plus `hx-ext="sse"`). For v1, use a plain `EventSource` in a thin Alpine.js component instead of HTMX SSE extension — it's simpler and more reliable.

5. **Large scan results memory**: A deep crawl of a large site could produce tens of thousands of `LinkResult` objects. Solution — stream results incrementally through SSE as they come in (already supported by how `run_check` processes links), don't hold everything in a list before responding.

6. **UVloop and Windows**: `uvicorn[standard]` includes uvloop which has limited Windows support. Solution — pin `uvicorn` without the `[standard]` extras on Windows, or use `asyncio` event loop policy that falls back to `ProactorEventLoop`.

### Dependencies to Add

| Package | Purpose | Notes |
|---------|---------|-------|
| `fastapi>=0.110.0` | Web framework | Async-native, great SSE support via `StreamingResponse` |
| `uvicorn>=0.27.0` | ASGI server | Run with `uvicorn web.app:app` |
| `jinja2>=3.1.0` | Template engine | FastAPI has built-in `Jinja2Templates` |
| `python-multipart>=0.0.7` | Form parsing | Required for HTMX form POSTs |
| `sse-starlette>=1.8.0` | SSE utility | Optional but simplifies SSE event handling |

Not adding: aiosqlite (v1 doesn't need persistence).

### Ready for Proposal

Yes. The exploration confirms:
- The existing `progress_callback` in `run_check()` is directly reusable for SSE streaming.
- Zero changes to the `linkrot/` core library.
- CLI workflow is completely preserved.
- The `web/` package approach is low-risk and follows standard FastAPI patterns.
- Edge cases have mitigations (TTL cleanup, semaphore limits, incremental streaming).

The proposal phase can proceed directly with Approach 1 as the recommended architecture.
