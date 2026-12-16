"""Spike for the docs review editor (#548): map rendered blocks back to source lines.

Question: can the editor render a page with the site's own renderer (Python-Markdown with
``mkdocs.yml``'s extension list) and still know which source lines each rendered block
came from, so a click edits exactly those lines (decision 2a)?

Method: markdown-it-py splits the page into top-level blocks and gives each its line range
(``token.map``); each block is rendered on its own by Python-Markdown configured from
``mkdocs.yml``; the blocks' HTML, joined, is compared with the whole page rendered at once.
Where they agree, per-block rendering loses nothing and every block carries its lines.

Run from the repository root:

    uv run python workbench/playground/docs-review/block_map_spike.py [page.md ...]

With no arguments it runs over every hand-written page under docs/ (not the generated
API and CLI reference).
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import markdown
from markdown_it import MarkdownIt
from mkdocs.config import load_config

FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
ADMONITION = re.compile(r"^\s*(!!!|\?\?\?\+?) ")
TAGS_BETWEEN = re.compile(r">\s+<")
PERMALINK = re.compile(r'<a class="headerlink"[^>]*>.*?</a>')
# Page-wide counters differ when blocks render one by one: code-line anchors number each
# code block of the page (__codelineno-3-1), and toc dedupes a repeated heading id with _1.
# Neither is content; the editor would number them itself.
COUNTERS = re.compile(r'(__(?:span|codelineno)-)\d+-|(<h\d id="[^"]*?)_\d+"')


def site_renderer() -> markdown.Markdown:
    """Python-Markdown configured exactly as mkdocs.yml configures the site."""
    cfg = load_config("mkdocs.yml")
    return markdown.Markdown(extensions=cfg["markdown_extensions"], extension_configs=cfg["mdx_configs"])


def split_blocks(source: str) -> list[tuple[int, int]]:
    """Top-level blocks of *source* as half-open line ranges ``(start, end)``, 0-based.

    markdown-it-py (CommonMark plus tables) finds the blocks. Three merges adapt it to the
    site's dialect (Python-Markdown):

    - an admonition's indented body after a blank line reads as an indented code block in
      CommonMark, so it joins the admonition;
    - a block that starts on the line right after the previous one, with no blank line
      between (a list or a fence under a paragraph line), is one block for
      Python-Markdown, which needs the blank line to start a new one;
    - a quote after a quote joins it: Python-Markdown keeps ``>`` blocks separated by a
      blank line in one ``<blockquote>``.
    """
    md = MarkdownIt("commonmark").enable("table")
    lines = source.splitlines()
    ranges: list[tuple[int, int]] = []
    kinds: list[str] = []
    for tok in md.parse(source):
        if tok.level != 0 or tok.map is None or tok.nesting == -1:
            continue
        start, end = tok.map
        if ranges:
            prev_start, prev_end = ranges[-1]
            admonition_body = tok.type == "code_block" and ADMONITION.match(lines[prev_start])
            touching = start == prev_end
            quote_after_quote = tok.type == kinds[-1] == "blockquote_open"
            if admonition_body or touching or quote_after_quote:
                ranges[-1] = (prev_start, end)
                continue
        ranges.append((start, end))
        kinds.append(tok.type)
    return ranges


def normalise(html: str) -> str:
    """HTML with inter-tag whitespace and heading permalinks removed, for comparison."""
    html = COUNTERS.sub(lambda m: m.group(1) or (m.group(2) + '"'), PERMALINK.sub("", html))
    return TAGS_BETWEEN.sub("><", html).strip()


def check(page: Path, md: markdown.Markdown) -> dict:
    """Render *page* whole and block by block; report the block count and any difference."""
    text = page.read_text(encoding="utf-8")
    fm = FRONT_MATTER.match(text)
    offset = text[: fm.end()].count("\n") if fm else 0
    body = text[fm.end() :] if fm else text

    t0 = time.perf_counter()
    whole = md.reset().convert(body)
    t_whole = time.perf_counter() - t0

    t0 = time.perf_counter()
    lines = body.splitlines()
    blocks = split_blocks(body)
    parts = []
    for start, end in blocks:
        chunk = "\n".join(lines[start:end])
        parts.append(md.reset().convert(chunk))
    t_blocks = time.perf_counter() - t0

    same = normalise(whole) == normalise("".join(parts))
    first_diff = None
    if not same:
        a, b = normalise(whole), normalise("".join(parts))
        i = next((k for k in range(min(len(a), len(b))) if a[k] != b[k]), min(len(a), len(b)))
        first_diff = (a[max(0, i - 80) : i + 80], b[max(0, i - 80) : i + 80])
    return {
        "page": str(page),
        "blocks": len(blocks),
        "first_line": offset + 1,
        "same": same,
        "ms_whole": round(t_whole * 1000, 1),
        "ms_blocks": round(t_blocks * 1000, 1),
        "diff": first_diff,
    }


def main(argv: list[str]) -> int:
    pages = [Path(a) for a in argv] or sorted(
        p
        for p in Path("docs").rglob("*.md")
        if not str(p).startswith(("docs/reference/api/", "docs/reference/cli/"))
    )
    md = site_renderer()
    results = []
    for page in pages:
        try:
            results.append(check(page, md))
        except Exception as exc:  # a snippet whose file is missing, say
            results.append({"page": str(page), "error": f"{type(exc).__name__}: {exc}"})
    errors = [r for r in results if "error" in r]
    differ = [r for r in results if r.get("same") is False]
    ok = [r for r in results if r.get("same")]
    print(f"pages {len(results)}: same {len(ok)}, differ {len(differ)}, error {len(errors)}")
    if ok:
        blocks = sorted(r["blocks"] for r in ok)
        slow = max(ok, key=lambda r: r["ms_blocks"])
        print(f"blocks per page: median {blocks[len(blocks) // 2]}, max {blocks[-1]}")
        print(
            f"slowest per-block render: {slow['page']} {slow['ms_blocks']} ms (whole page {slow['ms_whole']} ms)"
        )
    for r in differ:
        print(
            f"\nDIFFER {r['page']} ({r['blocks']} blocks)\n  whole : …{r['diff'][0]}…\n  blocks: …{r['diff'][1]}…"
        )
    for r in errors:
        print(f"\nERROR {r['page']}: {r['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
