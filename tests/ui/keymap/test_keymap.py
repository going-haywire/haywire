"""A keymap is derived from the ``EditorCommand`` subscriptions of the editor classes a registry holds.

The editors are real ``@editor`` classes of three libraries of the test's own, written under a
temporary folder and scanned with ``EditorRegistry.add_folder``. Each keymap is built as the shell
builds one (``AppShell._rebuild_keymap``): from the registry's classes, keyed by registry key. The
clash rule ranks a command from the editor's own top-level package first, so the libraries are
three packages: ``a`` declares ``OwnK`` and two editors, ``b`` declares every other command, and
``c`` holds the remaining editors. The framework's own commands (``Copy``, ``Redo``, ``Save`` …)
are subscribed to as an editor of the studio does. Problems are logged to a real error ledger.

The expected values come from ``build_keymap``'s and ``report_new_keymap_problems``' docstrings,
the ``Keymap`` attributes' docstrings and the ``default_keys`` each command declares.
"""

from __future__ import annotations

import sys
import textwrap
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from haywire.core.access.tier import AccessTier
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.library.identity import LibraryIdentity
from haywire.core.signals import Copy, Redo, Save, Undo
from haywire.ui.editor import BaseEditor
from haywire.ui.editor.registry import EditorRegistry
from haywire.ui.keymap import (
    KeymapClash,
    KeymapEntry,
    build_keymap,
    report_keymap_problems,
    report_new_keymap_problems,
    reset_reported_keymap_problems,
)

pytestmark = pytest.mark.unit

_EDITOR_PRELUDE = """\
from haywire.core.session.handlers import react_on, redraw_on
from haywire.core.signals import Copy, Paste, Redo, Save, Undo
from haywire.ui.editor import BaseEditor, editor
"""

# Package a: its own K command, and the two editors that rank it first.
_A_COMMANDS = """\
from dataclasses import dataclass
from typing import ClassVar

from haywire.core.signals import EditorCommand


@dataclass(frozen=True, kw_only=True)
class OwnK(EditorCommand):
    command_id: ClassVar[str] = "zzz.own_k"
    label: ClassVar[str] = "Own K"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+K",)
"""

_A_EDITORS = (
    _EDITOR_PRELUDE
    + """
from {a}.commands import OwnK
from {b}.commands import ForeignK, LowerK


@editor(label="Lib A")
class LibAEditor(BaseEditor):
    @react_on(ForeignK, OwnK)
    def _on_k(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Lower K")
class LowerKEditor(BaseEditor):
    @react_on(LowerK, OwnK)
    def _on_k(self, ctx, signal): ...

    def draw(self, context, container): ...
"""
)

# Package b: every other command of the test.
_B_COMMANDS = """\
from dataclasses import dataclass
from typing import ClassVar

from haywire.core.signals import EditorCommand, Signal


@dataclass(frozen=True)
class Plain(Signal):
    pass


@dataclass(frozen=True, kw_only=True)
class ForeignK(EditorCommand):
    command_id: ClassVar[str] = "aaa.foreign_k"
    label: ClassVar[str] = "Foreign K"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+K",)


@dataclass(frozen=True, kw_only=True)
class CloseTab(EditorCommand):
    command_id: ClassVar[str] = "test.close_tab"
    label: ClassVar[str] = "Close Tab"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+W",)


@dataclass(frozen=True, kw_only=True)
class CloseWindow(EditorCommand):
    command_id: ClassVar[str] = "test.close_window"
    label: ClassVar[str] = "Close Window"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+W", "Mod+Shift+W")


@dataclass(frozen=True, kw_only=True)
class DupA(EditorCommand):
    command_id: ClassVar[str] = "test.dup"
    label: ClassVar[str] = "Dup A"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+J",)


@dataclass(frozen=True, kw_only=True)
class DupB(EditorCommand):
    command_id: ClassVar[str] = "test.dup"
    label: ClassVar[str] = "Dup B"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+L",)


@dataclass(frozen=True, kw_only=True)
class LowerK(EditorCommand):
    command_id: ClassVar[str] = "test.lower_k"
    label: ClassVar[str] = "Lower K"
    default_keys: ClassVar[tuple[str, ...]] = ("mod+k",)


@dataclass(frozen=True, kw_only=True)
class LowerCloseTab(EditorCommand):
    command_id: ClassVar[str] = "test.lower_close_tab"
    label: ClassVar[str] = "Lower Close Tab"
    default_keys: ClassVar[tuple[str, ...]] = ("mod+w",)


@dataclass(frozen=True, kw_only=True)
class Invalid(EditorCommand):
    command_id: ClassVar[str] = "test.invalid"
    label: ClassVar[str] = "Invalid"
    default_keys: ClassVar[tuple[str, ...]] = ("Hyper+K", "Mod+I")


@dataclass(frozen=True, kw_only=True)
class EditOnlyC(EditorCommand):
    command_id: ClassVar[str] = "a_edit_c"
    label: ClassVar[str] = "Edit C"
    default_keys: ClassVar[tuple[str, ...]] = ("Mod+C",)
"""

# Package c: the editors whose own package declares none of their commands.
_C_EDITORS = (
    _EDITOR_PRELUDE
    + """
from {a}.commands import OwnK
from {b}.commands import (
    CloseTab, CloseWindow, DupA, DupB, EditOnlyC, ForeignK, Invalid, LowerCloseTab, Plain,
)


@editor(label="Copy Redo")
class CopyRedo(BaseEditor):
    @react_on(Copy)
    def _on_command(self, ctx, signal): ...

    @redraw_on(Redo, Plain)
    def _on_other(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Plain")
class PlainOnly(BaseEditor):
    @react_on(Plain)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Copy Undo")
class CopyUndo(BaseEditor):
    @react_on(Copy, Undo)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Lib C")
class LibC(BaseEditor):
    @react_on(OwnK, ForeignK)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Reserved")
class Reserved(BaseEditor):
    @react_on(CloseTab, Copy)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Only Reserved")
class OnlyReserved(BaseEditor):
    @react_on(CloseTab)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Close Window")
class CloseWindowEditor(BaseEditor):
    @react_on(CloseWindow)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Dup A Editor")
class DupAEditor(BaseEditor):
    @react_on(DupA, Copy)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Dup B Editor")
class DupBEditor(BaseEditor):
    @react_on(DupB)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Paste Editor")
class PasteEditor(BaseEditor):
    @react_on(Copy, Paste)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Lower Reserved")
class LowerReserved(BaseEditor):
    @react_on(LowerCloseTab)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Invalid")
class InvalidEditor(BaseEditor):
    @react_on(Invalid)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Save Copy")
class SaveCopy(BaseEditor):
    @react_on(Save)
    def _on_command(self, ctx, signal): ...

    @react_on(Copy)
    def _on_other(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Contest")
class Contest(BaseEditor):
    @react_on(Copy, EditOnlyC)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...


@editor(label="Save")
class SaveOnly(BaseEditor):
    @react_on(Save)
    def _on_command(self, ctx, signal): ...

    def draw(self, context, container): ...
"""
)


class _Libraries:
    """The three libraries' editors in one ``EditorRegistry``, and their command modules."""

    def __init__(self, registry: EditorRegistry, packages: dict[str, str]) -> None:
        self.registry = registry
        self.packages = packages

    def commands(self, package: str) -> ModuleType:
        return sys.modules[f"{self.packages[package]}.commands"]

    def command(self, name: str) -> Any:
        """The command class ``name``: package a's ``OwnK``, or one of package b's."""
        owner = "a" if name == "OwnK" else "b"
        return getattr(self.commands(owner), name)

    def editor(self, name: str) -> type[BaseEditor]:
        """The registered editor class ``name`` of package a or c, as the registry hands it out."""
        for package, module in (("a", "editors.ks"), ("c", "editors.rest")):
            cls = getattr(sys.modules[f"{self.packages[package]}.{module}"], name, None)
            if cls is not None:
                registered = self.registry.get(cls.class_identity.registry_key)
                assert registered is not None, f"{name} is not registered"
                assert registered is cls, f"{name} is not the class the registry holds"
                return registered
        raise LookupError(name)

    def key(self, name: str) -> str:
        return str(self.editor(name).class_identity.registry_key)

    def keymap(self, *names: str, can_access: Callable[[AccessTier], bool] = lambda _tier: True) -> Any:
        """The keymap of the editors ``names``, as the shell builds it from a registry."""
        return build_keymap({self.key(name): self.editor(name) for name in names}, can_access)


def _write(root: Path, package: str, modules: dict[str, str]) -> None:
    (root / package / "editors").mkdir(parents=True)
    (root / package / "__init__.py").write_text("")
    (root / package / "editors" / "__init__.py").write_text("")
    for path, source in modules.items():
        (root / package / path).write_text(textwrap.dedent(source))


@pytest.fixture(scope="module")
def libs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[_Libraries]:
    """The three libraries, written and scanned once for the file; their modules forgotten after."""
    root = tmp_path_factory.mktemp("keymap_libraries")
    stem = f"haybale_keymaptest_{uuid.uuid4().hex[:8]}"
    packages = {name: f"{stem}_{name}" for name in ("a", "b", "c")}
    _write(root, packages["a"], {"commands.py": _A_COMMANDS, "editors/ks.py": _A_EDITORS.format(**packages)})
    _write(root, packages["b"], {"commands.py": _B_COMMANDS})
    _write(root, packages["c"], {"editors/rest.py": _C_EDITORS.format(**packages)})
    registry = EditorRegistry()
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.syspath_prepend(str(root))
        for name in ("a", "c"):
            package = packages[name]
            identity = LibraryIdentity(
                name=package, label=package, folder_path=str(root / package), module_name=package
            )
            registry.add_folder(str(root / package / "editors"), identity)
        yield _Libraries(registry, packages)
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for module in [m for m in list(sys.modules) if m.startswith(stem)]:
        del sys.modules[module]


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """A fresh error ledger the problems are logged to; what was reported this process is forgotten.

    The previous ledger is put back after the test, and the reported set cleared again.
    """
    previous = get_error_ledger()
    fresh = ErrorLedger()
    set_error_ledger(fresh)
    reset_reported_keymap_problems()
    yield fresh
    reset_reported_keymap_problems()
    set_error_ledger(previous)


def _logged(ledger: ErrorLedger) -> list[Any]:
    return ledger.query().entries


def _times_logged(ledger: ErrorLedger) -> int:
    """How many warnings were logged: the ledger merges a repeat into its entry's count."""
    return sum(entry.count for entry in _logged(ledger))


def _view_only(tier: AccessTier) -> bool:
    return tier is AccessTier.VIEW


# ---------------------------------------------------------------------------
# Claiming keys
# ---------------------------------------------------------------------------


def test_an_editor_claims_the_keys_of_the_commands_it_subscribes_to(libs):
    """``@react_on`` and ``@redraw_on`` both subscribe; a plain signal claims no key."""
    keymap = libs.keymap("CopyRedo")
    key = libs.key("CopyRedo")

    entries = keymap.editors[key]
    assert set(entries) == {"Mod+C", "Mod+Shift+Z", "Mod+Y"}
    assert entries["Mod+C"] == KeymapEntry(combo="Mod+C", command=Copy)
    assert entries["Mod+Shift+Z"].command is Redo
    assert entries["Mod+Y"].command is Redo
    assert keymap.commands == {"copy": Copy, "redo": Redo}
    assert keymap.editor_labels == {key: "Copy Redo"}
    assert keymap.editor_commands(key) == [Copy, Redo]


def test_an_editor_subscribed_to_no_command_claims_nothing(libs):
    keymap = libs.keymap("CopyRedo", "PlainOnly")
    key = libs.key("PlainOnly")

    assert libs.key("CopyRedo") in keymap.editors
    assert key not in keymap.editors
    assert key not in keymap.editor_labels
    assert keymap.editor_commands(key) == []


def test_a_command_below_the_tier_is_denied_but_keeps_its_keys(libs):
    """A denied command's key still reaches the server, which refuses it."""
    keymap = libs.keymap("CopyUndo", can_access=_view_only)
    key = libs.key("CopyUndo")

    assert keymap.editors[key]["Mod+Z"].command is Undo
    assert "Mod+C" in keymap.editors[key]
    assert "undo" not in keymap.commands
    assert keymap.denied == {"undo": Undo}
    assert keymap.editor_commands(key) == [Copy]


def test_a_clash_goes_to_the_editors_own_library_then_the_lower_command_id(libs):
    own_k, foreign_k = libs.command("OwnK"), libs.command("ForeignK")

    own = libs.keymap("LibAEditor")
    a = libs.key("LibAEditor")
    assert own.editors[a]["Mod+K"].command is own_k
    assert own.clashes == (KeymapClash(editor_key=a, combo="Mod+K", winner=own_k, losers=(foreign_k,)),)

    neither = libs.keymap("LibC")
    c = libs.key("LibC")
    assert neither.editors[c]["Mod+K"].command is foreign_k
    assert neither.clashes == (KeymapClash(editor_key=c, combo="Mod+K", winner=foreign_k, losers=(own_k,)),)
    # A losing command stays listed for the editor so its row can show the clash.
    assert neither.editor_commands(c) == [foreign_k, own_k]


def test_a_reserved_combo_is_recorded_not_claimed(libs):
    keymap = libs.keymap("Reserved")
    key = libs.key("Reserved")

    assert "Mod+C" in keymap.editors[key]
    assert "Mod+W" not in keymap.editors[key]
    assert keymap.reserved == (("Mod+W", libs.command("CloseTab")),)
    assert keymap.clashes == ()


def test_an_editor_with_only_reserved_combos_is_absent(libs):
    keymap = libs.keymap("OnlyReserved")

    assert keymap.editors == {}
    assert keymap.reserved == (("Mod+W", libs.command("CloseTab")),)


def test_a_command_id_declared_twice_binds_neither_class(libs):
    keymap = libs.keymap("DupAEditor", "DupBEditor")

    assert keymap.duplicate_ids == (("test.dup", (libs.command("DupA"), libs.command("DupB"))),)
    assert "test.dup" not in keymap.commands
    assert set(keymap.editors[libs.key("DupAEditor")]) == {"Mod+C"}
    assert libs.key("DupBEditor") not in keymap.editors


def test_the_client_gets_each_editors_combos_and_the_native_commands(libs):
    keymap = libs.keymap("PasteEditor")

    assert keymap.to_client() == {
        "editors": {libs.key("PasteEditor"): {"Mod+C": "copy", "Mod+V": "paste"}},
        "native": {"paste": "paste"},
        "text_fields": [],
    }


# ---------------------------------------------------------------------------
# Declared combos are normalised before binding
# ---------------------------------------------------------------------------


def test_a_declared_combo_is_normalised_before_binding(libs):
    """``mod+k`` and ``Mod+K`` are one combo, so the two commands clash on it."""
    keymap = libs.keymap("LowerKEditor")
    key = libs.key("LowerKEditor")

    assert set(keymap.editors[key]) == {"Mod+K"}
    assert keymap.clashes == (
        KeymapClash(
            editor_key=key, combo="Mod+K", winner=libs.command("OwnK"), losers=(libs.command("LowerK"),)
        ),
    )


def test_a_declared_combo_is_normalised_before_the_reserved_check(libs):
    keymap = libs.keymap("LowerReserved")

    assert keymap.editors == {}
    assert keymap.reserved == (("Mod+W", libs.command("LowerCloseTab")),)


def test_an_invalid_combo_is_recorded_not_claimed(libs):
    keymap = libs.keymap("InvalidEditor")
    key = libs.key("InvalidEditor")

    assert set(keymap.editors[key]) == {"Mod+I"}
    assert keymap.invalid == (("Hyper+K", libs.command("Invalid")),)
    assert keymap.to_client()["editors"] == {key: {"Mod+I": "test.invalid"}}


# ---------------------------------------------------------------------------
# Tiers and text fields
# ---------------------------------------------------------------------------


def test_text_field_commands_reach_the_client(libs):
    keymap = libs.keymap("SaveCopy")

    assert keymap.to_client()["text_fields"] == ["save"]


def test_a_denied_command_never_takes_a_combo_from_an_allowed_one(libs):
    keymap = libs.keymap("Contest", can_access=_view_only)

    assert keymap.denied == {"a_edit_c": libs.command("EditOnlyC")}
    assert keymap.editors[libs.key("Contest")]["Mod+C"].command is Copy
    assert keymap.clashes == ()


def test_a_denied_text_field_command_reaches_the_client(libs):
    keymap = libs.keymap("SaveOnly", can_access=_view_only)

    assert keymap.to_client() == {
        "editors": {libs.key("SaveOnly"): {"Mod+S": "save"}},
        "native": {},
        "text_fields": ["save"],
    }


def test_save_is_bound_to_mod_s_only_at_edit(libs):
    editing = libs.keymap("SaveOnly")
    viewing = libs.keymap("SaveOnly", can_access=_view_only)

    assert editing.editors[libs.key("SaveOnly")]["Mod+S"].command is Save
    assert viewing.commands == {}
    assert viewing.denied == {"save": Save}


# ---------------------------------------------------------------------------
# Reporting problems to the error ledger
# ---------------------------------------------------------------------------


def test_each_problem_is_logged_as_a_warning(libs, ledger):
    """A clash, a reserved combo and a duplicate id: one warning each, naming its combo or id."""
    keymap = libs.keymap("LibC", "Reserved", "DupAEditor", "DupBEditor")
    assert (len(keymap.clashes), len(keymap.reserved), len(keymap.duplicate_ids)) == (1, 1, 1)

    report_keymap_problems(keymap)

    logged = _logged(ledger)
    assert len(logged) == 3
    assert all(entry.category == "Keyboard Shortcuts" for entry in logged)
    assert all(entry.is_warning() for entry in logged)
    messages = " | ".join(entry.message for entry in logged)
    assert "Mod+K" in messages
    assert "Mod+W" in messages
    assert "test.dup" in messages


def test_an_invalid_combo_is_logged_with_its_command(libs, ledger):
    report_keymap_problems(libs.keymap("InvalidEditor"))

    (entry,) = _logged(ledger)
    assert "Hyper+K" in entry.message
    assert "test.invalid" in entry.message


def test_a_clean_keymap_logs_nothing(libs, ledger):
    report_keymap_problems(libs.keymap("CopyRedo"))

    assert _logged(ledger) == []


def test_a_problem_is_logged_once_per_process(libs, ledger):
    """Each session reports its own keymap; a problem another session reported is not repeated."""
    report_new_keymap_problems(libs.keymap("LibC", "Reserved"))
    report_new_keymap_problems(libs.keymap("LibC", "Reserved"))

    assert len(_logged(ledger)) == 2
    assert _times_logged(ledger) == 2


def test_only_the_problems_not_yet_reported_are_logged(libs, ledger):
    report_new_keymap_problems(libs.keymap("Reserved"))
    report_new_keymap_problems(libs.keymap("Reserved", "DupAEditor", "DupBEditor"))

    first, second = _logged(ledger)
    assert _times_logged(ledger) == 2
    assert "Mod+W" in first.message
    assert "test.dup" in second.message


def test_each_reserved_combo_of_a_command_is_a_problem_of_its_own(libs, ledger):
    """A problem is told apart by its combo too, so a command's second reserved combo is reported."""
    report_new_keymap_problems(libs.keymap("CloseWindowEditor"))

    assert [entry.message for entry in _logged(ledger) if "Mod+Shift+W" in entry.message]
    assert _times_logged(ledger) == 2


def test_an_invalid_combo_is_logged_once(libs, ledger):
    report_new_keymap_problems(libs.keymap("InvalidEditor"))
    report_new_keymap_problems(libs.keymap("InvalidEditor", "Reserved"))

    first, second = _logged(ledger)
    assert _times_logged(ledger) == 2
    assert "Hyper+K" in first.message
    assert "Mod+W" in second.message


def test_after_a_reset_each_problem_is_logged_again(libs, ledger):
    keymap = libs.keymap("Reserved")

    report_new_keymap_problems(keymap)
    reset_reported_keymap_problems()
    report_new_keymap_problems(keymap)

    assert _times_logged(ledger) == 2
