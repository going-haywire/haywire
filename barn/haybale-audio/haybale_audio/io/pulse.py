"""Reviving a device through PipeWire's Pulse layer: ``pactl suspend-source`` (or ``-sink``), 1 then 0.

After a USB device is plugged in again, PipeWire can leave it running no cycle; suspending and
resuming it revives it (``.insights/project_portaudio_jack_on_pipewire.md``). JACK names a device by
its description ("HyperX Virtual Surround Sound Analog Stereo"), ``pactl`` by its node name
(``alsa_input.usb-…analog-stereo``): ``pactl list sources`` (or ``sinks``) gives both. These two
commands are the only ones run, and only for a device whose Line is open and silent.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from collections.abc import Callable

from haybale_audio.io.devices import Kind
from haywire.api import Refusal

logger = logging.getLogger(__name__)

PACTL = "pactl"
#: Seconds a ``pactl`` call may take before the revive gives up.
PACTL_TIMEOUT_S = 5.0
#: Seconds the device stays suspended before it is resumed: long enough for the card to close.
SUSPENDED_S = 0.3

#: Runs ``pactl`` with the arguments given and returns what it printed.
#: Raises ``Refusal`` with the reason when it cannot run or fails.
Run = Callable[[list[str]], str]


def run_pactl(args: list[str]) -> str:
    """Run ``pactl`` with ``args`` in the C locale, so its labels read the same on every system.

    Raises:
        Refusal: ``pactl`` is not installed, does not answer in time, or fails (no Pulse server).
    """
    try:
        done = subprocess.run(
            [PACTL, *args],
            capture_output=True,
            text=True,
            timeout=PACTL_TIMEOUT_S,
            env={**os.environ, "LC_ALL": "C"},
            check=False,
        )
    except FileNotFoundError as exc:
        raise Refusal("pactl is not installed (PipeWire's pipewire-pulse, or PulseAudio's tools)") from exc
    except subprocess.TimeoutExpired as exc:
        raise Refusal(f"pactl did not answer within {PACTL_TIMEOUT_S:g} s") from exc
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise Refusal(f"pactl {args[0]} failed: {said[-1] if said else f'exit status {done.returncode}'}")
    return done.stdout


def _node(kind: Kind) -> str:
    return "source" if kind == "input" else "sink"


def pulse_name(kind: Kind, description: str, run: Run = run_pactl) -> str:
    """The Pulse name of the ``kind`` device JACK calls ``description``.

    Raises:
        Refusal: ``pactl`` fails, or lists no such device, or two of them (never a guess).
    """
    node = _node(kind)
    names = [name for name, said in _listed(run(["list", f"{node}s"])) if said == description]
    if not names:
        raise Refusal(f"PipeWire's Pulse layer lists no {node} named '{description}'")
    if len(names) > 1:
        raise Refusal(f"PipeWire's Pulse layer lists {len(names)} {node}s named '{description}'")
    return names[0]


def _listed(text: str) -> list[tuple[str, str]]:
    """The (name, description) of each device ``pactl list sources`` (or ``sinks``) printed."""
    found: list[tuple[str, str]] = []
    name: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if raw[:1] not in (" ", "\t") and line:  # "Source #71": the next device
            name = None
        elif line.startswith("Name: "):
            name = line[len("Name: ") :]
        elif line.startswith("Description: ") and name is not None:
            found.append((name, line[len("Description: ") :]))
            name = None
    return found


def suspend_and_resume(kind: Kind, description: str, run: Run = run_pactl) -> None:
    """Suspend the ``kind`` device JACK calls ``description``, then resume it.

    Raises:
        Refusal: Why it could not (``pactl`` missing or failing, the device not listed).
    """
    node = _node(kind)
    name = pulse_name(kind, description, run)
    logger.info("Reviving the %s %s (%s): suspend, then resume", node, name, description)
    run([f"suspend-{node}", name, "1"])
    try:
        time.sleep(SUSPENDED_S)
    finally:
        run([f"suspend-{node}", name, "0"])
