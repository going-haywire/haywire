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

On macOS, ``start`` runs as a launchd job of the user's GUI domain,
``haywire-studio-<folder>-<path hash>``, and waits for it, printing what it printed. The
studio is then not a descendant of the session: stopping a session's turn (T3 Code's Stop)
kills the turn's background tasks, and with them a studio its task started, even a detached
one. The job's plist is ``.haywire/studio-job.plist``, never in ``~/Library/LaunchAgents``,
so it does not come back at login; it carries the ``PATH`` and the folder, and sets
``AbandonProcessGroup`` so the studio outlives the job. ``.haywire/studio-job.json`` records
the studio the job started. After ``start`` it says whether the studio runs in the job, as
on Linux. ``stop`` also boots the job out; ``status`` names it.

Without systemd or launchd, or when either refuses (``start`` says so), the studio is a
detached process of the session.

Standard library only, like the other scripts here.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

UMBRELLA = "haywire-studio"
ACTIONS = ("start", "stop", "status")
FULL = "studio: the full studio, every library (the umbrella's haywire-studio)"
OWN = (
    "studio: this checkout's environment only; libraries from other repositories are missing "
    "(link the umbrella's bin/haywire-studio onto the PATH for the full studio)"
)
JOB_PLIST = ".haywire/studio-job.plist"
JOB_LOG = ".haywire/studio-job.log"
JOB_RECORD = ".haywire/studio-job.json"
JOB_WAIT = 1800.0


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


def job_label(root: Path) -> str:
    """The name of the launchd job the folder's studio runs in on macOS.

    Args:
        root: The checkout or worktree.

    Returns:
        ``haywire-studio-<folder>-<hash>``: the folder's name, with every character a unit
        name cannot hold as ``-``, and 8 hex digits of its full path, so two folders of the same
        name never share a job.
    """
    path = root.resolve()
    digest = hashlib.sha256(str(path).encode()).hexdigest()[:8]
    return f"haywire-studio-{re.sub(r'[^A-Za-z0-9_.-]', '-', path.name)}-{digest}"


def scope_unit(root: Path) -> str:
    """The name of the systemd scope the folder's studio runs in: ``job_label`` and ``.scope``."""
    return f"{job_label(root)}.scope"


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


def launchd_domain() -> str | None:
    """The user's launchd GUI domain, ``gui/<uid>``, or ``None`` off macOS or without ``launchctl``."""
    if sys.platform != "darwin" or shutil.which("launchctl") is None:
        return None
    return f"gui/{os.getuid()}"


def job_plist(label: str, argv: list[str], root: Path, path: str) -> dict[str, object]:
    """The plist of the transient job that runs ``argv`` once, leaving what it detaches running.

    Args:
        label: The job's name (``job_label``).
        argv: The start command; its program is looked up on ``path`` (launchd does not).
        root: The checkout or worktree, the job's working folder.
        path: The ``PATH`` the job runs with.

    Returns:
        The plist as a dictionary, for ``plistlib``.
    """
    program = shutil.which(argv[0], path=path) or argv[0]
    log = str(root / JOB_LOG)
    return {
        "Label": label,
        "ProgramArguments": [program, *argv[1:]],
        "WorkingDirectory": str(root),
        "EnvironmentVariables": {"PATH": path},
        "AbandonProcessGroup": True,
        "RunAtLoad": True,
        "StandardOutPath": log,
        "StandardErrorPath": log,
    }


def job_state(domain: str, label: str) -> tuple[str, int | None] | None:
    """The state of the job and its last exit code, or ``None`` when it is not loaded.

    Args:
        domain: The launchd domain (``launchd_domain``).
        label: The job's name.

    Returns:
        ``("running", None)``, ``("not running", <code>)`` and the like, read from
        ``launchctl print``; the code is ``None`` until the job has exited once.
    """
    try:
        result = subprocess.run(
            ["launchctl", "print", f"{domain}/{label}"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    state = re.search(r"^\tstate = (.+)$", result.stdout, re.MULTILINE)
    if result.returncode != 0 or state is None:
        return None
    code = re.search(r"^\tlast exit code = (-?\d+)", result.stdout, re.MULTILINE)
    return state.group(1).strip(), int(code.group(1)) if code else None


def bootout(domain: str, label: str) -> None:
    """Remove the job from launchd; the studio it left running keeps running."""
    subprocess.run(
        ["launchctl", "bootout", f"{domain}/{label}"], capture_output=True, timeout=30, check=False
    )


def studio_pid(root: Path) -> int | None:
    """The pid of the folder's studio when it runs, from ``.haywire/studio.json``."""
    try:
        pid = int(json.loads((root / ".haywire" / "studio.json").read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        os.kill(pid, 0)
    except PermissionError:
        return pid
    except OSError:
        return None
    return pid


def studio_in_job(root: Path, label: str) -> bool:
    """Whether the folder's running studio is the one the job ``label`` started."""
    pid = studio_pid(root)
    try:
        record = json.loads((root / JOB_RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return pid is not None and isinstance(record, dict) and record == {"label": label, "pid": pid}


def run_job(root: Path, argv: list[str], label: str, domain: str) -> int | None:
    """Run ``argv`` as the launchd job ``label`` and wait for it, printing its output.

    Args:
        root: The checkout or worktree.
        argv: The start command.
        label: The job's name.
        domain: The launchd domain.

    Returns:
        The job's exit code, 1 when it did not end within ``JOB_WAIT`` seconds or vanished, or
        ``None`` when launchd refused it, so nothing ran.
    """
    plist, log = root / JOB_PLIST, root / JOB_LOG
    plist.parent.mkdir(parents=True, exist_ok=True)
    plist.write_bytes(plistlib.dumps(job_plist(label, argv, root, os.environ.get("PATH", ""))))
    log.write_text("", encoding="utf-8")
    (root / JOB_RECORD).unlink(missing_ok=True)
    bootout(domain, label)  # a job an earlier start left loaded holds the name
    loaded = subprocess.run(
        ["launchctl", "bootstrap", domain, str(plist)], capture_output=True, timeout=30, check=False
    )
    if loaded.returncode != 0:
        return None
    shown = 0
    deadline = time.monotonic() + JOB_WAIT
    while True:
        state = job_state(domain, label)
        with contextlib.suppress(OSError), log.open("rb") as out:
            out.seek(shown)
            new = out.read()
            shown += len(new)
            sys.stdout.write(new.decode(errors="replace"))
            sys.stdout.flush()
        if state is None:
            return 1
        if state[0] != "running" and state[1] is not None:
            return state[1]
        if time.monotonic() > deadline:
            print(f"studio.py: the launchd job {label} did not end within {JOB_WAIT:.0f} s")
            return 1
        time.sleep(0.5)


def start_in_job(root: Path, argv: list[str], note: str, label: str, domain: str) -> int:
    """Run ``argv`` (a ``start``) as the folder's launchd job, unless a studio already runs.

    Args:
        root: The checkout or worktree.
        argv: The start command (``command``).
        note: The line saying which studio starts.
        label: The folder's job (``job_label``).
        domain: The launchd domain (``launchd_domain``).

    Returns:
        The command's exit code, or 1 when the studio's interpreter is gone.
    """
    print(note, flush=True)
    launched = studio_pid(root) is None
    code = run_job(root, argv, label, domain) if launched else None
    if code is None:
        if launched:
            print("studio: launchd refused the job; the studio is a detached process of this session")
        code = subprocess.run(argv, cwd=root).returncode
    elif code == 0 and (pid := studio_pid(root)) is not None:
        (root / JOB_RECORD).write_text(json.dumps({"label": label, "pid": pid}), encoding="utf-8")
    if code != 0:
        return code
    gone = gone_environment(root)
    if gone is not None:
        print(
            f"studio.py: the studio runs from an environment that no longer exists ({gone}); "
            "whatever runs its interpreter later fails. Stop it and start it again."
        )
        return 1
    if studio_in_job(root, label):
        print(f"studio: runs as a launchd job of its own, {label}, so it outlives this session")
    elif not launched:
        print(
            f"studio.py: this studio runs outside its launchd job {label} (it was started another "
            "way), so stopping the session that started it can stop it. To keep it, stop it and "
            "start it again."
        )
    return code


def job_line(root: Path, label: str, loaded: bool) -> str | None:
    """The ``status`` line about the folder's launchd job, or ``None`` when there is nothing to say.

    Args:
        root: The checkout or worktree.
        label: The job's name.
        loaded: Whether launchd has the job loaded.
    """
    if loaded and studio_in_job(root, label):
        return f"Job:    {label}; the studio outlives the session that started it"
    if studio_pid(root) is not None:
        return "Job:    none; the studio runs outside a launchd job and can stop with its session"
    if loaded:
        return f"Job:    {label} is loaded without the studio; 'studio.py stop' boots it out"
    return None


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


def job_main(root: Path, action: str, argv: list[str], note: str, domain: str) -> int:
    """``main`` on macOS: ``action`` with the folder's launchd job.

    Args:
        root: The checkout or worktree.
        action: One of ``ACTIONS``.
        argv: Its command (``command``).
        note: For ``start``, the line saying which studio starts.
        domain: The launchd domain.

    Returns:
        The command's exit code.
    """
    label = job_label(root)
    if action == "start":
        return start_in_job(root, argv, note, label, domain)
    code = subprocess.run(argv, cwd=root).returncode
    loaded = job_state(domain, label) is not None
    if action == "stop" and code == 0:
        if loaded:
            bootout(domain, label)
        (root / JOB_RECORD).unlink(missing_ok=True)
    if action == "status":
        line = job_line(root, label, loaded)
        if line:
            print(line)
    return code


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
    domain = launchd_domain()
    if domain is not None:
        return job_main(folder, argv[0], argv_, note or "", domain)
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
