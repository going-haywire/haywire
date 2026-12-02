"""This program's own PipeWire configuration: PipeWire's, with no JACK client's thread ever cancelled.

PipeWire's JACK layer stops a client's realtime thread with ``pthread_cancel`` when the client is
deactivated or closed (``loop.cancel``). A JACK-Client process callback is Python: a thread
cancelled while it waits for the GIL ends holding the GIL's mutex, and the whole program hangs
(``.insights/project_pipewire_jack_cancel_hang.md``). Only a configuration file turns it off, so
this program reads one of its own: a folder in this library's storage
(``~/.haywire/db/haybale_audio/pipewire/``) linking every file PipeWire would read, plus one
drop-in, ``jack.conf.d/99-haywire.conf``, setting ``loop.cancel = false``. ``PIPEWIRE_CONFIG_DIR``
points this process, and the programs it starts, at it; nothing else reads it, and PipeWire's own
configuration is never changed.

The folder is named after what it links, so programs that start at once share it, and a file
added to PipeWire's configuration makes a new one at the next start.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path

logger = logging.getLogger(__name__)

#: What tells PipeWire where to read its configuration, and nowhere else.
CONFIG_DIR_VARIABLE = "PIPEWIRE_CONFIG_DIR"
#: The drop-in this library adds to the JACK clients' configuration.
DROP_IN = "jack.conf.d/99-haywire.conf"
DROP_IN_TEXT = """\
# Written by haybale-audio (Haywire), for Haywire's own process; PipeWire's configuration is unchanged.
# PipeWire's JACK layer stops a client's realtime thread with pthread_cancel when the client stops.
# Haywire's process callbacks are Python, and a thread cancelled inside Python hangs the program:
# stop the thread between cycles instead.
context.properties = {
    loop.cancel = false
}
"""
#: Where PipeWire keeps the configuration it ships, and where the system's overrides go.
SYSTEM_DIRS = (Path("/usr/share/pipewire"), Path("/etc/pipewire"))

_lock = threading.Lock()
_folder: Path | None = None
_tried = False


def use_own_config() -> Path | None:
    """Point this process's PipeWire at its own configuration, once; return the folder.

    Called before the first JACK client opens. ``None``, and nothing changed, off Linux and where
    no PipeWire JACK configuration is found (a JACK server without PipeWire, or PipeWire elsewhere):
    the clients then keep PipeWire's default.
    """
    global _folder, _tried
    with _lock:
        if _tried:
            return _folder
        _tried = True
        if not sys.platform.startswith("linux"):
            return None
        from haywire.api import library_storage_dir  # read now: tests redirect it

        root = library_storage_dir(__name__) / "pipewire"
        try:
            folder = build_config(config_sources(os.environ, root), root)
        except OSError:
            # Best effort: without its own configuration the program runs as before.
            logger.warning("could not write PipeWire's configuration for this program", exc_info=True)
            return None
        if folder is None:
            logger.debug("no PipeWire JACK configuration found: the JACK clients keep PipeWire's default")
            return None
        os.environ[CONFIG_DIR_VARIABLE] = str(folder)
        logger.info("PipeWire reads this program's configuration from %s (loop.cancel = false)", folder)
        _folder = folder
        return folder


def config_sources(environ: Mapping[str, str], own_root: Path) -> list[Path]:
    """Return the folders PipeWire reads its configuration from, the weakest first.

    A ``PIPEWIRE_CONFIG_DIR`` already set is the only one PipeWire reads, unless it is one of this
    library's own folders (a program started by this one): then the folders it was made from.
    """
    given = environ.get(CONFIG_DIR_VARIABLE)
    if given and not Path(given).is_relative_to(own_root):
        return [Path(given)]
    home = environ.get("XDG_CONFIG_HOME") or str(Path(environ.get("HOME", str(Path.home()))) / ".config")
    return [*SYSTEM_DIRS, Path(home) / "pipewire"]


def build_config(sources: Sequence[Path], root: Path) -> Path | None:
    """Make, or find made, the folder linking what PipeWire reads from ``sources``, plus ``DROP_IN``.

    Each ``*.conf`` and each ``*.conf.d/*.conf`` of a stronger folder replaces one of the same
    name in a weaker one, as PipeWire picks them. ``None`` without a ``jack.conf`` to link.
    """
    files: dict[str, Path] = {}
    for source in sources:
        if not source.is_dir():
            continue
        for entry in sorted(source.iterdir()):
            if entry.name.endswith(".conf.d") and entry.is_dir():
                for drop_in in sorted(entry.iterdir()):
                    if drop_in.name.endswith(".conf") and drop_in.is_file():
                        files[f"{entry.name}/{drop_in.name}"] = drop_in
            elif entry.name.endswith(".conf") and entry.is_file():
                files[entry.name] = entry
    if "jack.conf" not in files:
        return None
    files.pop(DROP_IN, None)
    digest = hashlib.sha256(DROP_IN_TEXT.encode())
    for name in sorted(files):
        digest.update(f"\0{name}\0{files[name]}".encode())
    folder = root / digest.hexdigest()[:16]
    if folder.is_dir():
        return folder
    making = root / f".{folder.name}.{os.getpid()}"
    shutil.rmtree(making, ignore_errors=True)
    for name, source in files.items():
        link = making / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(source)
    own = making / DROP_IN
    own.parent.mkdir(parents=True, exist_ok=True)
    own.write_text(DROP_IN_TEXT, encoding="utf-8")
    try:
        making.rename(folder)
    except OSError:
        # Another program made the same folder meanwhile: its is as good.
        shutil.rmtree(making, ignore_errors=True)
        if not folder.is_dir():
            raise
    return folder
