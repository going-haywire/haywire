"""Spike for the docs review editor (#548): move a menu entry in mkdocs.yml and keep the file.

Question: can a menu move rewrite ``nav:`` in ``mkdocs.yml`` without losing the comments
that explain the structure, or the ``!!python/name`` tag in ``markdown_extensions``?

Method: ruamel.yaml in round-trip mode loads the file, (1) writes it back untouched, then
(2) moves "Flow meters" from Use › How-to to the end of Use › Concepts and writes again.
Each result is diffed against the original. ruamel.yaml is not a dependency of the
workspace, so run it with:

    uv run --with ruamel.yaml python workbench/playground/docs-review/nav_roundtrip_spike.py
"""

from __future__ import annotations

import difflib
import io
import sys
from pathlib import Path

from ruamel.yaml import YAML

SOURCE = Path("mkdocs.yml")


def dump(yaml: YAML, data: object) -> str:
    buf = io.StringIO()
    yaml.dump(data, buf)
    return buf.getvalue()


def find(seq: list, title: str) -> tuple[list, int]:
    """The list holding the entry titled *title*, and its index, searched depth first."""
    for i, item in enumerate(seq):
        if isinstance(item, dict):
            if title in item:
                return seq, i
            for value in item.values():
                if isinstance(value, list):
                    try:
                        return find(value, title)
                    except KeyError:
                        pass
    raise KeyError(title)


def show_diff(label: str, before: str, after: str) -> None:
    diff = list(difflib.unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=1))
    print(f"--- {label}: {len(diff)} diff lines")
    print("\n".join(diff[:60]))


def main() -> int:
    original = SOURCE.read_text(encoding="utf-8")
    yaml = YAML()  # round-trip: keeps comments, key order, tags
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    data = yaml.load(original)

    show_diff("load + dump, untouched", original, dump(yaml, data))

    holder, i = find(data["nav"], "Flow meters")
    entry = holder.pop(i)
    use = next(item["Use"] for item in data["nav"] if isinstance(item, dict) and "Use" in item)
    concepts = next(item["Concepts"] for item in use if "Concepts" in item)
    concepts.append(entry)
    show_diff("after moving 'Flow meters' to Use › Concepts", original, dump(yaml, data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
