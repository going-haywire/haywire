"""Drive the version picker of a gh-pages checkout served under ``/haywire/``.

Serve the checkout's parent folder with ``python3 -m http.server 8765``, then run this with
the workspace's Playwright: ``uv run python -I picker.py``.
"""

from __future__ import annotations

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8765/haywire/docs/"
CURRENT = ".md-version__current"


def out(line: str) -> None:
    """Print one result line for the person running the check (CS-L2)."""
    print(line)  # noqa: T201


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()

        page.goto(BASE)
        page.wait_for_url("**/latest/**")
        out(f"root -> {page.url}")

        page.goto(BASE + "0.6/use/first-graph/")
        page.wait_for_selector(CURRENT, timeout=10000)
        out(f"current: {page.inner_text(CURRENT)}")
        out(f"listed: {[e.inner_text() for e in page.query_selector_all('.md-version__link')]}")

        page.hover(".md-version")
        page.click(".md-version__link:has-text('dev')")
        page.wait_for_url("**/dev/**")
        out(f"switched -> {page.url}")

        page.goto(BASE + "latest/use/first-graph/")
        page.wait_for_selector(CURRENT)
        out(f"latest shows: {page.inner_text(CURRENT)} at {page.url}")
        browser.close()


if __name__ == "__main__":
    main()
