"""A node module rewritten in place reloads with its new code (#333).

Git writes a file it changes by unlinking it and creating it again, so a registry
can receive a CREATED for a module it already loaded. Registered afresh, its
classes collided with themselves (``ValueError: … existing registry_key``) and the
studio kept the old class. These tests drive a real ``NodeRegistry`` over a
library under ``tmp_path``; the last one starts the library's real file watcher.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.library.base import BaseLibrary
from haywire.core.library.identity import LibraryIdentity
from haywire.core.node.registry import NodeRegistry
from haywire.core.registry.base import FileChangeEvent, FileEventType
from tests.wait import wait_until

_PKG = "haybale_rewrite"
MODULE = f"{_PKG}.nodes.rewritten"

# The markers differ in length, so a .pyc written in the same second is never reused.
_NODE_SOURCE = '''\
from haywire.core.execution.execution_context import ExecutionContext
from haywire.core.node import BaseNode, NodeType, node


@node(label="Rewritten", registry_id="RewrittenNode", node_type=NodeType.DATA)
class RewrittenNode(BaseNode):
    """A node whose source the test rewrites."""

    MARKER = "{marker}"

    def init(self):
        pass

    def worker(self, context: ExecutionContext) -> None:
        pass
'''


class _Library(BaseLibrary):
    def register_components(self) -> None:
        self.add_folder_to_registry(str(Path(self.identity.folder_path) / "nodes"), NodeRegistry)

    def validate(self) -> bool:  # pragma: no cover - not exercised here
        return True


def _drop_modules() -> None:
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for name in [m for m in list(sys.modules) if m == _PKG or m.startswith(_PKG + ".")]:
        del sys.modules[name]


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=20)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """A library with one node module; ``staging`` lies outside the library's folder."""
    root = tmp_path / "libs" / _PKG
    (root / "nodes").mkdir(parents=True)
    (root / "__init__.py").write_text("")
    (root / "nodes" / "__init__.py").write_text("")
    source = root / "nodes" / "rewritten.py"
    source.write_text(_NODE_SOURCE.format(marker="original"))
    staging = tmp_path / "staging"
    staging.mkdir()

    monkeypatch.syspath_prepend(str(tmp_path / "libs"))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    _drop_modules()
    identity = LibraryIdentity(label="Rewrite", name="rewrite", folder_path=str(root), module_name=_PKG)
    yield SimpleNamespace(root=root, source=source, staging=staging, identity=identity)
    _drop_modules()


@pytest.fixture
def registry(library: SimpleNamespace) -> NodeRegistry:
    reg = NodeRegistry()
    reg.add_folder(str(library.root / "nodes"), library.identity)
    return reg


def _registry_key() -> str:
    return sys.modules[MODULE].RewrittenNode.class_identity.registry_key


def _rewrite(source: Path, marker: str) -> None:
    """Unlink ``source`` and create it again with new content, as git does."""
    source.unlink()
    source.write_text(_NODE_SOURCE.format(marker=marker))


def _event(path: Path, event_type: FileEventType, identity: LibraryIdentity) -> FileChangeEvent:
    return FileChangeEvent(
        file_path=str(path), event_type=event_type, library_identity=identity, timestamp=time.time()
    )


@pytest.mark.unit
@pytest.mark.core
def test_a_created_event_for_a_loaded_node_module_reloads_its_class(registry, library, ledger):
    key = _registry_key()
    _rewrite(library.source, "edited")

    registry.event_dispatcher(_event(library.source, FileEventType.CREATED, library.identity))

    assert list(ledger.query().entries) == []
    assert registry.get(key).MARKER == "edited"


@pytest.mark.unit
@pytest.mark.core
def test_a_delete_and_a_create_dispatched_apart_load_the_new_code(registry, library, ledger):
    """A slow checkout can split the two events into separate debounce windows."""
    key = _registry_key()
    library.source.unlink()
    registry.event_dispatcher(_event(library.source, FileEventType.DELETED, library.identity))
    assert registry.get(key) is None

    library.source.write_text(_NODE_SOURCE.format(marker="edited"))
    registry.event_dispatcher(_event(library.source, FileEventType.CREATED, library.identity))

    assert list(ledger.query().entries) == []
    assert registry.get(key).MARKER == "edited"


@pytest.mark.integration
@pytest.mark.core
def test_a_watched_library_reloads_a_node_file_unlinked_and_created_again(library, ledger):
    """The watcher's own events: the new file is moved in from outside the library, so the
    watcher sees a delete and a create, and no modify that would mask the create.
    """
    registry = NodeRegistry()
    _Library.class_identity = library.identity
    lib = _Library(str(library.root / "__init__.py"), enforce_file_watching=True, debounce_delay=0.05)
    lib.add_registry(NodeRegistry, registry)
    lib.enable()
    try:
        assert lib.file_watcher.is_started()
        key = _registry_key()
        staged = library.staging / "rewritten.py"
        staged.write_text(_NODE_SOURCE.format(marker="edited"))

        library.source.unlink()
        os.replace(staged, library.source)

        assert wait_until(lambda: getattr(registry.get(key), "MARKER", None) == "edited", timeout_s=10)
        assert list(ledger.query().entries) == []
    finally:
        lib.disable()
    assert not lib.file_watcher.is_started()
