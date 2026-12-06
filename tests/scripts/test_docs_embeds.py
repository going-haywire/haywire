"""Every code embed in ``docs/`` names a tag section, never a line range (ADR 0098).

A line range (``--8<-- "file.py:12:40"``) shows the wrong code once lines move above it,
and nothing fails. ``mkdocs build --strict`` fails on a missing file or tag, so a tag
embed cannot drift that way; this test keeps the line ranges from coming back.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"

# pymdownx.snippets' selectors after a file name: `:N`, `:N:M`, `:N:M,N:M`; an escaped
# marker (`;--8<--`) shows the syntax and embeds nothing.
INLINE = re.compile(r'(?<![;-])-{1,}8<-{1,}[ \t]+"(?P<target>[^"]+)"')
BLOCK = re.compile(r"^\s*(?<![;-])-{1,}8<-{1,}\s*$")
LINE_RANGE = re.compile(r":-?\d*(?::-?\d*)?(?:,-?\d*(?::-?\d*)?)*$")


def _targets(text: str) -> list[str]:
    """Return every snippet target of a page, inline and block form."""
    targets = [m.group("target") for m in INLINE.finditer(text)]
    in_block = False
    for line in text.splitlines():
        if BLOCK.match(line):
            in_block = not in_block
        elif in_block and line.strip():
            targets.append(line.strip())
    return targets


def _line_range_embeds() -> list[str]:
    hits = []
    for page in sorted(DOCS.rglob("*.md")):
        for target in _targets(page.read_text(encoding="utf-8")):
            if LINE_RANGE.search(target):
                hits.append(f"{page.relative_to(ROOT)}: {target}")
    return hits


def test_no_line_range_embeds():
    hits = _line_range_embeds()
    assert not hits, (
        "Embed code by tag, not by line range (docs/reference/doc-authoring.md, §4):\n" + "\n".join(hits)
    )


@pytest.mark.parametrize(
    ("snippet", "is_range"),
    [
        ('--8<-- "barn/x/y.py:12:40"', True),
        ('--8<-- "barn/x/y.py:12"', True),
        ('--8<-- "barn/x/y.py:1:3,7:9"', True),
        ('--8<-- "barn/x/y.py:math_op_worker"', False),
        ('--8<-- "barn/x/catalog.json"', False),
        (';--8<-- "barn/x/y.py:12:40"', False),
        ("--8<--\nbarn/x/y.py:12:40\n--8<--", True),
    ],
)
def test_detects_line_ranges(snippet, is_range):
    assert any(LINE_RANGE.search(t) for t in _targets(snippet)) is is_range
