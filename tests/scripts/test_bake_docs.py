"""Tests for scripts/bake_docs.py: the links of a page baked for the haywire-core wheel."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import bake_docs

pytestmark = pytest.mark.unit

SITE = "https://going-haywire.github.io/haywire/docs/"
PAGE = Path("use/first-graph.md")


def test_a_scene_picture_points_at_the_site_with_its_alt_text_kept():
    # The scene pictures are generated and gitignored: the rewrite must not need the file.
    text = "![The graph editor showing the saved graph](../images/scenes/no-such-scene.png)"
    assert bake_docs.rewrite_links(text, PAGE, "v1.2.3", SITE) == (
        f"![The graph editor showing the saved graph]({SITE}images/scenes/no-such-scene.png)"
    )


def test_any_picture_under_docs_points_at_the_site():
    text = "![A diagram](../architecture/flow.SVG) ![A photo](pics/desk.jpeg#top)"
    assert bake_docs.rewrite_links(text, PAGE, "v1.2.3", SITE) == (
        f"![A diagram]({SITE}architecture/flow.SVG) ![A photo]({SITE}use/pics/desk.jpeg#top)"
    )


def test_pages_and_source_files_keep_their_channels():
    text = "[ports](../guides/ports.md) [the script](../../scripts/bake_docs.py)"
    assert bake_docs.rewrite_links(text, PAGE, "v1.2.3", SITE) == (
        "[ports](farmhand://docs/guides/ports.md) "
        "[the script](https://github.com/going-haywire/haywire/blob/v1.2.3/scripts/bake_docs.py)"
    )


def test_the_site_url_is_mkdocs_site_url():
    assert bake_docs.site_url() == SITE


@pytest.mark.parametrize(("version", "line"), [("v0.6.11", "0.6"), ("0.7.0", "0.7"), ("v1.12.3", "1.12")])
def test_the_release_line_is_major_and_minor(version, line):
    assert bake_docs.release_line(version) == line


def test_a_bake_links_the_pictures_of_its_own_release_line(tmp_path, monkeypatch):
    # The site holds one version per release line, so a wheel shows its own release's pictures.
    docs = tmp_path / "docs"
    (docs / "use").mkdir(parents=True)
    (docs / "use" / "first-graph.md").write_text("![The editor](../images/scenes/editor.png)\n")
    monkeypatch.setattr(bake_docs, "DOCS_ROOT", docs)

    bake_docs.bake(tmp_path / "out", "v0.6.11")

    assert (tmp_path / "out" / "use" / "first-graph.md").read_text() == (
        f"![The editor]({SITE}0.6/images/scenes/editor.png)\n"
    )
