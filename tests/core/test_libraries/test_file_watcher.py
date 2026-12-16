"""Tests for LibraryFileHandler — the component that translates OS filesystem
events (via watchdog) into debounced FileChangeEvents dispatched to registries.

Covers:
  - Basic file operations: creation, modification, deletion
  - Atomic writes (tmp → .py rename): should emit MODIFIED, not CREATED
  - Spurious DELETE suppression after atomic writes
  - True renames (foo.py → bar.py): should emit DELETED + CREATED
  - Debounce coalescing: rapid events collapse into the latest one
  - Rewrite in place (unlink, then create, as git does): should emit MODIFIED
  - Non-.py files are routed like any other and rejected by the registry
  - Directory events are ignored
  - Multiple registry routing
  - Race condition: CREATE arriving before MOVE during atomic write
  - Known-files tracking: pre-existing files seeded on folder registration
"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
from watchdog.events import (
    DirCreatedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
)

from haywire.core.library import file_watcher
from haywire.core.library.file_watcher import LibraryFileHandler
from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.base import (
    BaseRegistry,
    FileChangeEvent,
    FileEventType,
    HotReloadRegistry,
)
from tests.wait import wait_until

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_identity(label: str = "TestLib", folder: str = "/tmp/fake") -> LibraryIdentity:
    return LibraryIdentity(
        label=label,
        version="0.1",
        folder_path=folder,
        module_name="test_module",
        name="test_lib",
    )


class RecordingRegistry(HotReloadRegistry):
    """A minimal registry that just records dispatched events."""

    def __init__(self):
        self.events: list[FileChangeEvent] = []
        self._event = threading.Event()

    def event_dispatcher(self, event: FileChangeEvent):
        self.events.append(event)
        self._event.set()

    def wait_for_event(self, timeout: float = 10.0) -> bool:
        """Wait until at least one event arrives. Returns True if event received."""
        return self._event.wait(timeout)

    def wait_for_n_events(self, n: int, timeout: float = 10.0) -> bool:
        """Wait until n events have arrived."""
        return wait_until(lambda: len(self.events) >= n, timeout_s=timeout)

    def clear(self):
        self.events.clear()
        self._event.clear()


class _RejectingRegistry(BaseRegistry):
    """A real BaseRegistry: it takes the genuine event_dispatcher path, so the
    non-.py rejection under test is the shipped one, not a stand-in.
    """

    def __init__(self):
        super().__init__()
        self.events: list[FileChangeEvent] = []
        self.changed: list[str] = []
        self.created: list[str] = []
        self.deleted: list[str] = []

    def _class_filter(self, cls) -> bool:  # pragma: no cover - never reached here
        return False

    def _register_class(self, cls, library_identity=None):  # pragma: no cover
        return None

    def _unregister_class(self, registry_key):  # pragma: no cover
        return None

    def event_dispatcher(self, event: FileChangeEvent):
        self.events.append(event)
        return super().event_dispatcher(event)

    def _on_change(self, module_name, library_identity, event=None):
        self.changed.append(module_name)

    def _on_creation(self, module_name, library_identity, event=None):
        self.created.append(module_name)

    def _on_delete(self, module_name, library_identity):
        self.deleted.append(module_name)

    def wait_for_n_events(self, n: int, timeout: float = 10.0) -> bool:
        return wait_until(lambda: len(self.events) >= n, timeout_s=timeout)


class _ManualTimer:
    """A ``threading.Timer`` stand-in that fires only when the test says so."""

    def __init__(self, timers: _ManualTimers, interval: float, function, args=None):
        self.interval = interval
        self.function = function
        self.args = args or []
        self.cancelled = False
        self.fired = False
        timers.started.append(self)

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        self.cancelled = True


class _ManualTimers:
    """The debounce timers a handler started, fired by hand: what a debounce window coalesces
    no longer depends on how fast this thread issues its events.
    """

    def __init__(self):
        self.started: list[_ManualTimer] = []

    def make(self, interval: float, function, args=None) -> _ManualTimer:
        return _ManualTimer(self, interval, function, args)

    def pending(self) -> list[_ManualTimer]:
        return [t for t in self.started if not t.cancelled and not t.fired]

    def fire(self) -> None:
        """Let every debounce window still open run out, on this thread."""
        for timer in self.pending():
            timer.fired = True
            timer.function(*timer.args)


@pytest.fixture
def timers(monkeypatch) -> _ManualTimers:
    """Replace the handler's debounce timers with ones the test fires itself."""
    manual = _ManualTimers()
    monkeypatch.setattr(file_watcher, "threading", SimpleNamespace(Timer=manual.make, Lock=threading.Lock))
    return manual


@pytest.fixture
def tmp_lib(tmp_path):
    """Create a temp directory with a pre-existing .py file to simulate a library folder."""
    lib_dir = tmp_path / "lib"
    lib_dir.mkdir()
    (lib_dir / "existing.py").write_text("# existing module\n")
    return lib_dir


@pytest.fixture
def handler():
    h = LibraryFileHandler()
    yield h
    h.cleanup()


@pytest.fixture
def identity(tmp_lib):
    return _make_identity(folder=str(tmp_lib))


@pytest.fixture
def registry():
    return RecordingRegistry()


@pytest.fixture
def wired_handler(handler, identity, registry):
    """Handler with a single folder mapping, using a very short debounce."""
    handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.05)
    return handler


# ---------------------------------------------------------------------------
# Basic operations
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestBasicFileOperations:
    """Test that standard filesystem events produce the correct FileEventType."""

    def test_file_created(self, wired_handler, identity, registry):
        """A new .py file should dispatch CREATED."""
        path = f"{identity.folder_path}/new_module.py"
        wired_handler.on_created(FileCreatedEvent(path))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.CREATED
        assert registry.events[0].file_path == path

    def test_file_modified(self, wired_handler, identity, registry):
        """A modified .py file should dispatch MODIFIED."""
        path = f"{identity.folder_path}/existing.py"
        wired_handler.on_modified(FileModifiedEvent(path))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED

    def test_file_deleted(self, wired_handler, identity, registry):
        """A deleted .py file should dispatch DELETED."""
        path = f"{identity.folder_path}/old_module.py"
        wired_handler.on_deleted(FileDeletedEvent(path))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.DELETED


# ---------------------------------------------------------------------------
# Filtering
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestFiltering:
    """Verify that directories are ignored and non-.py files are rejected
    downstream rather than filtered here.
    """

    def test_non_python_file_is_routed_and_rejected_downstream(self, handler, identity):
        """The handler is a router: it offers every file to the registries that
        claimed the folder, and the registry decides only modules matter.

        Asserted against a real BaseRegistry.event_dispatcher rather than a
        mock, because the seam between the two IS the behaviour under test.
        """
        registry = _RejectingRegistry()
        handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.05)
        base = identity.folder_path

        handler.on_created(FileCreatedEvent(f"{base}/readme.md"))
        handler.on_modified(FileModifiedEvent(f"{base}/data.json"))
        handler.on_deleted(FileDeletedEvent(f"{base}/style.css"))

        assert registry.wait_for_n_events(3), "every file must reach the registry"
        assert registry.changed == [], "and none of them may reload a module"
        assert registry.created == []
        assert registry.deleted == []

    def test_directory_events_ignored(self, timers, wired_handler, identity, registry):
        """Directory events should be silently dropped."""
        wired_handler.on_created(DirCreatedEvent(f"{identity.folder_path}/subdir"))
        assert timers.started == [], "a dropped event schedules no dispatch"
        assert len(registry.events) == 0

    def test_file_outside_watched_folder_ignored(self, timers, handler, registry, identity):
        """Events for files outside all watched folders should be dropped."""
        handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.05)
        handler.on_created(FileCreatedEvent("/completely/other/path/module.py"))
        assert timers.started == [], "a dropped event schedules no dispatch"
        assert len(registry.events) == 0

    @pytest.mark.parametrize("watched_as", ["folder mapping", "root fallback"])
    def test_a_file_in_a_sibling_folder_is_not_routed(self, timers, handler, registry, tmp_path, watched_as):
        """#531: ``nodes2/`` beside a watched ``nodes/`` is outside it, though its path starts with it."""
        watched = tmp_path / "nodes"
        sibling = tmp_path / "nodes2"
        watched.mkdir()
        sibling.mkdir()
        identity = _make_identity(folder=str(watched))
        if watched_as == "folder mapping":
            handler.add_folder_mapping(str(watched), identity, registry, debounce_delay=0.05)
        else:
            handler.add_root_fallback(str(watched), identity, [registry], debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(str(sibling / "module.py")))
        handler.on_modified(FileModifiedEvent(str(watched / "module.py")))
        timers.fire()

        assert [e.file_path for e in registry.events] == [str(watched / "module.py")]


# ---------------------------------------------------------------------------
# Atomic writes (tmp → .py)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestAtomicWrites:
    """Editors and tools often write atomically: write to a temp file, then
    rename it over the target.  The watcher should treat this as MODIFIED.
    """

    def test_atomic_write_emits_modified(self, wired_handler, identity, registry):
        """A move from a .tmp file to a .py file should dispatch MODIFIED."""
        base = identity.folder_path
        wired_handler.on_moved(FileMovedEvent(f"{base}/module.py.tmp.12345", f"{base}/module.py"))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED
        assert registry.events[0].file_path == f"{base}/module.py"

    def test_atomic_write_of_a_non_python_file_emits_modified(self, wired_handler, identity, registry):
        """Nothing about the atomic-write shape is Python-specific — an editor
        saves haybale.toml the same way it saves a module.
        """
        base = identity.folder_path
        wired_handler.on_moved(FileMovedEvent(f"{base}/haybale.toml.tmp.12345", f"{base}/haybale.toml"))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED
        assert registry.events[0].file_path == f"{base}/haybale.toml"

    def test_atomic_write_suppresses_spurious_delete(self, timers, wired_handler, identity, registry):
        """After an atomic write (MOVE), the OS may deliver a spurious DELETE
        for the destination file.  The watcher should suppress it.
        """
        base = identity.folder_path
        wired_handler.on_moved(FileMovedEvent(f"{base}/module.py.tmp.12345", f"{base}/module.py"))
        timers.fire()
        assert len(registry.events) == 1
        registry.clear()

        # Spurious DELETE arrives shortly after
        wired_handler.on_deleted(FileDeletedEvent(f"{base}/module.py"))
        assert timers.pending() == [], "DELETE after atomic write should be suppressed"
        timers.fire()
        assert len(registry.events) == 0

    def test_delete_suppression_expires(self, wired_handler, identity, registry):
        """The DELETE suppression window should expire, so a real DELETE
        much later is not suppressed.
        """
        path = f"{identity.folder_path}/module.py"
        # Manually set a very short suppression window for testing
        with wired_handler._lock:
            wired_handler._atomic_write_suppress[path] = time.time() - 1.0  # already expired

        wired_handler.on_deleted(FileDeletedEvent(path))
        assert registry.wait_for_event()
        assert registry.events[0].event_type == FileEventType.DELETED


# ---------------------------------------------------------------------------
# True renames
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestTrueRenames:
    """Renaming a tracked file should emit DELETED + CREATED."""

    def test_rename_emits_deleted_and_created(self, wired_handler, identity, registry):
        """existing.py → bar.py should produce DELETED(existing) then CREATED(bar).

        The source is a file the handler knows about — seeded from disk — which
        is what distinguishes a rename from an editor's atomic write.
        """
        base = identity.folder_path
        assert f"{base}/existing.py" in wired_handler._known_files

        wired_handler.on_moved(FileMovedEvent(f"{base}/existing.py", f"{base}/bar.py"))
        assert registry.wait_for_n_events(2)
        types = [(e.file_path, e.event_type) for e in registry.events]
        assert (f"{base}/existing.py", FileEventType.DELETED) in types
        assert (f"{base}/bar.py", FileEventType.CREATED) in types

    def test_moving_an_untracked_file_is_an_atomic_write(self, timers, wired_handler, identity, registry):
        """A source nobody ever saw is a scratch file, whatever it is named."""
        base = identity.folder_path
        assert f"{base}/foo.py" not in wired_handler._known_files

        wired_handler.on_moved(FileMovedEvent(f"{base}/foo.py", f"{base}/bar.py"))
        timers.fire()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED
        assert registry.events[0].file_path == f"{base}/bar.py"

    def test_atomic_write_from_a_tracked_temp_file_in_the_watched_folder(
        self, timers, wired_handler, identity, registry
    ):
        """A temp file written *inside* the watched folder is still an atomic write.

        The temp file gets into ``_known_files`` through its own CREATE, so
        source-tracking alone reads the rename as a true rename and emits a
        DELETED the destination never recovers from. Landing on a file that
        already exists is what makes it a write rather than a rename.
        """
        base = identity.folder_path
        # The temp file is inside the watched folder, so it lands in
        # _known_files via its own CREATE — the condition that used to make the
        # following move look like a rename. Let that event drain first.
        wired_handler.on_created(FileCreatedEvent(f"{base}/existing.py.tmp"))
        timers.fire()
        assert len(registry.events) == 1
        registry.clear()

        wired_handler.on_moved(FileMovedEvent(f"{base}/existing.py.tmp", f"{base}/existing.py"))
        timers.fire()

        assert [e.event_type for e in registry.events] == [FileEventType.MODIFIED]
        assert registry.events[0].file_path == f"{base}/existing.py"
        # The promoted temp path must not linger, or the next save reuses it.
        assert f"{base}/existing.py.tmp" not in wired_handler._known_files

    def test_spurious_delete_after_tracked_temp_atomic_write_is_suppressed(
        self, timers, wired_handler, identity, registry
    ):
        """The suppression window must arm on this path too.

        macOS/kqueue delivers a DELETE for the destination after the move; when
        it lands last, debounce keeps only that DELETE and the module is
        unregistered by a save that never removed anything.
        """
        base = identity.folder_path
        wired_handler.on_created(FileCreatedEvent(f"{base}/existing.py.tmp"))
        wired_handler.on_moved(FileMovedEvent(f"{base}/existing.py.tmp", f"{base}/existing.py"))
        timers.fire()
        assert len(registry.events) == 2
        registry.clear()

        wired_handler.on_deleted(FileDeletedEvent(f"{base}/existing.py"))
        assert timers.pending() == []
        timers.fire()
        assert registry.events == []


# ---------------------------------------------------------------------------
# Debounce coalescing
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestDebounceCoalescing:
    """Rapid events for the same file should be coalesced by the debounce timer.

    "Rapid" means within one debounce window; the windows are closed by hand
    (``timers.fire()``), so a slow test thread cannot split them.
    """

    def test_rapid_modifications_coalesce(self, timers, wired_handler, identity, registry):
        """Multiple rapid MODIFIEDs should produce only one dispatched event."""
        path = f"{identity.folder_path}/module.py"
        for _ in range(5):
            wired_handler.on_modified(FileModifiedEvent(path))
        assert [t.interval for t in timers.pending()] == [0.05]
        timers.fire()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED

    def test_create_then_modify_coalesces_to_latest(self, timers, wired_handler, identity, registry):
        """A CREATE followed quickly by MODIFIED should coalesce to MODIFIED."""
        path = f"{identity.folder_path}/module.py"
        wired_handler.on_created(FileCreatedEvent(path))
        wired_handler.on_modified(FileModifiedEvent(path))
        timers.fire()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED

    def test_modify_then_delete_coalesces_to_deleted(self, timers, wired_handler, identity, registry):
        """A MODIFIED followed quickly by DELETED should coalesce to DELETED."""
        path = f"{identity.folder_path}/module.py"
        wired_handler.on_modified(FileModifiedEvent(path))
        wired_handler.on_deleted(FileDeletedEvent(path))
        timers.fire()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.DELETED


# ---------------------------------------------------------------------------
# Rewrite in place (unlink, then create)
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestRewriteInPlace:
    """Git writes a file it changes by unlinking it and creating it again (#333)."""

    def test_delete_then_create_in_one_window_is_modified(self, timers, wired_handler, identity, registry):
        """Read as CREATED, a loaded module was registered again and refused as a duplicate."""
        path = f"{identity.folder_path}/existing.py"
        wired_handler.on_deleted(FileDeletedEvent(path))
        wired_handler.on_created(FileCreatedEvent(path))
        timers.fire()
        assert [(e.file_path, e.event_type) for e in registry.events] == [(path, FileEventType.MODIFIED)]

    def test_delete_then_create_in_separate_windows_stays_both(
        self, timers, wired_handler, identity, registry
    ):
        path = f"{identity.folder_path}/existing.py"
        wired_handler.on_deleted(FileDeletedEvent(path))
        timers.fire()
        wired_handler.on_created(FileCreatedEvent(path))
        timers.fire()
        assert [e.event_type for e in registry.events] == [FileEventType.DELETED, FileEventType.CREATED]

    def test_a_new_file_beside_a_pending_delete_stays_created(
        self, timers, wired_handler, identity, registry
    ):
        base = identity.folder_path
        wired_handler.on_deleted(FileDeletedEvent(f"{base}/existing.py"))
        wired_handler.on_created(FileCreatedEvent(f"{base}/new_module.py"))
        timers.fire()
        assert [(e.file_path, e.event_type) for e in registry.events] == [
            (f"{base}/existing.py", FileEventType.DELETED),
            (f"{base}/new_module.py", FileEventType.CREATED),
        ]


# ---------------------------------------------------------------------------
# Multiple registries
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestMultipleRegistries:
    """Events should be routed to all registries whose folder matches."""

    def test_event_routed_to_multiple_registries(self, handler, tmp_lib):
        """Two registries watching the same folder should both receive the event."""
        sub_dir = tmp_lib / "sub"
        sub_dir.mkdir()
        (sub_dir / "module.py").write_text("# sub module\n")

        identity = _make_identity(folder=str(tmp_lib))
        reg_a = RecordingRegistry()
        reg_b = RecordingRegistry()
        handler.add_folder_mapping(str(tmp_lib), identity, reg_a, debounce_delay=0.05)
        handler.add_folder_mapping(str(sub_dir), identity, reg_b, debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(f"{sub_dir}/module.py"))
        assert reg_a.wait_for_event()
        assert reg_b.wait_for_event()
        assert len(reg_a.events) == 1
        assert len(reg_b.events) == 1

    def test_event_only_routed_to_matching_registry(self, timers, handler, tmp_path):
        """An event should only reach registries whose folder prefix matches."""
        lib_a = tmp_path / "lib_a"
        lib_b = tmp_path / "lib_b"
        lib_a.mkdir()
        lib_b.mkdir()
        (lib_a / "module.py").write_text("# a\n")
        (lib_b / "module.py").write_text("# b\n")

        id_a = _make_identity("LibA", str(lib_a))
        id_b = _make_identity("LibB", str(lib_b))
        reg_a = RecordingRegistry()
        reg_b = RecordingRegistry()
        handler.add_folder_mapping(str(lib_a), id_a, reg_a, debounce_delay=0.05)
        handler.add_folder_mapping(str(lib_b), id_b, reg_b, debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(f"{lib_a}/module.py"))
        timers.fire()
        assert len(reg_a.events) == 1
        assert len(reg_b.events) == 0


# ---------------------------------------------------------------------------
# Known-files tracking
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestKnownFilesTracking:
    """Verify that _known_files is seeded and maintained correctly."""

    def test_existing_files_seeded_on_registration(self, handler, tmp_lib):
        """Pre-existing files should be in _known_files after add_folder_mapping."""
        identity = _make_identity(folder=str(tmp_lib))
        registry = RecordingRegistry()
        handler.add_folder_mapping(str(tmp_lib), identity, registry, debounce_delay=0.05)

        expected = str(tmp_lib / "existing.py")
        assert expected in handler._known_files

    def test_non_python_files_are_seeded_and_downgraded_too(self, handler, tmp_lib, registry):
        """_known_files tracks whatever is on disk, so the CREATE→MODIFIED
        downgrade protects a .md exactly as it protects a module.
        """
        readme = tmp_lib / "README.md"
        readme.write_text("# hello\n")
        identity = _make_identity(folder=str(tmp_lib))
        handler.add_folder_mapping(str(tmp_lib), identity, registry, debounce_delay=0.05)

        assert str(readme) in handler._known_files

        handler.on_created(FileCreatedEvent(str(readme)))
        assert registry.wait_for_event()
        assert registry.events[0].event_type == FileEventType.MODIFIED

    def test_excluded_directories_are_not_walked(self, handler, tmp_lib, registry):
        """A library with a local virtualenv must not cost a full tree walk on
        the enable path — and nothing in there is a component anyway.
        """
        venv_pkg = tmp_lib / ".venv" / "lib" / "site-packages"
        venv_pkg.mkdir(parents=True)
        (venv_pkg / "vendored.py").write_text("# not ours\n")
        cache = tmp_lib / "__pycache__"
        cache.mkdir()
        (cache / "existing.cpython-312.pyc").write_text("")

        identity = _make_identity(folder=str(tmp_lib))
        handler.add_folder_mapping(str(tmp_lib), identity, registry, debounce_delay=0.05)

        assert str(tmp_lib / "existing.py") in handler._known_files
        assert not [p for p in handler._known_files if ".venv" in p]
        assert not [p for p in handler._known_files if "__pycache__" in p]

    def test_created_file_added_to_known(self, wired_handler, identity):
        """A CREATE event should add the file to _known_files."""
        path = f"{identity.folder_path}/brand_new.py"
        assert path not in wired_handler._known_files
        wired_handler.on_created(FileCreatedEvent(path))
        assert path in wired_handler._known_files

    def test_deleted_file_removed_from_known(self, wired_handler, identity):
        """A DELETE event should remove the file from _known_files."""
        path = f"{identity.folder_path}/existing.py"
        assert path in wired_handler._known_files
        wired_handler.on_deleted(FileDeletedEvent(path))
        assert path not in wired_handler._known_files

    def test_create_for_known_file_downgraded_to_modified(self, wired_handler, identity, registry):
        """A CREATE for a file already in _known_files should dispatch MODIFIED."""
        path = f"{identity.folder_path}/existing.py"
        assert path in wired_handler._known_files

        wired_handler.on_created(FileCreatedEvent(path))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.MODIFIED

    def test_create_for_unknown_file_dispatches_created(self, wired_handler, identity, registry):
        """A CREATE for a genuinely new file should dispatch CREATED."""
        path = f"{identity.folder_path}/brand_new.py"
        assert path not in wired_handler._known_files

        wired_handler.on_created(FileCreatedEvent(path))
        assert registry.wait_for_event()
        assert len(registry.events) == 1
        assert registry.events[0].event_type == FileEventType.CREATED

    def test_delete_then_create_is_genuine_creation(self, wired_handler, identity, registry):
        """After a real DELETE, a subsequent CREATE for the same path is genuine."""
        path = f"{identity.folder_path}/existing.py"

        # Delete removes from known
        wired_handler.on_deleted(FileDeletedEvent(path))
        assert registry.wait_for_event()
        registry.clear()

        # Re-create — should be CREATED since the file was deleted
        wired_handler.on_created(FileCreatedEvent(path))
        assert registry.wait_for_event()
        assert registry.events[0].event_type == FileEventType.CREATED


# ---------------------------------------------------------------------------
# Atomic write race condition: CREATE before MOVE
# ---------------------------------------------------------------------------


@pytest.mark.unit
@pytest.mark.core
class TestAtomicWriteRaceCondition:
    """Reproduce the race condition where the OS delivers events for an atomic
    write in the wrong order: CREATE for the destination arrives and is
    dispatched BEFORE the MOVE (tmp → .py) event arrives.

    In this scenario, the registry receives a CREATED event for a file that
    was merely overwritten — causing a duplicate registration error.

    The correct behaviour is: the registry should NEVER see a CREATED event
    for a file that is being atomically overwritten.  It should see MODIFIED.
    """

    def test_create_before_move_should_emit_modified(self, timers, handler, identity):
        """Simulate the race: OS delivers CREATE for dest.py, then later the
        MOVE (tmp → dest.py).  The debounce should coalesce them so only
        MODIFIED reaches the registry.

        The MOVE arrives before the CREATE's debounce window closes.
        """
        registry = RecordingRegistry()
        handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.2)
        base = identity.folder_path

        # Step 1: OS fires CREATE for the destination (the spurious event)
        handler.on_created(FileCreatedEvent(f"{base}/existing.py"))

        # Step 2: Shortly after, OS fires MOVE (tmp → .py) — the real event
        handler.on_moved(FileMovedEvent(f"{base}/existing.py.tmp.99999", f"{base}/existing.py"))

        timers.fire()
        assert len(registry.events) == 1, (
            f"Expected exactly 1 event, got {len(registry.events)}: "
            f"{[(e.event_type, e.file_path) for e in registry.events]}"
        )
        assert registry.events[0].event_type == FileEventType.MODIFIED, (
            f"Expected MODIFIED but got {registry.events[0].event_type} — "
            "the atomic write was misidentified as a new file creation"
        )

    def test_create_dispatched_before_move_arrives(
        self, timers: _ManualTimers, handler: LibraryFileHandler, identity: LibraryIdentity
    ):
        """Simulate the worst-case race: the CREATE event's debounce timer
        fires and dispatches to the registry BEFORE the MOVE event arrives.
        This is the exact scenario that caused the duplicate registration
        error in production.

        With _known_files tracking, the CREATE for the pre-existing file
        is downgraded to MODIFIED, so the registry never sees CREATED.
        """
        registry = RecordingRegistry()
        handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.02)
        base = identity.folder_path

        # Step 1: OS fires CREATE for the destination (existing file)
        handler.on_created(FileCreatedEvent(f"{base}/existing.py"))

        # Step 2: the CREATE's debounce window closes and it is dispatched
        timers.fire()
        assert len(registry.events) == 1

        # Step 3: MOVE arrives late
        handler.on_moved(FileMovedEvent(f"{base}/existing.py.tmp.99999", f"{base}/existing.py"))
        timers.fire()

        event_types = [e.event_type for e in registry.events]

        assert FileEventType.CREATED not in event_types, (
            f"Registry received CREATED event during atomic write — "
            f"_known_files should have downgraded it. Events: {event_types}"
        )


# ---------------------------------------------------------------------------
# One batch per debounce window, never two at once (#221)
# ---------------------------------------------------------------------------


class _OverlapRegistry(HotReloadRegistry):
    """Records how many dispatches run at once.

    A dispatch holds until ``release`` is set; with ``hold_until_overlap`` the
    first one instead holds until a second dispatch enters (or a short timeout),
    so two dispatches that can overlap always do.
    """

    def __init__(self, hold_until_overlap: bool = False):
        self.events: list[FileChangeEvent] = []
        self.active = 0
        self.max_active = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self._overlapped = threading.Event()
        self._hold_until_overlap = hold_until_overlap
        self._count_lock = threading.Lock()
        if hold_until_overlap:
            self.release.set()

    def event_dispatcher(self, event: FileChangeEvent):
        with self._count_lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            if self.active > 1:
                self._overlapped.set()
            first = not self.entered.is_set()
            self.entered.set()
        if first and self._hold_until_overlap:
            self._overlapped.wait(0.5)
        self.release.wait(10.0)
        self.events.append(event)
        with self._count_lock:
            self.active -= 1


def _fire_on_threads(timers: _ManualTimers) -> list[threading.Thread]:
    """Run out every open debounce window, each on its own thread, as real timers do."""
    threads = []
    for timer in timers.pending():
        timer.fired = True
        thread = threading.Thread(target=timer.function, args=timer.args)
        thread.start()
        threads.append(thread)
    return threads


@pytest.mark.unit
@pytest.mark.core
class TestBatchDispatch:
    """A save of several files within one window is one batch, dispatched on one thread."""

    def test_files_saved_together_never_dispatch_at_once(self, timers, wired_handler, identity):
        """The race of #221: a helper and two node modules saved together reached one
        registry on three timer threads at once.
        """
        registry = _OverlapRegistry(hold_until_overlap=True)
        wired_handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.05)
        for name in ("helper.py", "node_a.py", "node_b.py"):
            wired_handler.on_modified(FileModifiedEvent(f"{identity.folder_path}/{name}"))

        for thread in _fire_on_threads(timers):
            thread.join(10.0)

        assert registry.max_active == 1
        assert [e.file_path.rsplit("/", 1)[1] for e in registry.events] == [
            "helper.py",
            "node_a.py",
            "node_b.py",
        ]

    def test_a_window_waits_for_the_batch_still_running(self, timers, handler, identity):
        registry = _OverlapRegistry()
        handler.add_folder_mapping(identity.folder_path, identity, registry, debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(f"{identity.folder_path}/first.py"))
        (first,) = _fire_on_threads(timers)
        assert registry.entered.wait(10.0)

        handler.on_modified(FileModifiedEvent(f"{identity.folder_path}/second.py"))
        (second,) = _fire_on_threads(timers)
        time.sleep(0.1)  # asserting that nothing happens: the second batch must not start
        assert registry.max_active == 1

        registry.release.set()
        first.join(10.0)
        second.join(10.0)
        assert registry.max_active == 1
        assert [e.file_path.rsplit("/", 1)[1] for e in registry.events] == ["first.py", "second.py"]

    def test_one_window_for_every_file_and_registry(self, timers, handler, tmp_lib):
        sub_dir = tmp_lib / "sub"
        sub_dir.mkdir()
        identity = _make_identity(folder=str(tmp_lib))
        reg_a = RecordingRegistry()
        reg_b = RecordingRegistry()
        handler.add_folder_mapping(str(tmp_lib), identity, reg_a, debounce_delay=0.05)
        handler.add_folder_mapping(str(sub_dir), identity, reg_b, debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(f"{sub_dir}/one.py"))
        handler.on_modified(FileModifiedEvent(f"{sub_dir}/two.py"))
        assert len(timers.pending()) == 1
        timers.fire()

        assert [len(reg_a.events), len(reg_b.events)] == [2, 2]
        # One registry's events share one set, so a module reloaded for one is
        # skipped for the next; registries keep their own.
        assert reg_a.events[0].reloaded_modules is reg_a.events[1].reloaded_modules
        assert reg_b.events[0].reloaded_modules is reg_b.events[1].reloaded_modules
        assert reg_a.events[0].reloaded_modules is not reg_b.events[0].reloaded_modules

    def test_a_failing_registry_does_not_drop_the_rest_of_the_batch(self, timers, handler, identity):
        class _Failing(HotReloadRegistry):
            def event_dispatcher(self, event: FileChangeEvent):
                raise RuntimeError("dispatch exploded")

        healthy = RecordingRegistry()
        handler.add_folder_mapping(identity.folder_path, identity, _Failing(), debounce_delay=0.05)
        handler.add_folder_mapping(identity.folder_path + "/", identity, healthy, debounce_delay=0.05)

        handler.on_modified(FileModifiedEvent(f"{identity.folder_path}/module.py"))
        timers.fire()

        assert len(healthy.events) == 1
