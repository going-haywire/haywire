"""Tests for the Hugging Face bridge (no network)."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

import huggingface_hub
import pytest

from haybale_models import hf
from haybale_models.hf import parse_hf
from tests.models.conftest import make_hf_snapshot


def test_parse_too_few_segments() -> None:
    with pytest.raises(ValueError, match="org/repo/path"):
        parse_hf("hf://org/repo")
    with pytest.raises(ValueError, match="not an hf"):
        parse_hf("https://x/y/z")


def test_list_cache_flattens_real_layout(tmp_path: Path) -> None:
    repo = tmp_path / "models--org--repo"
    (repo / "blobs").mkdir(parents=True)
    (repo / "refs").mkdir()
    snap = repo / "snapshots" / "abc123" / "sub"
    snap.mkdir(parents=True)
    blob = repo / "blobs" / "deadbeef"
    blob.write_bytes(b"12345")
    (snap / "m.bin").symlink_to(blob)
    (repo / "refs" / "main").write_text("abc123")
    rows = hf.list_cache(tmp_path)
    assert len(rows) == 1
    r = rows[0]
    assert (r.repo_id, r.revision, r.path_in_repo, r.size) == ("org/repo", "abc123", "sub/m.bin", 5)
    assert r.blob_path.name == "deadbeef"


C = "a" * 40


def test_parse_hf_repo_needs_a_commit() -> None:
    assert hf.parse_hf_repo(f"hf://o/r@{C}") == hf.HfRepoUri("o/r", C)
    with pytest.raises(ValueError, match="needs a commit"):
        hf.parse_hf_repo("hf://o/r@main")
    with pytest.raises(ValueError, match="needs a commit"):
        hf.parse_hf_repo(f"hf://o/r@{'A' * 40}")
    with pytest.raises(ValueError, match="needs a commit"):
        hf.parse_hf_repo("hf://o/r@")
    with pytest.raises(ValueError, match="whole-repo"):
        hf.parse_hf_repo("hf://o/r/w.bin@v1")


def test_snapshot_path_finds_a_complete_snapshot(tmp_path: Path) -> None:
    snap = make_hf_snapshot(tmp_path, "o/r", C, {"a.bin": b"1", "sub/b.bin": b"2"}, ["a.bin", "sub/b.bin"])
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ()) == snap


def test_snapshot_path_refuses_an_incomplete_snapshot(tmp_path: Path) -> None:
    make_hf_snapshot(tmp_path, "o/r", C, {"a.bin": b"1"}, ["a.bin", "b.bin"])
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ()) is None


def test_snapshot_path_honours_include(tmp_path: Path) -> None:
    snap = make_hf_snapshot(tmp_path, "o/r", C, {"a.safetensors": b"1"}, ["a.safetensors", "b.bin"])
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ("*.safetensors",)) == snap
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ()) is None


def test_snapshot_path_without_listing_is_missing(tmp_path: Path) -> None:
    make_hf_snapshot(tmp_path, "o/r", C, {"a.safetensors": b"1"}, None)
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ()) is None
    assert hf.snapshot_path(f"hf://o/r@{C}", tmp_path, ("*.safetensors",)) is None


def test_progress_hook_never_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # The hook may run inside hf_xet's download thread, where a raised exception is only printed.
    cancel = threading.Event()
    updated: list[int] = []

    def fake(repo_id: str, **kw: Any) -> str:
        cancel.set()
        kw["tqdm_class"](name="huggingface_hub.snapshot_download", total=10, disable=True).update(4)
        updated.append(4)
        return str(tmp_path)

    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake)
    with pytest.raises(hf.DownloadCancelled):
        hf.download_snapshot(f"hf://o/r@{C}", tmp_path, (), None, lambda d, t: None, cancel)
    assert updated == [4]


D = "d" * 40


def test_hf_remove_deletes_link_and_blob(tmp_path: Path) -> None:
    snap = make_hf_snapshot(tmp_path, "o/r", C, {"a.bin": b"weights", "b.json": b"{}"}, None, linked=True)
    blob = (snap / "a.bin").resolve()
    hf.remove_cached_file(snap / "a.bin", tmp_path)
    assert not (snap / "a.bin").is_symlink()
    assert not (snap / "a.bin").exists()
    assert not blob.exists()
    assert (snap / "b.json").read_bytes() == b"{}"


def test_hf_remove_keeps_a_blob_another_snapshot_links_to(tmp_path: Path) -> None:
    first = make_hf_snapshot(tmp_path, "o/r", C, {"a.bin": b"shared"}, None, linked=True)
    second = make_hf_snapshot(tmp_path, "o/r", D, {"a.bin": b"shared"}, None, linked=True)
    hf.remove_cached_file(first / "a.bin", tmp_path)
    assert not (first / "a.bin").exists()
    assert (second / "a.bin").read_bytes() == b"shared"


def test_hf_remove_refuses_a_path_outside_the_snapshots(tmp_path: Path) -> None:
    snap = make_hf_snapshot(tmp_path, "o/r", C, {"a.bin": b"w"}, None, linked=True)
    blob = (snap / "a.bin").resolve()
    outside = tmp_path.parent / f"{tmp_path.name}-outside.bin"
    outside.write_bytes(b"x")
    for path in (outside, blob):
        with pytest.raises(ValueError, match="not a file of a cached snapshot"):
            hf.remove_cached_file(path, tmp_path)
    assert outside.exists()
    assert blob.exists()


SHARED_DATA = b"shared-weights"
SHARED_COMMIT = "a" * 40


def _store_files(root: Path) -> list[Path]:
    payloads = (p for p in (root / "blobs").rglob("*") if p.is_file())
    return [p for p in payloads if len(p.name) == 64]


def test_remove_keeps_a_shared_file_another_repo_links_to(tmp_path: Path) -> None:
    snap = make_hf_snapshot(
        tmp_path, "org/repo", SHARED_COMMIT, {"a.bin": SHARED_DATA}, None, linked=True, shared=True
    )
    other = make_hf_snapshot(
        tmp_path, "org/other", SHARED_COMMIT, {"a.bin": SHARED_DATA}, None, linked=True, shared=True
    )
    hf.remove_cached_file(snap / "a.bin", tmp_path)
    assert (other / "a.bin").read_bytes() == SHARED_DATA
    assert _store_files(tmp_path)


def test_remove_keeps_a_link_another_snapshot_of_the_repo_uses(tmp_path: Path) -> None:
    snap = make_hf_snapshot(
        tmp_path, "org/repo", SHARED_COMMIT, {"a.bin": SHARED_DATA}, None, linked=True, shared=True
    )
    second = tmp_path / "models--org--repo" / "snapshots" / ("b" * 40)
    second.mkdir()
    (second / "a.bin").symlink_to(os.readlink(snap / "a.bin"))
    hf.remove_cached_file(snap / "a.bin", tmp_path)
    assert (second / "a.bin").read_bytes() == SHARED_DATA
