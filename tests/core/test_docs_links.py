"""A docs page's relative links, rewritten for an agent that reads the page outside the site."""

from __future__ import annotations

import logging
from pathlib import Path

from haywire.core.docs.links import rewrite_links

PAGE = Path("components/nodes/node-canon.md")


def _docs(path: str) -> str:
    return f"farmhand://docs/{path}"


def test_a_page_link_becomes_the_channel_s_uri_with_its_anchor(tmp_path):
    text = "See [ports](../../guides/ports.md#flags) and [settings](../settings/setting-canon.md)."
    assert rewrite_links(text, PAGE, tmp_path, _docs) == (
        "See [ports](farmhand://docs/guides/ports.md#flags) and "
        "[settings](farmhand://docs/components/settings/setting-canon.md)."
    )


def test_a_link_whose_text_holds_brackets_is_rewritten(tmp_path):
    text = (
        "[`setting[INT]`](../../reference/api/setting.md), "
        "[`OPTIONAL[OPTIONAL[T]]`](../../reference/api/types.md#optional), "
        "[`setting[T](default, ...)`](../../reference/api/setting.md) and [see [1]](../../guides/ports.md)"
    )
    assert rewrite_links(text, PAGE, tmp_path, _docs) == (
        "[`setting[INT]`](farmhand://docs/reference/api/setting.md), "
        "[`OPTIONAL[OPTIONAL[T]]`](farmhand://docs/reference/api/types.md#optional), "
        "[`setting[T](default, ...)`](farmhand://docs/reference/api/setting.md) and "
        "[see [1]](farmhand://docs/guides/ports.md)"
    )


def test_urls_uris_and_anchors_stay_as_written(tmp_path):
    text = "[a](https://example.org/x.md) [b](farmhand://dev/w.md) [c](#top) [d](mailto:x@example.org)"
    assert rewrite_links(text, PAGE, tmp_path, _docs) == text


def test_a_page_link_that_leaves_the_docs_folder_stays_and_warns(tmp_path, caplog):
    text = "[readme](../../../README.md)"
    with caplog.at_level(logging.WARNING, logger="haywire.core.docs.links"):
        assert rewrite_links(text, PAGE, tmp_path, _docs) == text
    assert "leaves the docs folder" in caplog.text


def test_a_file_link_takes_the_file_url_or_stays(tmp_path):
    text = "[diagram](../../assets/flow.svg#part)"
    assert rewrite_links(text, PAGE, tmp_path, _docs) == text
    assert rewrite_links(text, PAGE, tmp_path, _docs, lambda file: f"https://host/{file.name}") == (
        "[diagram](https://host/flow.svg#part)"
    )
