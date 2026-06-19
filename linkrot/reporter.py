import html
from datetime import datetime
from pathlib import Path
from string import Template
from typing import Optional


def status_badge(code: Optional[int], error: Optional[str]) -> str:
    if error:
        label = html.escape(error[:30])
        return f'<span class="badge badge-error">{label}</span>'
    if code is None:
        return '<span class="badge badge-error">Unknown</span>'
    if code < 300:
        return f'<span class="badge badge-ok">{code} OK</span>'
    if code < 400:
        return f'<span class="badge badge-redirect">{code} Redirect</span>'
    if code == 404:
        return f'<span class="badge badge-error">404 Not Found</span>'
    if code >= 500:
        return f'<span class="badge badge-error">{code} Server Error</span>'
    return f'<span class="badge badge-error">{code}</span>'


def generate_report(results, stats, start_url: str, output_path: str):
    broken = [r for r in results if r.is_broken]
    redirects = [r for r in results if not r.is_broken and r.redirect_url]
    ok = [r for r in results if not r.is_broken and not r.redirect_url]

    broken_rows = ""
    for r in broken:
        badge = status_badge(r.status_code, r.error)
        source_short = r.source_page[:60] + ("…" if len(r.source_page) > 60 else "")
        anchor = r.anchor_text[:40] + ("…" if len(r.anchor_text) > 40 else "")
        url_short = r.url[:70] + ("…" if len(r.url) > 70 else "")
        time_str = f"{r.response_time_ms}ms" if r.response_time_ms else "—"
        broken_rows += f"""
        <tr>
          <td><a href="{html.escape(r.url)}" target="_blank" title="{html.escape(r.url)}">{html.escape(url_short)}</a></td>
          <td>{badge}</td>
          <td class="muted" title="{html.escape(r.source_page)}">{html.escape(source_short)}</td>
          <td class="muted">{html.escape(anchor)}</td>
          <td class="muted">{time_str}</td>
        </tr>"""

    redirect_rows = ""
    for r in redirects:
        dest = r.redirect_url[:60] + ("…" if r.redirect_url and len(r.redirect_url) > 60 else "")
        url_short = r.url[:60] + ("…" if len(r.url) > 60 else "")
        redirect_rows += f"""
        <tr>
          <td><a href="{html.escape(r.url)}" target="_blank" title="{html.escape(r.url)}">{html.escape(url_short)}</a></td>
          <td><span class="badge badge-redirect">{r.status_code}</span></td>
          <td class="muted" title="{html.escape(r.redirect_url or '')}">{html.escape(dest)}</td>
          <td class="muted">{r.response_time_ms}ms</td>
        </tr>"""

    # Build broken section HTML
    if broken:
        broken_section = f"""<table id='broken-table'><thead><tr><th>URL</th><th>Status</th><th>Found on</th><th>Anchor text</th><th>Time</th></tr></thead><tbody>{broken_rows}</tbody></table>"""
    else:
        broken_section = """<div class='empty'><svg width='40' height='40' viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='1.5'><path d='M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z'/></svg><p>No broken links found 🎉</p></div>"""

    # Build redirect section HTML
    if redirects:
        redirect_section = f"""<table id='redirect-table'><thead><tr><th>URL</th><th>Code</th><th>Destination</th><th>Time</th></tr></thead><tbody>{redirect_rows}</tbody></table>"""
    else:
        redirect_section = """<div class='empty'><p style='color:var(--muted); font-size:13px'>No redirects found</p></div>"""

    # Compute health metrics
    total = stats.total_links or 1  # avoid division by zero
    health_pct = round(stats.ok_links / total * 100)
    ok_pct = round(stats.ok_links / total * 100)
    broken_pct = round(stats.broken_links / total * 100)
    redirect_pct = round(stats.redirects / total * 100)
    stroke_offset = round(283 - (283 * health_pct / 100))
    accent_color = "#22c55e" if health_pct >= 90 else "#f59e0b" if health_pct >= 70 else "#ef4444"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Load and render template
    template_path = Path(__file__).parent / "report_template.html"
    template = Template(template_path.read_text(encoding="utf-8"))
    report_html = template.substitute(
        start_url_escaped=html.escape(start_url),
        generated_time=now,
        duration_seconds=stats.duration_seconds,
        pages_crawled=stats.pages_crawled,
        total_links=stats.total_links,
        ok_links=stats.ok_links,
        broken_links=stats.broken_links,
        redirect_count=stats.redirects,
        health_pct=health_pct,
        stroke_offset=stroke_offset,
        accent_color=accent_color,
        ok_pct=ok_pct,
        broken_pct=broken_pct,
        redirect_pct=redirect_pct,
        broken_count=len(broken),
        broken_section=broken_section,
        redirect_count_label=len(redirects),
        redirect_section=redirect_section,
    )

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report_html)