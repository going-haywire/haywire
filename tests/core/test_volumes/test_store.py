from __future__ import annotations

import threading
from pathlib import Path

import pytest

from haywire.core.di import context
from haywire.core.volumes import (
    BUILT_IN_KEYS,
    EXAMPLES_KEY,
    PROJECT_KEY,
    VolumeEntry,
    VolumeStore,
    ensure_volume,
    user_volume_key,
)

pytestmark = pytest.mark.unit

MODELS = "haybale-models:volume:models"


def _keys(store):
    return [e.key for e in store.entries()]


def test_missing_file_lists_only_the_built_in_volumes(volume_store):
    assert _keys(volume_store) == [PROJECT_KEY, EXAMPLES_KEY]


def test_add_is_seen_by_a_fresh_store(tmp_path, volume_store):
    volume_store.add(MODELS, label="Models", description="Weights", location=tmp_path / "m")
    fresh = VolumeStore(volume_store.path)
    assert fresh.entry(MODELS) == VolumeEntry(MODELS, "Models", "Weights", tmp_path / "m")


def test_entries_sorted_by_label_after_project(tmp_path, volume_store):
    volume_store.add("user:volume:b", label="beta", description="", location=tmp_path)
    volume_store.add("user:volume:a", label="Alpha", description="", location=tmp_path)
    assert _keys(volume_store) == [*BUILT_IN_KEYS, "user:volume:a", "user:volume:b"]


def test_update_changes_only_the_given_fields(tmp_path, volume_store):
    volume_store.add(MODELS, label="Models", description="Weights", location=tmp_path / "m")
    volume_store.update(MODELS, label="My models")
    assert volume_store.entry(MODELS) == VolumeEntry(MODELS, "My models", "Weights", tmp_path / "m")
    volume_store.update(MODELS, location=tmp_path / "n", description="")
    assert volume_store.entry(MODELS) == VolumeEntry(MODELS, "My models", "", tmp_path / "n")


@pytest.mark.parametrize("key", BUILT_IN_KEYS)
@pytest.mark.parametrize("op", ["add", "update", "remove", "ensure"])
def test_a_built_in_volume_cannot_be_written(tmp_path, volume_store, op, key):
    kwargs = {"label": "P", "description": "", "location": tmp_path}
    calls = {
        "add": lambda: volume_store.add(key, **kwargs),
        "update": lambda: volume_store.update(key, label="P"),
        "remove": lambda: volume_store.remove(key),
        "ensure": lambda: volume_store.ensure(key, **kwargs),
    }
    with pytest.raises(ValueError, match=key):
        calls[op]()


@pytest.mark.parametrize("key", ["models", "Bad:volume:x", "lib:volumes:x", "lib:volume:X", "lib:volume:"])
def test_invalid_key_is_refused(tmp_path, volume_store, key):
    with pytest.raises(ValueError, match="key"):
        volume_store.add(key, label="x", description="", location=tmp_path)


def test_relative_location_is_refused(volume_store):
    with pytest.raises(ValueError, match="absolute"):
        volume_store.add(MODELS, label="M", description="", location=Path("rel"))
    volume_store.add(MODELS, label="M", description="", location=Path("/abs"))
    with pytest.raises(ValueError, match="absolute"):
        volume_store.update(MODELS, location=Path("rel"))


def test_duplicate_add_and_unknown_update_are_refused(tmp_path, volume_store):
    volume_store.add(MODELS, label="M", description="", location=tmp_path)
    with pytest.raises(ValueError, match="exists"):
        volume_store.add(MODELS, label="M", description="", location=tmp_path)
    with pytest.raises(ValueError, match="user:volume:nope"):
        volume_store.update("user:volume:nope", label="x")


def test_remove_reports_whether_it_existed(tmp_path, volume_store):
    key = user_volume_key("scans")
    volume_store.add(key, label="S", description="", location=tmp_path)
    assert volume_store.remove(key) is True
    assert volume_store.remove(key) is False


def test_a_library_volume_cannot_be_removed(tmp_path, volume_store):
    volume_store.ensure(MODELS, label="M", description="", location=tmp_path)
    with pytest.raises(ValueError, match="reset"):
        volume_store.remove(MODELS)
    assert volume_store.entry(MODELS) is not None


def test_ensure_adds_once_and_never_overwrites(tmp_path, volume_store):
    assert volume_store.ensure(MODELS, label="Models", description="", location=tmp_path / "m") is True
    volume_store.update(MODELS, location=tmp_path / "elsewhere", label="Mine")
    assert volume_store.ensure(MODELS, label="Models", description="", location=tmp_path / "m") is False
    assert volume_store.entry(MODELS) == VolumeEntry(
        MODELS, "Mine", "", tmp_path / "elsewhere", tmp_path / "m"
    )


def test_ensure_records_the_suggestion_on_an_existing_volume(tmp_path, volume_store):
    volume_store.path.write_text(f'[volumes."{MODELS}"]\nlabel = "Mine"\nlocation = "{tmp_path / "x"}"\n')
    assert volume_store.ensure(MODELS, label="Models", description="", location=tmp_path / "m") is False
    assert VolumeStore(volume_store.path).entry(MODELS) == VolumeEntry(
        MODELS, "Mine", "", tmp_path / "x", tmp_path / "m"
    )
    stamp = volume_store.path.stat().st_mtime_ns
    volume_store.ensure(MODELS, label="Models", description="", location=tmp_path / "m")
    assert volume_store.path.stat().st_mtime_ns == stamp  # nothing changed, nothing written


def test_reset_writes_the_suggestion_back(tmp_path, volume_store):
    ensure_volume(MODELS, label="Models", description="", location=tmp_path / "m")
    volume_store.update(MODELS, location=tmp_path / "elsewhere", label="Mine")
    assert volume_store.reset(MODELS) == tmp_path / "m"
    assert VolumeStore(volume_store.path).entry(MODELS) == VolumeEntry(
        MODELS, "Mine", "", tmp_path / "m", tmp_path / "m"
    )


def test_reset_is_refused_without_a_suggestion(tmp_path, volume_store):
    volume_store.add(MODELS, label="M", description="", location=tmp_path)
    with pytest.raises(ValueError, match=MODELS):
        volume_store.reset(MODELS)
    key = user_volume_key("scans")
    volume_store.add(key, label="S", description="", location=tmp_path)
    with pytest.raises(ValueError, match=key):
        volume_store.reset(key)
    with pytest.raises(ValueError, match="lib:volume:nope"):
        volume_store.reset("lib:volume:nope")
    with pytest.raises(ValueError, match="project"):
        volume_store.reset(PROJECT_KEY)


def test_a_relative_suggestion_is_ignored(tmp_path, volume_store, caplog):
    volume_store.path.write_text(f'[volumes."{MODELS}"]\nlocation = "{tmp_path}"\nsuggested = "rel"\n')
    assert volume_store.entry(MODELS) == VolumeEntry(MODELS, "models", "", tmp_path)


def test_ensure_never_creates_the_folder(tmp_path, volume_store):
    volume_store.ensure(MODELS, label="M", description="", location=tmp_path / "later")
    assert not (tmp_path / "later").exists()


def test_project_follows_the_workspace_root(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path / "a")
    assert volume_store.entry(PROJECT_KEY).location == tmp_path / "a"
    context.set_workspace_root(tmp_path / "b")
    assert volume_store.entry(PROJECT_KEY).location == tmp_path / "b"
    context._workspace_root = None
    assert volume_store.entry(PROJECT_KEY).location is None


def test_hand_written_project_entry_is_ignored(tmp_path, volume_store, workspace_root_restore):
    context.set_workspace_root(tmp_path)
    volume_store.path.write_text(f'[volumes."{PROJECT_KEY}"]\nlabel = "x"\nlocation = "/x"\n')
    assert volume_store.entry(PROJECT_KEY).location == tmp_path


def test_legacy_entries_read_as_user_volumes_and_survive_a_write(tmp_path, volume_store):
    volume_store.path.write_text('[volumes]\nassets = "/x/assets"\n')
    key = user_volume_key("assets")
    assert volume_store.entry(key) == VolumeEntry(key, "assets", "", Path("/x/assets"))
    volume_store.add(MODELS, label="M", description="", location=tmp_path)
    fresh = VolumeStore(volume_store.path)
    assert fresh.entry(key) == VolumeEntry(key, "assets", "", Path("/x/assets"))
    assert fresh.entry(MODELS) is not None
    assert "assets = " not in volume_store.path.read_text()


def test_bad_entries_are_skipped_with_a_warning(volume_store, caplog):
    volume_store.path.write_text(
        '[volumes]\nBad = "/x"\nrel = "x"\nok = "/y"\n'
        '[volumes."lib:volume:noloc"]\nlabel = "n"\n'
        '[volumes."not-a-key"]\nlocation = "/z"\n'
    )
    assert _keys(volume_store) == [*BUILT_IN_KEYS, user_volume_key("ok")]
    assert len(caplog.records) == 4


def test_unreadable_file_lists_only_the_built_in_volumes_and_refuses_writes(tmp_path, volume_store, caplog):
    volume_store.path.write_text("this is [not toml")
    assert _keys(volume_store) == [*BUILT_IN_KEYS]
    assert "unreadable" in caplog.text
    with pytest.raises(ValueError, match="unreadable"):
        volume_store.add(MODELS, label="M", description="", location=tmp_path)
    assert volume_store.path.read_text() == "this is [not toml"


def test_a_write_keeps_comments_skipped_entries_and_other_tables(tmp_path, volume_store):
    volume_store.path.write_text(
        "# my notes\n"
        '[volumes]\narchive = "/x/archive"\nbad = "~/rel"\n'
        '[volumes."lib:volume:keep"]\nlabel = "Keep"\nlocation = "/k"\nextra = 1\n'
        "[other]\nk = 1\n"
    )
    assert ensure_volume(MODELS, label="M", description="", location=tmp_path) is True
    text = volume_store.path.read_text()
    assert "# my notes" in text
    assert 'bad = "~/rel"' in text
    assert "extra = 1" in text
    assert "[other]" in text
    fresh = VolumeStore(volume_store.path)
    archive, keep = fresh.entry(user_volume_key("archive")), fresh.entry("lib:volume:keep")
    assert archive is not None
    assert archive.location == Path("/x/archive")
    assert keep is not None
    assert keep.label == "Keep"
    assert fresh.entry(MODELS) is not None


def test_removing_a_legacy_entry_deletes_its_line(volume_store):
    volume_store.path.write_text('[volumes]\narchive = "/x/archive"\nbad = "~/rel"\n')
    assert volume_store.remove(user_volume_key("archive")) is True
    text = volume_store.path.read_text()
    assert "archive" not in text
    assert 'bad = "~/rel"' in text


def test_ensure_logs_an_os_error_instead_of_raising(tmp_path, volume_store, caplog, monkeypatch):
    def boom(*_a, **_k):
        raise PermissionError("read-only home")

    monkeypatch.setattr(VolumeStore, "_replace_file", boom)
    assert ensure_volume(MODELS, label="M", description="", location=tmp_path) is False
    assert "read-only home" in caplog.text


def test_ensure_on_an_unreadable_file_logs_and_adds_nothing(tmp_path, volume_store, caplog):
    volume_store.path.write_text("this is [not toml")
    assert ensure_volume(MODELS, label="M", description="", location=tmp_path) is False
    assert volume_store.path.read_text() == "this is [not toml"


def test_label_defaults_to_the_name_part(tmp_path, volume_store):
    volume_store.path.write_text(f'[volumes."{MODELS}"]\nlocation = "{tmp_path}"\n')
    assert volume_store.entry(MODELS).label == "models"


def test_on_disk_edit_is_picked_up(tmp_path, volume_store):
    import os

    volume_store.add(MODELS, label="M", description="", location=tmp_path / "a")
    assert volume_store.entry(MODELS).location == tmp_path / "a"
    volume_store.path.write_text(f'[volumes."{MODELS}"]\nlocation = "{tmp_path / "bb"}"\n')
    os.utime(volume_store.path, ns=(1, 1))
    assert volume_store.entry(MODELS).location == tmp_path / "bb"


def test_concurrent_ensure_loses_nothing(tmp_path, volume_store):
    keys = [f"lib{i}:volume:v" for i in range(8)]
    barrier = threading.Barrier(len(keys))

    def worker(key):
        store = VolumeStore(volume_store.path)
        barrier.wait()
        store.ensure(key, label=key, description="", location=tmp_path)

    threads = [threading.Thread(target=worker, args=(k,)) for k in keys]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    fresh = VolumeStore(volume_store.path)
    assert sorted(_keys(fresh)[len(BUILT_IN_KEYS) :]) == sorted(keys)


def test_write_leaves_no_temp_file(tmp_path, volume_store):
    volume_store.add(MODELS, label="M", description="", location=tmp_path)
    assert sorted(p.name for p in volume_store.path.parent.iterdir() if p.name.startswith("volumes")) == [
        "volumes.toml"
    ]


def test_user_volume_key():
    assert user_volume_key("scans") == "user:volume:scans"
    with pytest.raises(ValueError, match="Bad Name"):
        user_volume_key("Bad Name")


# -- listeners: the store calls them after each write that changed the file


def _counting(store: VolumeStore) -> list[int]:
    calls: list[int] = []
    store.add_listener(lambda: calls.append(1))
    return calls


def test_every_write_that_changes_the_file_calls_the_listeners(tmp_path, volume_store):
    calls = _counting(volume_store)
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path / "s")
    volume_store.update("user:volume:scans", label="Scanner")
    volume_store.remove("user:volume:scans")
    ensure_volume(MODELS, label="Models", description="", location=tmp_path / "m")
    volume_store.update(MODELS, location=tmp_path / "elsewhere")
    volume_store.reset(MODELS)
    assert len(calls) == 6


def test_a_write_that_changes_nothing_calls_no_listener(tmp_path, volume_store):
    ensure_volume(MODELS, label="Models", description="", location=tmp_path / "m")
    calls = _counting(volume_store)
    ensure_volume(MODELS, label="Models", description="", location=tmp_path / "m")
    volume_store.reset(MODELS)  # already at its suggested location
    assert volume_store.remove("user:volume:none") is False
    assert calls == []


def test_a_refused_write_calls_no_listener(tmp_path, volume_store):
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    calls = _counting(volume_store)
    # CS-V6: the message carries no fact to match.
    with pytest.raises(ValueError):  # noqa: PT011
        volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    assert calls == []


def test_a_raising_listener_does_not_stop_the_others_or_the_write(tmp_path, volume_store):
    def broken() -> None:
        raise RuntimeError("boom")

    volume_store.add_listener(broken)
    calls = _counting(volume_store)
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    assert calls == [1]
    assert VolumeStore(volume_store.path).entry("user:volume:scans") is not None


def test_a_removed_listener_is_not_called_and_adding_twice_calls_once(tmp_path, volume_store):
    calls: list[int] = []

    def listener() -> None:
        calls.append(1)

    volume_store.add_listener(listener)
    volume_store.add_listener(listener)
    volume_store.add("user:volume:a", label="A", description="", location=tmp_path)
    volume_store.remove_listener(listener)
    volume_store.remove_listener(listener)  # no-op
    volume_store.add("user:volume:b", label="B", description="", location=tmp_path)
    assert calls == [1]


def test_listeners_run_after_the_lock_is_released(tmp_path, volume_store):
    seen: list[str] = []
    # A listener that reads the store would deadlock if it ran under the file's lock.
    volume_store.add_listener(lambda: seen.extend(e.key for e in volume_store.entries()))
    volume_store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    assert "user:volume:scans" in seen
