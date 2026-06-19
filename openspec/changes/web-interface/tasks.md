# Tasks: Web Interface

## Review Workload Forecast

| Field | Value |
|-------|-------|
| Estimated changed lines | ~120-160 |
| 400-line budget risk | Low |
| Chained PRs recommended | No |
| Suggested split | Single PR |
| Delivery strategy | single-pr |

Decision needed before apply: No
Chained PRs recommended: No
Chain strategy: size-exception
400-line budget risk: Low

## Phase 1: Foundation

- [x] 1.1 Create `web/__init__.py` — empty package marker
- [x] 1.2 Create `web/app.py` — FastAPI app with lifespan, `ScanTask` dataclass, `asyncio.Semaphore(1)`, 5 routes (GET `/`, POST `/scan`, GET `/scan/{id}`, GET `/scan/{id}/stream`, GET `/scan/{id}/report`), SSE `StreamingResponse`, report static serving
- [x] 1.3 Update `requirements.txt` — add `fastapi>=0.110.0`, `uvicorn>=0.27.0`, `jinja2>=3.1.0`, `python-multipart>=0.0.7`

## Phase 2: Templates

- [x] 2.1 Create `web/templates/base.html` — HTML5 skeleton with HTMX + Alpine.js CDN, `{% block content %}` slot
- [x] 2.2 Create `web/templates/index.html` — URL input form with Alpine.js `x-data` for button state, deep checkbox, submit
- [x] 2.3 Create `web/templates/scan.html` — Progress bar, status line, results summary; Alpine.js `ScanApp()` with native `EventSource` for SSE

## Phase 3: Integration & Verification

- [x] 3.1 Run `pip install -r requirements.txt` — deps installed: fastapi, uvicorn, jinja2, python-multipart
- [x] 3.2 Import check: `python -c "import web.app"` — no errors
- [x] 3.3 Start `uvicorn web.app:app` — clean startup on multiple ports
- [x] 3.4 E2E: GET `/` → 200 with HTMX+Alpine; POST `/scan` → 302; GET `/scan/{id}` → 200; GET `/scan/{id}/stream` → 200 text/event-stream; GET `/scan/{id}/report` → 200 (generated report); GET invalid → 404; semaphore busy → 429 when applicable
