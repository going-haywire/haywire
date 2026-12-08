"""Drive the version picker of a gh-pages checkout served at http://127.0.0.1:8765/haywire/ (python3 -m http.server 8765 in its parent folder)."""
from playwright.sync_api import sync_playwright
base = "http://127.0.0.1:8765/haywire/docs/"
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    pg.goto(base); pg.wait_for_url("**/latest/**"); print("root ->", pg.url)
    pg.goto(base + "0.6/use/first-graph/"); pg.wait_for_selector(".md-version__current", timeout=10000)
    print("current:", pg.inner_text(".md-version__current"))
    print("listed:", [e.inner_text() for e in pg.query_selector_all(".md-version__link")])
    pg.hover(".md-version"); pg.click(".md-version__link:has-text('dev')")
    pg.wait_for_url("**/dev/**"); print("switched ->", pg.url)
    pg.goto(base + "latest/use/first-graph/"); pg.wait_for_selector(".md-version__current"); print("latest shows:", pg.inner_text(".md-version__current"), pg.url)
    b.close()
