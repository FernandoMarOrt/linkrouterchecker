#!/usr/bin/env python3
"""
LinkRot Checker — Scan websites for broken links and generate beautiful HTML reports.
"""

import asyncio
import argparse
import re
import sys
from urllib.parse import urlparse

try:
    from rich.console import Console
    from rich.progress import Progress, SpinnerColumn, TextColumn
    from rich.table import Table
    from rich.panel import Panel
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

from linkrot.checker import run_check
from linkrot.reporter import generate_report


console = Console() if HAS_RICH else None


def validate_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme:
        url = "https://" + url
        parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        print(f"Error: URL must start with http:// or https://")
        sys.exit(1)
    if not parsed.netloc:
        print(f"Error: Invalid URL: {url}")
        sys.exit(1)
    return url


def print_banner():
    if HAS_RICH:
        console.print(Panel.fit(
            "[bold cyan]:link: LinkRot Checker[/bold cyan]\n"
            "[dim]Scan websites for broken links[/dim]",
            border_style="cyan"
        ))
    else:
        print("=" * 50)
        print("  LinkRot Checker — Broken link scanner")
        print("=" * 50)


def print_summary(stats, broken, output_path):
    if HAS_RICH:
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column(style="dim")
        table.add_column(style="bold")
        table.add_row("Pages crawled:", str(stats.pages_crawled))
        table.add_row("Total links:", str(stats.total_links))
        table.add_row("OK:", f"[green]{stats.ok_links}[/green]")
        table.add_row("Broken:", f"[red]{stats.broken_links}[/red]")
        table.add_row("Redirects:", f"[yellow]{stats.redirects}[/yellow]")
        table.add_row("Duration:", f"{stats.duration_seconds}s")
        console.print(Panel(table, title="[bold]Summary[/bold]", border_style="dim"))
        if broken:
            console.print(f"\n[bold red]⚠ {len(broken)} broken link(s) found:[/bold red]")
            for r in broken[:10]:
                code = str(r.status_code) if r.status_code else r.error or "?"
                console.print(f"  [red]✗[/red] [{code}] {r.url[:80]}")
                console.print(f"    [dim]Found on: {r.source_page[:70]}[/dim]")
            if len(broken) > 10:
                console.print(f"  [dim]… and {len(broken) - 10} more (see report)[/dim]")
        else:
            console.print("\n[bold green]✓ No broken links found![/bold green]")
        console.print(f"\n[bold]:page_facing_up: Report saved:[/bold] [cyan]{output_path}[/cyan]")
    else:
        print(f"\nSummary:")
        print(f"  Pages crawled : {stats.pages_crawled}")
        print(f"  Total links   : {stats.total_links}")
        print(f"  OK            : {stats.ok_links}")
        print(f"  Broken        : {stats.broken_links}")
        print(f"  Redirects     : {stats.redirects}")
        print(f"  Duration      : {stats.duration_seconds}s")
        print(f"\nReport saved: {output_path}")


async def main_async(args):
    url = validate_url(args.url)
    netloc = urlparse(url).netloc
    # Sanitize for Windows filenames (colons, etc.)
    safe_netloc = re.sub(r'[\\/*?:"<>|]', '_', netloc).replace('.', '_')
    output = args.output or f"report_{safe_netloc}.html"

    print_banner()

    if HAS_RICH:
        console.print(f"\n[bold]Target:[/bold] {url}")
        console.print(f"[bold]Mode:[/bold] {'Deep crawl (follow internal links)' if args.deep else 'Single page'}")
        console.print(f"[bold]Concurrency:[/bold] {args.concurrency} requests\n")

    last_msg = [""]

    def progress_cb(msg: str):
        last_msg[0] = msg

    if HAS_RICH:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            console=console,
        ) as progress:
            task = progress.add_task("Scanning...", total=None)

            stop_event = asyncio.Event()

            async def update_desc():
                while not stop_event.is_set():
                    progress.update(task, description=last_msg[0][:70] or "Scanning...")
                    await asyncio.sleep(0.2)

            update_task = asyncio.create_task(update_desc())
            results, stats = await run_check(url, deep=args.deep, concurrency=args.concurrency, progress_callback=progress_cb)
            stop_event.set()
            update_task.cancel()
    else:
        print(f"Scanning {url} ...")
        results, stats = await run_check(url, deep=args.deep, concurrency=args.concurrency)

    generate_report(results, stats, url, output)
    broken = [r for r in results if r.is_broken]
    print_summary(stats, broken, output)

    return 1 if broken else 0


def main():
    # Fix Windows console encoding — prevents UnicodeEncodeError on emoji/output
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="LinkRot Checker — Scan websites for broken links",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py https://example.com
  python main.py https://example.com --deep
  python main.py https://myblog.com --output my_report.html
  python main.py https://example.com --concurrency 30
        """
    )
    parser.add_argument("url", help="URL to scan (e.g. https://example.com)")
    parser.add_argument("--deep", action="store_true",
                        help="Follow internal links and scan the entire site")
    parser.add_argument("--output", "-o", metavar="FILE",
                        help="Output HTML report path (default: report_<domain>.html)")
    parser.add_argument("--concurrency", "-c", type=int, default=20,
                        help="Max concurrent requests (default: 20)")

    args = parser.parse_args()
    exit_code = asyncio.run(main_async(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()