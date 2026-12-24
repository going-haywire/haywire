"""Downloading a library's examples into the Examples volume from raw URLs, with a version stamp (#505)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from haywire.core.errors import Refusal
from haywire.core.library.example_download import (
    STAMP_FILE,
    ExampleDownload,
    ExamplesState,
    example_download,
    read_stamp,
)

ORIGIN = "https://github.com/acme/repo"
FILES = {"demo.haywire": b'{"nodes": {}}', "assets/clip.bin": b"0123456789"}


def _library(tmp_path: Path, version: str = "1.2.0", origin: str = ORIGIN, files=FILES) -> Path:
    """A library module folder whose index lists *files* under examples/haybale-x/ in *origin*."""
    module = tmp_path / "lib" / "haybale_x"
    (module / "docs").mkdir(parents=True, exist_ok=True)
    index = {
        "schema": 1,
        "library": "haybale-x",
        "version": version,
        "source": {
            "origin": origin,
            "ref": f"v{version}",
            "path": "barn/haybale-x",
            "examples": "examples/haybale-x/",
        },
        "nodes": {},
        "examples": {},
        "files": [{"path": path, "size": len(body)} for path, body in sorted(files.items())],
    }
    (module / "docs" / "index.json").write_text(json.dumps(index))
    return module


def _served(version: str = "1.2.0", files=FILES) -> dict[str, bytes]:
    base = f"https://raw.githubusercontent.com/acme/repo/v{version}/examples/haybale-x/"
    return {base + path: body for path, body in files.items()}


def _fetch(served: dict[str, bytes]):
    def fetch(url: str) -> bytes:
        if url not in served:
            raise OSError(f"404 {url}")
        return served[url]

    return fetch


def _download(tmp_path: Path, version: str = "1.2.0", files=FILES) -> ExampleDownload:
    download = example_download(_library(tmp_path / version, version, files=files), tmp_path / "examples")
    assert download is not None
    return download


def test_a_download_puts_every_file_in_the_library_folder_of_the_examples_volume(tmp_path):
    download = _download(tmp_path)

    download.run(_fetch(_served()))

    folder = tmp_path / "examples" / "haybale-x"
    assert (folder / "assets" / "clip.bin").read_bytes() == FILES["assets/clip.bin"]
    assert (folder / "demo.haywire").read_bytes() == FILES["demo.haywire"]
    assert (folder / ".gitignore").is_file()
    assert download.state is ExamplesState.CURRENT
    assert not any(path.name.endswith(".part") for path in (tmp_path / "examples").iterdir())


def test_the_stamp_names_the_version_and_the_files_in_the_index_shape(tmp_path):
    download = _download(tmp_path)
    download.run(_fetch(_served()))

    stamp = read_stamp(download.folder)

    assert stamp is not None
    assert stamp.version == "1.2.0"
    assert stamp.source.ref == "v1.2.0"
    assert {file.path: file.size for file in stamp.files} == {"assets/clip.bin": 10, "demo.haywire": 13}


def test_the_download_reads_each_file_from_its_raw_url_at_the_release_tag(tmp_path):
    download = _download(tmp_path)

    assert set(download.urls) == set(_served())
    assert download.total_size == 23


def test_a_file_an_index_lists_under_outputs_is_not_downloaded(tmp_path):
    """An index written before #635 may list what a graph wrote; it was never committed."""
    download = _download(tmp_path, files={**FILES, "outputs/result.png": b"png"})

    assert {file.path for file in download.files} == set(FILES)


def test_a_host_without_a_provider_has_no_download(tmp_path):
    module = _library(tmp_path, origin="https://git.example.org/acme/repo")

    assert example_download(module, tmp_path / "examples") is None


def test_an_older_download_is_replaced_and_files_the_release_dropped_go(tmp_path):
    old_files = {**FILES, "gone.haywire": b"{}"}
    _download(tmp_path, "1.1.0", old_files).run(_fetch(_served("1.1.0", old_files)))
    folder = tmp_path / "examples" / "haybale-x"
    (folder / "mine.haywire").write_text("{}")
    download = _download(tmp_path, "1.2.0")
    assert download.state is ExamplesState.OLDER

    download.run(_fetch(_served("1.2.0")))

    assert not (folder / "gone.haywire").exists()
    assert (folder / "mine.haywire").exists(), "a file the user added is kept"
    assert read_stamp(folder).version == "1.2.0"  # type: ignore[union-attr]  # just written


@pytest.mark.parametrize(
    ("installed", "state"),
    [("1.1.0", ExamplesState.NEWER), ("1.2.0", ExamplesState.CURRENT), ("1.3.0", ExamplesState.OLDER)],
)
def test_the_state_compares_the_stamp_with_the_installed_version(tmp_path, installed, state):
    _download(tmp_path, "1.2.0").run(_fetch(_served("1.2.0")))

    assert _download(tmp_path, installed).state is state


def test_an_older_release_never_replaces_a_newer_download(tmp_path):
    _download(tmp_path, "1.2.0").run(_fetch(_served("1.2.0")))
    older = _download(tmp_path, "1.1.0")

    with pytest.raises(Refusal, match="1.2.0"):
        older.run(_fetch(_served("1.1.0")))

    assert read_stamp(older.folder).version == "1.2.0"  # type: ignore[union-attr]  # written above


def test_a_folder_without_a_stamp_is_the_authors_own_and_never_written_over(tmp_path):
    folder = tmp_path / "examples" / "haybale-x"
    folder.mkdir(parents=True)
    (folder / "demo.haywire").write_text("mine")
    download = _download(tmp_path)
    assert download.state is ExamplesState.OWN

    with pytest.raises(Refusal):
        download.run(_fetch(_served()))

    assert (folder / "demo.haywire").read_text() == "mine"
    assert not (folder / STAMP_FILE).exists()


def test_a_failing_url_leaves_the_old_download_as_it_was(tmp_path):
    _download(tmp_path, "1.1.0").run(_fetch(_served("1.1.0")))
    served = _served("1.2.0")
    served.pop(next(url for url in served if url.endswith("clip.bin")))

    with pytest.raises(Refusal, match="clip.bin"):
        _download(tmp_path, "1.2.0").run(_fetch(served))

    assert read_stamp(tmp_path / "examples" / "haybale-x").version == "1.1.0"  # type: ignore[union-attr]
    assert [path.name for path in (tmp_path / "examples").iterdir()] == ["haybale-x"]


def test_a_git_lfs_file_is_named_and_nothing_is_written(tmp_path):
    served = _served()
    lfs = next(url for url in served if url.endswith("clip.bin"))
    served[lfs] = b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 10\n"

    with pytest.raises(Refusal, match="clip.bin"):
        _download(tmp_path).run(_fetch(served))

    assert not (tmp_path / "examples" / "haybale-x").exists()
