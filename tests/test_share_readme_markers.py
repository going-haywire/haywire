"""haywire share --save updates README marker blocks — spec §6.6."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_MARKER_START = "<!-- marketstall:share-url:start -->"
_MARKER_END = "<!-- marketstall:share-url:end -->"


@pytest.mark.unit
def test_update_readme_markers_rewrites_block() -> None:
    """Block between markers replaced with inline-code line containing the URL."""
    from haywire.core.publishing.readme import _update_readme_markers

    content = f"# Foo\n\n## Subscribe\n\n{_MARKER_START}\n*placeholder text*\n{_MARKER_END}\n\nMore content."
    url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    new_content = _update_readme_markers(content, url)

    assert new_content != content
    assert url in new_content
    assert "placeholder text" not in new_content
    assert _MARKER_START in new_content
    assert _MARKER_END in new_content
    assert "More content." in new_content  # surrounding content preserved


@pytest.mark.unit
def test_update_readme_markers_multiple_blocks_all_updated() -> None:
    """Per spec §6.6: multiple marker pairs in one file are all updated to the same URL."""
    from haywire.core.publishing.readme import _update_readme_markers

    content = (
        f"{_MARKER_START}\nplaceholder-one\n{_MARKER_END}\n"
        f"some text\n{_MARKER_START}\nplaceholder-two\n{_MARKER_END}\n"
    )
    url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    new_content = _update_readme_markers(content, url)

    assert new_content.count(url) == 2
    assert "placeholder-one" not in new_content
    assert "placeholder-two" not in new_content


@pytest.mark.unit
def test_share_save_updates_root_readme(tmp_path: Path) -> None:
    """End-to-end: write_marketstall rewrites the root README's marker block."""
    from unittest.mock import patch

    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    # Scaffold: root README + one barn library.
    (tmp_path / ".git").mkdir()
    (tmp_path / "README.md").write_text(f"# Project\n\n{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n")
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    (lib_dir / "pyproject.toml").write_text(
        '[project]\nname = "haybale-foo"\nversion = "0.1.0"\ndescription = "x"\n'
    )

    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            result = write_marketstall(tmp_path)

    expected_url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    assert result.share_url == expected_url
    assert expected_url in (tmp_path / "README.md").read_text()


@pytest.mark.unit
def test_share_save_updates_barn_library_readme(tmp_path: Path) -> None:
    from unittest.mock import patch

    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    (tmp_path / ".git").mkdir()
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    (lib_dir / "pyproject.toml").write_text(
        '[project]\nname = "haybale-foo"\nversion = "0.1.0"\ndescription = "x"\n'
    )
    (lib_dir / "README.md").write_text(f"# Foo\n\n{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n")

    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            write_marketstall(tmp_path)

    expected_url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    assert expected_url in (lib_dir / "README.md").read_text()


@pytest.mark.unit
def test_share_save_no_update_readme_flag_suppresses(tmp_path: Path) -> None:
    """--no-update-readme leaves all READMEs untouched."""
    from unittest.mock import patch

    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    (tmp_path / ".git").mkdir()
    (tmp_path / "README.md").write_text(f"{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n")
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    (lib_dir / "pyproject.toml").write_text(
        '[project]\nname = "haybale-foo"\nversion = "0.1.0"\ndescription = "x"\n'
    )

    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            write_marketstall(tmp_path, update_readme=False)

    assert "placeholder" in (tmp_path / "README.md").read_text()


@pytest.mark.unit
def test_share_save_no_share_url_skips_readme_update(tmp_path: Path) -> None:
    """When share URL can't be derived (no remote), READMEs are not touched."""
    from unittest.mock import patch

    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    (tmp_path / ".git").mkdir()
    (tmp_path / "README.md").write_text(f"{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n")
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    (lib_dir / "pyproject.toml").write_text(
        '[project]\nname = "haybale-foo"\nversion = "0.1.0"\ndescription = "x"\n'
    )

    with patch.object(share_url, "_get_remote_url", return_value=None):
        result = write_marketstall(tmp_path)

    assert result.share_url is None
    assert "placeholder" in (tmp_path / "README.md").read_text()


@pytest.mark.unit
def test_share_save_finds_case_insensitive_readme(tmp_path: Path) -> None:
    """Per spec §6.6: 'Readme.md' (case variant) is found if README.md is absent."""
    from unittest.mock import patch

    from haywire.core.publishing import url as share_url
    from haywire.core.publishing import write_marketstall

    (tmp_path / ".git").mkdir()
    (tmp_path / "Readme.md").write_text(  # lowercase 'e', capital 'R'
        f"# x\n{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n"
    )
    lib_dir = tmp_path / "barn" / "haybale-foo"
    lib_dir.mkdir(parents=True)
    (lib_dir / "pyproject.toml").write_text(
        '[project]\nname = "haybale-foo"\nversion = "0.1.0"\ndescription = "x"\n'
    )

    with patch.object(share_url, "_get_remote_url", return_value="git@github.com:alice/cool-libs.git"):
        with patch.object(share_url, "_get_current_ref", return_value="main"):
            write_marketstall(tmp_path)

    expected_url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    assert expected_url in (tmp_path / "Readme.md").read_text()


# ─────────────────────────────────────────────────────────────────────────────
# One URL per fenced block.
#
# Both URLs used to share a single ```sh block with comment lines labelling
# them. That renders fine and copies wrong: every git host's copy button yields
# the WHOLE block, so a reader aiming at one URL got both plus the comments —
# and pasting that into Add Source fails.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_each_url_gets_its_own_fenced_block() -> None:
    from haywire.core.publishing.readme import _update_readme_markers

    content = f"{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n"
    url = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    tagged_url = "https://github.com/alice/cool-libs/blob/v1.2.0/marketstall.toml"

    new_content = _update_readme_markers(content, url, tagged_url=tagged_url)

    blocks = re.findall(r"```sh\n(.*?)\n```", new_content, re.DOTALL)
    assert blocks == [url, tagged_url], "each block must hold exactly one URL and nothing else"


@pytest.mark.unit
def test_labels_sit_outside_the_fence() -> None:
    """A label inside the fence is copied along with the URL."""
    from haywire.core.publishing.readme import _update_readme_markers

    content = f"{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n"
    new_content = _update_readme_markers(
        content,
        "https://example.com/a/marketstall.toml",
        tagged_url="https://example.com/b/marketstall.toml",
    )

    for block in re.findall(r"```sh\n(.*?)\n```", new_content, re.DOTALL):
        assert "\n" not in block
        assert not block.startswith("#")
    blocks = re.findall(r"```sh\n(.*?)\n```", new_content, re.DOTALL)
    assert sorted(blocks) == [
        "https://example.com/a/marketstall.toml",
        "https://example.com/b/marketstall.toml",
    ]


@pytest.mark.unit
def test_single_block_when_there_is_no_tag() -> None:
    from haywire.core.publishing.readme import _update_readme_markers

    content = f"{_MARKER_START}\n*placeholder*\n{_MARKER_END}\n"
    new_content = _update_readme_markers(content, "https://example.com/a/marketstall.toml")

    assert re.findall(r"```sh\n(.*?)\n```", new_content, re.DOTALL) == [
        "https://example.com/a/marketstall.toml"
    ]
