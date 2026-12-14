"""The library index of a library not installed yet, read from its repository at the row's release.

A library ships its index (``<module>/docs/index.json``, written by ``haywire docs``) in its
package and its repository. For a library that is installed the studio reads the file on disk
(:class:`~haywire.core.library.index.LibraryIndex`); for one that is only in the catalog,
:func:`fetch_row_index` fetches it from the row's ``origin`` at the row's ref, through the
shared documentation cache (:func:`~haywire.core.marketstall.cache.fetch_doc`). The row's
ref is the release the row would install, so the examples and ports read are that version's.

Example::

    index = fetch_row_index(row)
    if index is not None:
        for example in index.examples.values():
            print(example.label, example_url(index, example.path))
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlparse

from haywire.core.library.index import INDEX_FILE, IndexFile
from haywire.core.marketstall.cache import fetch_doc
from haywire.core.marketstall.host_providers import resolve_host
from haywire.core.marketstall.locate import module_dir_path, resolve_row_path

if TYPE_CHECKING:
    from haywire.core.library.haybale import Haybale

logger = logging.getLogger(__name__)

__all__ = ["example_url", "fetch_row_index", "row_index_url"]


def row_index_url(row: Haybale) -> str | None:
    """Return the raw URL of *row*'s library index at the row's ref.

    Returns ``None`` when the row names no module folder, origin or ref, or its host has no
    provider (see :func:`~haywire.core.marketstall.locate.resolve_row_path`).
    """
    module_dir = module_dir_path(row)
    if not module_dir:
        return None
    return resolve_row_path(row, f"{module_dir}{INDEX_FILE}", form="raw")


def fetch_row_index(row: Haybale, *, cache_dir: Path | None = None) -> IndexFile | None:
    """Return the library index of *row* at the row's ref, fetched or from the cache.

    Blocks on the network: call it off the event loop. A ref names one release, so a cached
    body stays right.

    Returns ``None`` when the row cannot name the file (see :func:`row_index_url`), it cannot
    be fetched and is not cached, it is not an index, or it is the index of another version
    than the row's (logged).
    """
    url = row_index_url(row)
    if url is None:
        return None
    body = fetch_doc(url, row.name, cache_dir=cache_dir)
    if body is None:
        return None
    try:
        index = IndexFile.from_json(json.loads(body))
    except ValueError as exc:
        logger.warning("Ignoring the library index %s: %s", url, exc)
        return None
    if row.version and index.version and index.version != row.version:
        logger.warning(
            "Ignoring the library index %s: it is version %s, the row %s", url, index.version, row.version
        )
        return None
    return index


def example_url(index: IndexFile, path: str) -> str | None:
    """Return the browser URL of the example graph *path* of *index*, in its repository at its release.

    *path* is relative to the library's example folder, as the index keys its examples. The
    index says where it was published from (``source``), so this serves an installed
    library's index as well as a fetched one. Returns ``None`` when the index names no
    origin, tag or example folder, or its host has no provider.
    """
    source = index.source
    if not (source.origin and source.ref and source.examples):
        return None
    provider = resolve_host(urlparse(source.origin).hostname or "")
    parsed = provider.parse_origin(source.origin) if provider is not None else None
    if provider is None or parsed is None:
        return None
    owner, repo = parsed
    return provider.blob_url(owner, repo, source.ref, f"{source.examples.rstrip('/')}/{path}")
