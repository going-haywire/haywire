"""Rewrite a docs page's relative links for a reader outside the docs site.

On the site a page links another by its relative ``.md`` path. An agent reads the
same page as an MCP resource, where a relative path leads nowhere, so each channel
that serves pages to agents turns the links into URIs the agent can open: the wheel's
bake (``farmhand://docs/…``) and the bridge's developer pages (``farmhand://dev/…`` or
``farmhand://docs/…``).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)

#: A piece of link text: a code span, whose brackets need not balance (``setting[T](x)``),
#: or one other character.
_TEXT_PIECE = r"`[^`]*`|[^\[\]`]"

#: A markdown inline link, ``[text](target)``: the text may hold code spans and plain brackets
#: one level deep (``[`OPTIONAL[INT]`](…)``, ``[see [1]](…)``); the target is captured without
#: angle brackets or a title.
LINK_RE = re.compile(rf"\[((?:{_TEXT_PIECE}|\[(?:{_TEXT_PIECE})*\])*)\]\(([^)\s]+)\)")

#: Targets that already lead somewhere outside the page's folder, or inside the page.
_AS_WRITTEN = ("http://", "https://", "farmhand://", "mailto:", "#")


def rewrite_links(
    text: str,
    page: Path,
    docs_root: Path,
    page_uri: Callable[[str], str],
    file_url: Callable[[Path], str | None] | None = None,
) -> str:
    """Return ``text`` with each relative link target replaced by one its reader can open.

    A link to another page (a ``.md`` target inside ``docs_root``) becomes
    ``page_uri(path)`` with its anchor kept. A link to any other file becomes
    ``file_url(file)``, and stays as written when ``file_url`` is ``None`` or returns
    ``None``. URLs, ``farmhand://`` URIs, ``mailto:`` and in-page anchors stay as
    written, and so does a page link that leaves ``docs_root``, with a warning.

    Args:
        text: The page's markdown.
        page: The page's path relative to ``docs_root``; its links are relative to its folder.
        docs_root: The docs folder the page belongs to.
        page_uri: Maps a linked page's POSIX path relative to ``docs_root``
            (``guides/ports.md``) to the URI to link instead.
        file_url: Maps a linked file other than a page, as an absolute path, to the
            URL to link instead, or ``None`` to keep the link as written.

    Example::

        rewrite_links(
            "[ports](../guides/ports.md#flags)",
            Path("components/node-canon.md"),
            docs_root,
            lambda path: f"farmhand://docs/{path}",
        )
        # "[ports](farmhand://docs/guides/ports.md#flags)"
    """
    root = docs_root.resolve()
    folder = (root / page).parent

    def target_for(target: str) -> str:
        path, sep, anchor = target.partition("#")
        if target.startswith(_AS_WRITTEN):
            return target
        resolved = (folder / path).resolve()
        if path.endswith(".md"):
            if not resolved.is_relative_to(root):
                logger.warning("%s: the link %s leaves the docs folder; left as written", page, target)
                return target
            return f"{page_uri(resolved.relative_to(root).as_posix())}{sep}{anchor}"
        url = file_url(resolved) if file_url is not None else None
        return target if url is None else f"{url}{sep}{anchor}"

    return LINK_RE.sub(lambda m: f"[{m.group(1)}]({target_for(m.group(2))})", text)
