# Proposal: Web Interface

## Intent

Add a web UI to LinkRot Checker so users can scan URLs, watch progress in real time, and view results without the terminal. The CLI (`main.py`) stays completely untouched.

## Scope

### In Scope
- `web/` package: `app.py`, `routes.py`, `scan_manager.py`, `templates/`, `static/`
- Real-time progress via SSE streaming (`EventSource`)
- Jinja2 templates with HTMX for dynamic view updates
- Alpine.js for lightweight client interactivity (form state, progress indicator feedback)
- Form-based URL input + scan trigger → progress → results page
- Static report served from `reports/` directory
- Concurrent scan limit (semaphore, max 3 active scans)
- Orphan task cleanup (TTL-based, 5 min without connected client)
- Updated `requirements.txt`

### Out of Scope
- Authentication or user sessions
- Persistent database or task history (aiosqlite deferred)
- Multi-user isolation
- Changes to `main.py`, `linkrot/checker.py`, or `linkrot/reporter.py`
- Deployment config, Docker, or CI

## Capabilities

### New Capabilities
None — this is a pure implementation change. The core scanning behavior (`run_check`, `LinkResult`, `CrawlStats`) is unchanged.

### Modified Capabilities
None — no existing specs to modify.

## Approach

New `web/` package with FastAPI. Scan runs as `asyncio.create_task()`; `run_check()`'s `progress_callback` pushes status to an `asyncio.Queue` per task. An async generator reads the queue and yields SSE events via `StreamingResponse`. HTMX handles dynamic DOM updates; Alpine.js manages ephemeral client state (form validation, progress bar animation).

File structure under `web/`:
- `app.py` — FastAPI app factory, lifespan handlers
- `routes.py` — `GET /`, `POST /scan/start`, `GET /scan/progress/{task_id}`, `GET /report/{path}`
- `scan_manager.py` — task registry, semaphore, progress queues, orphan cleanup
- `templates/base.html` — layout + Alpine.js + HTMX CDN
- `templates/index.html` — form + progress + results
- `static/style.css` — minimal theme overrides

## Affected Areas

| Area | Impact | Description |
|------|--------|-------------|
| `web/` | New | FastAPI application with routes, templates, static assets |
| `requirements.txt` | Modified | Add fastapi, uvicorn, jinja2, python-multipart, sse-starlette |

## Risks

| Risk | Likelihood | Mitigation |
|------|------------|------------|
| Browser close orphans background task | Medium | TTL-based cleanup (5min), manual cancel via `DELETE /scan/{task_id}` |
| In-memory state lost on server restart | Low | Acceptable for v1 — scan duration is minutes, not hours |
| Concurrent scans saturate network/memory | Low | `asyncio.Semaphore` limits to 3 concurrent scans; 503 on queue full |
| uvloop+Windows compatibility | Medium | Pin `uvicorn` without `[standard]` extras; fallback to `ProactorEventLoop` |

## Rollback Plan

1. Delete `web/` directory
2. Remove `fastapi`, `uvicorn`, `jinja2`, `python-multipart` from `requirements.txt`
3. Reinstall: `pip install -r requirements.txt`

## Dependencies

- `fastapi>=0.110.0`, `uvicorn>=0.27.0`, `jinja2>=3.1.0`, `python-multipart>=0.0.7`, `sse-starlette>=1.8.0`

## Success Criteria

- [ ] `uvicorn web.app:app --reload` starts without errors
- [ ] User opens `http://localhost:8000`, sees the scan form
- [ ] User pastes a URL, clicks scan, sees real-time progress in browser
- [ ] On completion, results page displays with report summary and link to detailed report
- [ ] `python main.py --help` still works and is unaffected
- [ ] Running two scans simultaneously shows correct isolated progress for each
