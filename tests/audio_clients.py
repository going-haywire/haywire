"""Keep the tests off this computer's sound server, and fail a test that reaches it unasked (#745).

haybale-audio reaches the server through two libraries: JACK-Client (``jack``), whose every
``jack.Client`` is a client of PipeWire's JACK layer or of a JACK server, and sounddevice
(``sounddevice``), which starts PortAudio, and with it every host API's connection to the server,
as it is imported. A JACK client of the tests' can hang the whole worker when it closes
(``.insights/project_pipewire_jack_cancel_hang.md``), and it shows in the developer's patchbay.

- :class:`NoSoundServer` is the sound system of a computer without a sound server. Every
  ``AudioDevicesState`` of the session lists its devices through it (``tests/conftest.py``'s
  ``_no_sound_server``).
- :class:`AudioClients` refuses to import either library, as on a computer without it, and fails
  the test during which an import was tried, naming it. A test that needs the server takes
  :func:`sound_server`.

A module a test puts into ``sys.modules`` itself (a fake ``jack``) is not imported, so it is never
refused. The guard covers the pytest process only: a subprocess (``pactl``) reaches the server
unguarded.
"""

from __future__ import annotations

import importlib.abc
import importlib.machinery
import logging
import sys
import threading
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from types import ModuleType
from typing import TYPE_CHECKING, Any

import pytest

from haywire.core.errors import Refusal

if TYPE_CHECKING:
    from haybale_audio.io.devices import DeviceEntry, Kind

logger = logging.getLogger(__name__)

#: The libraries through which a client reaches the sound server, as imported.
LIBRARIES = ("jack", "sounddevice")


class SoundServerRefused(ImportError):
    """An import of a library that reaches the sound server, which the test session refused."""


class NoSoundServer:
    """The sound system of a computer without a sound server: no device, no watch, no stream opens.

    Implements haybale-audio's ``SoundSystem``.

    Example::

        state = AudioDevicesState()
        state.system = NoSoundServer
    """

    def entries(self, kind: Kind) -> tuple[list[DeviceEntry], DeviceEntry | None]:
        return [], None

    def refresh(self, *, idle: bool = False) -> bool:
        return True  # nothing to list, so the list is as it is

    def watch(self, on_change: Callable[[], None]) -> None:
        return None

    def revive(self, kind: Kind, device: str) -> bool:
        return False  # no stream opens, so none is revived

    def output_backend(self) -> _NoStreams:
        return _NoStreams()

    def input_backend(self) -> _NoStreams:
        return _NoStreams()


class _NoStreams:
    """Either backend of :class:`NoSoundServer`: every device is refused, as no server answers."""

    def device_info(self, device: str | int | None) -> tuple[int, int]:
        raise _no_server()

    def open(self, device: str | int | None, *args: Any, **kwargs: Any) -> Any:
        raise _no_server()


def _no_server() -> Refusal:
    return Refusal("Cannot open the device: no sound server answers (the test session has none).")


class AudioClients:
    """A plugin that refuses ``jack`` and ``sounddevice`` and fails the test that imported either.

    From ``pytest_configure`` to ``pytest_unconfigure`` a finder first on ``sys.meta_path`` hands
    the import system a loader that raises :class:`SoundServerRefused` in place of each library's
    own, so its code never runs; a lookup that imports nothing (``importlib.util.find_spec``) is
    let through. Each refusal is recorded, from any thread, and the test phase (setup, call,
    teardown) that ends with one recorded fails, since the code under test takes a refused
    import for a missing library and carries on. A refusal before the first test fails the first.

    Example::

        config.pluginmanager.register(AudioClients(), "audio-clients")
    """

    def __init__(self) -> None:
        self._refused: list[str] = []
        self._lock = threading.Lock()
        self._allowed = False
        self._finder = _Finder(self)

    def pytest_configure(self, config: pytest.Config) -> None:
        """Put the finder first on ``sys.meta_path``."""
        sys.meta_path.insert(0, self._finder)

    def pytest_unconfigure(self, config: pytest.Config) -> None:
        """Take the finder off ``sys.meta_path``."""
        if self._finder in sys.meta_path:
            sys.meta_path.remove(self._finder)

    @contextmanager
    def allowed(self) -> Iterator[None]:
        """Let both libraries be imported inside the block; forget the modules imported in it after.

        PortAudio, if sounddevice started it, is stopped at the end, which closes its clients; a
        JACK client the block opened is its own to close.
        """
        before = {name for name in LIBRARIES if name in sys.modules}
        self._allowed = True
        try:
            yield
        finally:
            self._allowed = False
            for name in LIBRARIES:
                module = sys.modules.get(name)
                if name not in before and isinstance(module, ModuleType):
                    _stop(module)
                    del sys.modules[name]

    @property
    def refusing(self) -> bool:
        """Whether an import of either library is refused now."""
        return not self._allowed

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail the setup of *item* when a refused import was recorded by its end."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "setup")

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail *item* when its body tried a refused import."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "call")

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_teardown(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail the teardown of *item* when a refused import was recorded by its end."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "teardown")

    def record(self, name: str) -> None:
        """Note a refused import of *name*, for the test phase under way to fail on."""
        with self._lock:
            self._refused.append(name)

    def _fail_on_refused(self, item: pytest.Item, phase: str) -> None:
        with self._lock:
            refused, self._refused = self._refused, []
        if refused:
            pytest.fail(
                f"{item.nodeid} ({phase}) imported {', '.join(sorted(set(refused)))}, which reach "
                "this computer's sound server: give its audio devices state a stand-in "
                "(tests/audio_clients.py's NoSoundServer), or fake the library, or take the "
                "sound_server fixture (tests/README.md, *Home and network*)",
                pytrace=False,
            )


class _Finder(importlib.abc.MetaPathFinder):
    """Finds each library as the path finder does, with a loader that refuses it."""

    def __init__(self, guard: AudioClients) -> None:
        self._guard = guard

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> importlib.machinery.ModuleSpec | None:
        if fullname not in LIBRARIES or not self._guard.refusing:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None:
            return None  # not installed: the import fails as it would anyway
        spec.loader = _RefusingLoader(self._guard)
        return spec


class _RefusingLoader(importlib.abc.Loader):
    def __init__(self, guard: AudioClients) -> None:
        self._guard = guard

    def create_module(self, spec: importlib.machinery.ModuleSpec) -> None:
        return None

    def exec_module(self, module: ModuleType) -> None:
        self._guard.record(module.__name__)
        raise SoundServerRefused(
            f"the test session refuses {module.__name__}: it reaches the sound server", name=module.__name__
        )


def _stop(module: ModuleType) -> None:
    """Stop PortAudio if *module* is sounddevice and started it."""
    terminate = getattr(module, "_terminate", None) if module.__name__ == "sounddevice" else None
    if terminate is None:
        return
    try:
        terminate()
    except Exception:
        # Teardown: PortAudio that does not stop ends with the process.
        logger.debug("stopping PortAudio failed", exc_info=True)


@pytest.fixture
def sound_server(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Let the test reach this computer's sound server, through JACK-Client and sounddevice.

    An ``AudioDevicesState`` built during the test lists the real devices. The test closes the
    clients it opens; on a computer without a server it finds no device, as CI does.
    """
    # A library of the barn, which loads NiceGUI: imported once a test asks, not as pytest starts.
    from haybale_audio.io.sound_system import sound_system as real_sound_system
    from haybale_audio.states import devices_state

    guard = request.config.pluginmanager.get_plugin("audio-clients")
    assert isinstance(guard, AudioClients), "tests/conftest.py registers the guard as audio-clients"
    monkeypatch.setattr(devices_state, "sound_system", real_sound_system)
    with guard.allowed():
        yield
