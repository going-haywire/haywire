#!/usr/bin/env python3
"""Start, stop or report the studio of the checkout or worktree you are in.

One rule for core and the org libraries, for people, agents and every orchestrator. In core:

    python3 dev/scripts/studio.py start [options of haywire studio start, e.g. --browser]
    python3 dev/scripts/studio.py stop
    python3 dev/scripts/studio.py status

In an org library, through core beside it (the worktree setup links it beside a worktree):

    python3 ../haywire-repo/dev/scripts/studio.py start

``start`` runs the full studio, every library of every repository, when the umbrella's
``haywire-studio`` is on the ``PATH`` (ADR 0081: in a worktree its own packages replace the
umbrella's copies for the run). Without it, the studio runs from the checkout's own
environment: core, or core and this library, with the libraries of other repositories
missing. It prints which of the two it started. ``stop`` and ``status`` read the folder's
studio files, so the checkout's own environment serves them either way.

After ``start`` it checks the interpreter the studio recorded in ``.haywire/studio.json``:
a studio that outlived the environment it was started from looks healthy, but
whatever later runs its ``sys.executable`` fails, so ``start`` fails and names the folder.

On Linux with systemd's user manager, ``start`` runs in a scope of its own,
``haywire-studio-<folder>-<path hash>.scope``, beside the session's rather than inside it:
an orchestrator that stops the session's scope (T3 Code does, about 30 minutes after a
turn) would otherwise stop the studio with it. After ``start`` it says whether the studio
runs in that scope; a studio started another way does not, and stops with its session.
``stop`` also stops the scope, with whatever the studio left in it; ``status`` names it.
Without systemd (macOS, no user manager), or when the manager cannot start a scope, the
studio is a detached process of the session.

Standard library only, like the other scripts here.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

UMBRELLA = "haywire-studio"
ACTIONS = ("start", "stop", "status")
FULL = "studio: the full studio, every library (the umbrella's haywire-studio)"
OWN = (
    "studio: this checkout's environment only; libraries from other repositories are missing "
    "(link the umbrella's bin/haywire-studio onto the PATH for the full studio)"
)


def command(action: str, args: list[str], umbrella: str | None) -> tuple[list[str], str | None]:
    """The command that runs ``action`` and the line saying which studio ``start`` starts.

    Args:
        action: One of ``ACTIONS``.
        args: Further arguments for ``haywire studio <action>``.
        umbrella: The path of ``haywire-studio`` when it is on the ``PATH``, else ``None``.

    Returns:
        The argv, and for ``start`` the line to print first (``None`` for the others).
    """
    own = ["uv", "run", "--frozen", "haywire", "studio", action, *args]
    if action != "start":
        return own, None
    if umbrella is not None:
        return [umbrella, "studio", action, *args], FULL
    return own, OWN


def scope_unit(root: Path) -> str:
    """The name of the systemd scope the folder's studio runs in.

    Args:
        root: The checkout or worktree.

    Returns:
        ``haywire-studio-<folder>-<hash>.scope``: the folder's name, with every character a unit
        name cannot hold as ``-``, and 8 hex digits of its full path, so two folders of the same
        name never share a scope.
    """
    path = root.resolve()
    digest = hashlib.sha256(str(path).encode()).hexdigest()[:8]
    return f"haywire-studio-{re.sub(r'[^A-Za-z0-9_.-]', '-', path.name)}-{digest}.scope"


def in_scope(argv: list[str], unit: str) -> list[str]:
    """``argv`` run in a transient scope of the user's manager, removed with its last process.

    Args:
        argv: The command; it runs in the foreground, with this process's environment.
        unit: The scope's name (``scope_unit``).

    Returns:
        The ``systemd-run`` command.
    """
    return ["systemd-run", "--user", "--scope", "--collect", "--quiet", f"--unit={unit}", "--", *argv]


def scope_state(unit: str) -> str | None:
    """The ``ActiveState`` of ``unit``, or ``None`` when there is no systemd user manager.

    Args:
        unit: The scope's name.

    Returns:
        ``"active"``, ``"inactive"`` (also for a unit that does not exist) and the like, or
        ``None`` off Linux, without ``systemd-run``, or when the user manager does not answer.
    """
    if not sys.platform.startswith("linux") or shutil.which("systemd-run") is None:
        return None
    try:
        result = subprocess.run(
            ["systemctl", "--user", "show", "--property=ActiveState", "--value", unit],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    state = result.stdout.strip()
    return state if result.returncode == 0 and state else None


def can_scope() -> bool:
    """Whether the user manager starts a transient scope here, tried with ``true``.

    A manager that answers can still refuse one (no cgroup delegation, a container).
    """
    try:
        probe = subprocess.run(
            ["systemd-run", "--user", "--scope", "--collect", "--quiet", "--", "true"],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return probe.returncode == 0


def studio_cgroups(root: Path) -> list[str]:
    """The cgroups of the folder's studio processes that still run.

    Args:
        root: The checkout or worktree; the pids are those in ``.haywire/studio.json`` (the
            studio's own record) and ``.haywire/studio.pid`` (what ``start`` launched, written
            before the studio records itself).

    Returns:
        One cgroup path (``/user.slice/…/<unit>``) per running pid, none when nothing runs.
    """
    haywire = root / ".haywire"
    pids: set[int] = set()
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        pids.add(int(json.loads((haywire / "studio.json").read_text(encoding="utf-8"))["pid"]))
    with contextlib.suppress(OSError, ValueError):
        pids.add(int((haywire / "studio.pid").read_text(encoding="utf-8").strip()))
    found = []
    for pid in sorted(pids):
        try:
            text = Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8")
        except OSError:
            continue
        found += [line[3:] for line in text.splitlines() if line.startswith("0::")]
    return found


def studio_in_scope(root: Path, unit: str) -> bool:
    """Whether a studio process of the folder runs in ``unit``."""
    return any(cgroup.endswith(f"/{unit}") for cgroup in studio_cgroups(root))


def stop_scope(unit: str) -> None:
    """Stop ``unit`` and everything still in it."""
    subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=120, check=False)


def scope_line(root: Path, unit: str, state: str) -> str | None:
    """The ``status`` line about the folder's scope, or ``None`` when there is nothing to say.

    Args:
        root: The checkout or worktree.
        unit: The scope's name.
        state: Its ``ActiveState``.
    """
    if studio_in_scope(root, unit):
        return f"Scope:  {unit}; the studio outlives the session that started it"
    if state == "active":
        return f"Scope:  {unit} runs without the studio; 'studio.py stop' stops it"
    cgroups = studio_cgroups(root)
    if cgroups:
        return f"Scope:  none; the studio runs in {cgroups[0].rsplit('/', 1)[-1]} and stops with it"
    return None


def start(root: Path, argv: list[str], note: str, unit: str) -> int:
    """Run ``argv`` (a ``start``) in the folder's scope when systemd can start one.

    Args:
        root: The checkout or worktree.
        argv: The start command (``command``).
        note: The line saying which studio starts.
        unit: The folder's scope (``scope_unit``).

    Returns:
        The command's exit code, or 1 when the studio's interpreter is gone.
    """
    state = scope_state(unit)
    scoped = state is not None and can_scope()
    if state is not None and not scoped:
        note += "\nstudio: systemd cannot start a scope here; the studio stops with this session"
    if scoped and state == "active" and not studio_in_scope(root, unit):
        stop_scope(unit)  # what a studio that died left in it, so the name is free
        state = scope_state(unit)
    if scoped and state != "active":
        argv = in_scope(argv, unit)
    print(note, flush=True)
    code = subprocess.run(argv, cwd=root).returncode
    if code != 0:
        return code
    gone = gone_environment(root)
    if gone is not None:
        print(
            f"studio.py: the studio runs from an environment that no longer exists ({gone}); "
            "whatever runs its interpreter later fails. Stop it and start it again."
        )
        return 1
    if scoped and studio_in_scope(root, unit):
        print(f"studio: runs in a scope of its own, {unit}, so it outlives this session")
    elif scoped:
        print(
            f"studio.py: this studio runs outside its scope {unit} (it was started another way), "
            "so it stops with the session that started it. To keep it, stop it and start it again."
        )
    return code


def gone_environment(root: Path) -> Path | None:
    """The environment the folder's studio runs from, when it no longer exists.

    Args:
        root: The checkout or worktree whose ``.haywire/studio.json`` is read.

    Returns:
        The environment's folder (two levels above the recorded interpreter), or ``None``
        when the interpreter exists or the sidecar records none (an older studio, or none).
    """
    try:
        ident = json.loads((root / ".haywire" / "studio.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    executable = ident.get("executable") if isinstance(ident, dict) else None
    if not isinstance(executable, str) or not executable or Path(executable).exists():
        return None
    return Path(executable).parent.parent


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ACTIONS:
        print(f"usage: studio.py {{{'|'.join(ACTIONS)}}} [options of haywire studio]")
        return 2
    try:
        root = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], check=True, capture_output=True, text=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        print("studio.py: run it inside a haywire or haybale checkout or worktree.")
        return 1
    folder = Path(root)
    argv_, note = command(argv[0], argv[1:], shutil.which(UMBRELLA))
    unit = scope_unit(folder)
    if argv[0] == "start":
        return start(folder, argv_, note or "", unit)
    code = subprocess.run(argv_, cwd=folder).returncode
    state = scope_state(unit)
    if argv[0] == "stop" and code == 0 and state == "active":
        stop_scope(unit)
    if argv[0] == "status" and state is not None:
        line = scope_line(folder, unit, state)
        if line:
            print(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
