import asyncio
import httpx
from collections import deque
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from dataclasses import dataclass, field
from typing import Optional
import time


@dataclass
class LinkResult:
    url: str
    source_page: str
    anchor_text: str
    status_code: Optional[int]
    is_broken: bool
    error: Optional[str] = None
    redirect_url: Optional[str] = None
    response_time_ms: Optional[float] = None


@dataclass
class CrawlStats:
    total_links: int = 0
    broken_links: int = 0
    ok_links: int = 0
    redirects: int = 0
    skipped: int = 0
    pages_crawled: int = 0
    duration_seconds: float = 0.0


async def fetch_link(client: httpx.AsyncClient, url: str, source: str, anchor: str) -> LinkResult:
    start = time.monotonic()
    try:
        response = await client.head(url, follow_redirects=True, timeout=10)
        elapsed = (time.monotonic() - start) * 1000

        # Some servers don't support HEAD — fallback to GET
        if response.status_code in (405, 403):
            start = time.monotonic()
            response = await client.get(url, follow_redirects=True, timeout=10)
            elapsed = (time.monotonic() - start) * 1000

        redirect_url = None
        if response.history:
            redirect_url = str(response.url)

        is_broken = response.status_code >= 400
        return LinkResult(
            url=url,
            source_page=source,
            anchor_text=anchor,
            status_code=response.status_code,
            is_broken=is_broken,
            redirect_url=redirect_url,
            response_time_ms=round(elapsed, 1),
        )
    except httpx.TimeoutException:
        return LinkResult(url=url, source_page=source, anchor_text=anchor,
                          status_code=None, is_broken=True, error="Timeout")
    except httpx.ConnectError:
        return LinkResult(url=url, source_page=source, anchor_text=anchor,
                          status_code=None, is_broken=True, error="Connection error")
    except Exception as e:
        return LinkResult(url=url, source_page=source, anchor_text=anchor,
                          status_code=None, is_broken=True, error=str(e)[:80])


async def crawl_page(client: httpx.AsyncClient, url: str, base_domain: str, deep: bool) -> tuple[list[tuple], list[str]]:
    """Returns (links_on_page, internal_urls_to_follow)"""
    try:
        response = await client.get(url, follow_redirects=True, timeout=15)
        if not response.headers.get("content-type", "").lower().startswith("text/html"):
            return [], []
        soup = BeautifulSoup(response.text, "html.parser")
        links = []
        internal_to_follow = []
        seen_internal = set()
        for tag in soup.find_all("a", href=True):
            href = tag["href"].strip()
            if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
                continue
            absolute = urljoin(url, href)
            parsed = urlparse(absolute)
            if parsed.scheme not in ("http", "https"):
                continue
            anchor = tag.get_text(strip=True)[:80] or absolute
            links.append((absolute, url, anchor))
            if deep and parsed.netloc == base_domain and absolute not in seen_internal:
                seen_internal.add(absolute)
                internal_to_follow.append(absolute)
        return links, internal_to_follow
    except Exception:
        return [], []


async def run_check(
    start_url: str,
    deep: bool = False,
    concurrency: int = 20,
    progress_callback=None,
) -> tuple[list[LinkResult], CrawlStats]:

    start_time = time.monotonic()
    parsed_base = urlparse(start_url)
    base_domain = parsed_base.netloc

    visited_pages = set()
    checked_links = set()
    pages_to_visit = deque([start_url])
    all_link_tasks = []
    stats = CrawlStats()

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; LinkRotChecker/1.0; "
            "+https://github.com/youruser/linkrotchecker)"
        ),
        "Accept": "text/html,application/xhtml+xml,*/*",
    }

    async with httpx.AsyncClient(headers=headers, follow_redirects=True) as client:
        # Phase 1: crawl pages and collect links
        while pages_to_visit:
            page = pages_to_visit.popleft()
            if page in visited_pages:
                continue
            visited_pages.add(page)
            stats.pages_crawled += 1

            if progress_callback:
                progress_callback(f"Crawling: {page[:70]}")

            links, internal = await crawl_page(client, page, base_domain, deep)
            for link_tuple in links:
                url = link_tuple[0]
                if url not in checked_links:
                    checked_links.add(url)
                    all_link_tasks.append(link_tuple)

            for internal_url in internal:
                if internal_url not in visited_pages:
                    pages_to_visit.append(internal_url)

        stats.total_links = len(all_link_tasks)

        # Phase 2: check all links concurrently
        semaphore = asyncio.Semaphore(concurrency)
        results = []

        async def bounded_fetch(url, source, anchor):
            async with semaphore:
                if progress_callback:
                    progress_callback(f"Checking: {url[:70]}")
                return await fetch_link(client, url, source, anchor)

        tasks = [bounded_fetch(url, src, anc) for url, src, anc in all_link_tasks]
        raw_results = await asyncio.gather(*tasks, return_exceptions=True)
        results = [r for r in raw_results if isinstance(r, LinkResult)]

    for r in results:
        if r.is_broken:
            stats.broken_links += 1
        elif r.redirect_url:
            stats.redirects += 1
            stats.ok_links += 1
        else:
            stats.ok_links += 1

    stats.duration_seconds = round(time.monotonic() - start_time, 2)
    return results, stats