"""
LinkRot Checker — Web interface (FastAPI)

Provides a browser-based UI for scanning websites, watching progress via SSE,
and viewing generated reports. Zero changes to linkrot/ core library.
"""

import asyncio
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from linkrot.checker import run_check, CrawlStats
from linkrot.reporter import generate_report


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class ScanTask:
    """Holds state and a progress queue for a single scan session."""
    id: str
    start_url: str
    deep: bool
    status: str = "pending"          # pending | running | done | error
    progress_queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=500))
    results: list | None = None
    stats: CrawlStats | None = None
    error: str | None = None


# In-memory registry — restarts will not survive, which is acceptable for v1
scan_tasks: dict[str, ScanTask] = {}
scan_semaphore = asyncio.Semaphore(1)

# Resolve paths relative to this file so the app works from any CWD
BASE_DIR = Path(__file__).parent.parent
REPORTS_DIR = BASE_DIR / "reports"
TEMPLATES_DIR = BASE_DIR / "web" / "templates"


# ---------------------------------------------------------------------------
# App initialisation
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    yield

app = FastAPI(title="LinkRot Checker", lifespan=lifespan)

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

STATIC_DIR = BASE_DIR / "web" / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_progress_callback(queue: asyncio.Queue):
    """Return a synchronous callback that pushes messages onto *queue*."""
    def cb(msg: str):
        try:
            queue.put_nowait({"type": "progress", "msg": msg})
        except asyncio.QueueFull:
            pass  # drop oldest messages when queue is congested
    return cb


def validate_url(url: str) -> str:
    """Normalise and validate a URL. Raises HTTPException on failure."""
    if not url or not url.strip():
        raise HTTPException(status_code=400, detail="URL is required")
    url = url.strip()
    parsed = urlparse(url)
    if not parsed.scheme:
        url = "https://" + url
        parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(status_code=400, detail="URL must start with http:// or https://")
    if not parsed.netloc:
        raise HTTPException(status_code=400, detail="Invalid URL — no hostname")
    return url


# ---------------------------------------------------------------------------
# Background scan runner
# ---------------------------------------------------------------------------

async def run_scan(task: ScanTask):
    """Execute run_check in the background and release semaphore when done."""
    try:
        task.status = "running"
        cb = make_progress_callback(task.progress_queue)

        results, stats = await run_check(
            task.start_url,
            deep=task.deep,
            concurrency=20,
            progress_callback=cb,
        )

        # Write the HTML report to disk
        report_filename = f"scan_{task.id}.html"
        report_path = str(REPORTS_DIR / report_filename)
        generate_report(results, stats, task.start_url, report_path)

        task.results = results
        task.stats = stats
        task.status = "done"

        # Push completion event — SSE generator will pick it up
        try:
            task.progress_queue.put_nowait({
                "type": "complete",
                "task_id": task.id,
                "stats": stats,
                "report_path": report_path,
            })
        except asyncio.QueueFull:
            pass  # queue congested, but scan succeeded — user can still access report

    except asyncio.CancelledError:
        task.status = "error"
        task.error = "Scan cancelled"
    except Exception as exc:
        task.status = "error"
        task.error = str(exc)
        try:
            task.progress_queue.put_nowait({"type": "error", "error": str(exc)})
        except Exception:
            pass
    finally:
        scan_semaphore.release()


# ---------------------------------------------------------------------------
# SSE generator
# ---------------------------------------------------------------------------

async def sse_generator(task: ScanTask):
    """Async generator yielding SSE events from the task's progress queue."""
    # Handle reconnects — if task is already terminal, emit the final event immediately
    if task.status == "done" and task.stats:
        stats_dict = {
            "total_links": task.stats.total_links,
            "broken_links": task.stats.broken_links,
            "ok_links": task.stats.ok_links,
            "redirects": task.stats.redirects,
            "pages_crawled": task.stats.pages_crawled,
            "duration_seconds": task.stats.duration_seconds,
        }
        yield (
            f"event: complete\n"
            f"data: {json.dumps({'task_id': task.id, 'stats': stats_dict})}\n\n"
        )
        return
    elif task.status == "error":
        yield f"event: error\ndata: {json.dumps({'error': task.error or 'Unknown error'})}\n\n"
        return

    try:
        while True:
            msg = await task.progress_queue.get()

            if msg["type"] == "progress":
                yield f"event: progress\ndata: {json.dumps({'msg': msg['msg']})}\n\n"

            elif msg["type"] == "complete":
                stats = msg["stats"]
                stats_dict = {
                    "total_links": stats.total_links,
                    "broken_links": stats.broken_links,
                    "ok_links": stats.ok_links,
                    "redirects": stats.redirects,
                    "pages_crawled": stats.pages_crawled,
                    "duration_seconds": stats.duration_seconds,
                }
                yield (
                    f"event: complete\n"
                    f"data: {json.dumps({'task_id': msg['task_id'], 'stats': stats_dict, 'report_path': msg['report_path']})}\n\n"
                )
                break

            elif msg["type"] == "error":
                yield f"event: error\ndata: {json.dumps({'error': msg['error']})}\n\n"
                break
    except asyncio.CancelledError:
        pass  # client disconnected — that's fine


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Show the scan form."""
    return templates.TemplateResponse(request, "index.html")


@app.post("/scan")
async def start_scan(
    request: Request,
    url: str = Form(...),
    deep: bool = Form(False),
):
    """Validate input, acquire semaphore, launch background scan, redirect to status page."""
    url = validate_url(url)

    # Atomic acquire — no TOCTOU race between check and acquire
    try:
        await asyncio.wait_for(scan_semaphore.acquire(), timeout=0.001)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        raise HTTPException(
            status_code=429,
            detail="A scan is already in progress. Please wait until it finishes.",
        )

    try:
        task_id = uuid.uuid4().hex
        task = ScanTask(id=task_id, start_url=url, deep=deep)
        scan_tasks[task_id] = task
    except Exception:
        scan_semaphore.release()
        raise

    asyncio.create_task(run_scan(task))

    return RedirectResponse(url=f"/scan/{task_id}", status_code=302)


@app.get("/scan/{task_id}", response_class=HTMLResponse)
async def scan_status(request: Request, task_id: str):
    """Show scan progress/results page (client-side SSE connects automatically)."""
    task = scan_tasks.get(task_id)
    if not task:
        return HTMLResponse("Scan task not found.", status_code=404)
    return templates.TemplateResponse(request, "scan.html", {
        "task_id": task_id,
        "task": task,
    })


@app.get("/scan/{task_id}/stream")
async def scan_stream(task_id: str):
    """SSE endpoint — streams progress, complete, or error events."""
    task = scan_tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task not found")

    return StreamingResponse(
        sse_generator(task),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/scan/{task_id}/report")
async def scan_report(task_id: str):
    """Serve the generated HTML report. Path traversal is prevented by validating task_id."""
    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
        raise HTTPException(status_code=404, detail="Invalid task ID")
    report_path = REPORTS_DIR / f"scan_{task_id}.html"
    if not report_path.is_file():
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(str(report_path), media_type="text/html",
                        headers={"X-Frame-Options": "SAMEORIGIN"})
