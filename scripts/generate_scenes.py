"""Generate the studio pictures the docs show, one PNG per scene, under ``docs/images/scenes/``.

Starts a studio of this environment in a scratch project with a scratch ``HOME`` (so no global
setting, theme or authentication applies), runs every scene of ``scripts/scenes.py`` once in a
headless Chromium (1280×800, device scale 2), and writes ``<scene>.png``. A scene waits only on
the studio's readiness marks (``data-hw-synced``, ``data-hw-fit-done``) and clicks only by
``data-testid``. A scene's numbered callouts are drawn into the page just before its capture.
The run fails when a step fails, or when the studio's error ledger logs an
error during a scene. The pictures are never committed: the docs CI job runs this script before
it builds (ADR 0098). Only CI's Linux runner makes the pictures that ship; a local run is a
preview. The design: ``workbench/plans/2026-12-06-ui-by-script.md``.

``--check`` starts nothing and fails when a scene is linked from no page, or when a page links
a picture under ``images/scenes/`` that no scene makes.

    uv run python scripts/generate_scenes.py [--only NAME ...] [--out DIR] [--check]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path

from anyio.from_thread import start_blocking_portal
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

# scripts/ is on sys.path when run as a script, not the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from haywire_studio.cli.studiocmd import free_port
from scripts.scenes import SCENES, Scene, SceneError, Studio, draw_callouts, settle

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_ROOT = REPO_ROOT / "docs"
#: Where the pictures go. Gitignored and rewritten whole by a full run.
OUT_DIR = DOCS_ROOT / "images" / "scenes"

#: A link to a scene picture from a page anywhere under docs/.
_SCENE_LINK = re.compile(r"\]\((?:\.\./)*images/scenes/([A-Za-z0-9_-]+)\.png\)")

#: The scratch project's settings: the minimap is an overlay that would cover nodes.
_SCRATCH_SETTINGS = {"ui": {"minimap": {"enabled": {"value": False}}}}


def linked_scenes() -> dict[str, list[Path]]:
    """Return every scene name a page under ``docs/`` links, with the pages that link it."""
    links: dict[str, list[Path]] = {}
    for page in sorted(DOCS_ROOT.rglob("*.md")):
        for name in _SCENE_LINK.findall(page.read_text(encoding="utf-8")):
            links.setdefault(name, []).append(page.relative_to(REPO_ROOT))
    return links


def check() -> int:
    """Report scenes no page links and pictures no scene makes; return the exit code."""
    declared = {scene.name for scene in SCENES}
    links = linked_scenes()
    failures = 0
    for name in sorted(declared - links.keys()):
        print(f"scene {name!r} is linked from no page (docs/**/*.md → images/scenes/{name}.png)")
        failures += 1
    for name in sorted(links.keys() - declared):
        pages = ", ".join(str(p) for p in links[name])
        print(f"images/scenes/{name}.png is linked from {pages}, but no scene in scripts/scenes.py makes it")
        failures += 1
    if failures:
        return 1
    print(f"{len(declared)} scenes, each linked from a page")
    return 0


def _haywire(home: Path, project: Path, action: str) -> subprocess.CompletedProcess[str]:
    """Run ``haywire studio <action>`` for the scratch project, under the scratch ``HOME``."""
    command = [str(Path(sys.executable).with_name("haywire")), "studio", "--project", str(project), action]
    env = {**os.environ, "HOME": str(home)}
    return subprocess.run(command, env=env, capture_output=True, text=True, check=False)


def _start_studio(scratch: Path) -> tuple[Path, Path, str]:
    """Start a studio in a scratch project under ``scratch``; return its HOME, project and URL.

    Raises:
        SceneError: the studio did not start.
    """
    home, project = scratch / "home", scratch / "project"
    home.mkdir()
    (project / ".haywire").mkdir(parents=True)
    settings = {**_SCRATCH_SETTINGS, "network": {"port": {"value": free_port()}}}
    (project / ".haywire" / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")
    began = time.monotonic()
    started = _haywire(home, project, "start")
    if started.returncode != 0:
        raise SceneError(f"the scratch studio did not start:\n{started.stdout}{started.stderr}")
    port = json.loads((project / ".haywire" / "studio.json").read_text(encoding="utf-8"))["port"]
    print(f"studio up in {time.monotonic() - began:.1f} s on port {port}")
    return home, project, f"http://127.0.0.1:{port}"


def _capture(studio: Studio, scene: Scene, out: Path) -> Path:
    """Run one scene and write its picture; return the file.

    Raises:
        SceneError: a step failed or the studio logged an error during the scene.
    """
    cursor = studio.error_cursor()
    shot = scene.run(studio)
    settle(shot.page)
    draw_callouts(shot.page, shot.callouts)
    path = out / f"{scene.name}.png"
    options = {"path": str(path), "animations": "disabled", "caret": "hide"}
    if shot.selector is None:
        shot.page.screenshot(**options)  # type: ignore[arg-type]  # the literals match the overloads
    else:
        shot.page.locator(shot.selector).screenshot(**options)  # type: ignore[arg-type]  # as above
    if shot.after is not None:
        shot.after()
    errors = studio.errors_since(cursor)
    if errors:
        raise SceneError(
            f"the studio logged {len(errors)} error(s) during {scene.name!r}: {json.dumps(errors)[:2000]}"
        )
    return path


def generate(scenes: list[Scene], out: Path, *, whole: bool) -> int:
    """Start a scratch studio, capture ``scenes`` into ``out`` and stop it; return the exit code."""
    began = time.monotonic()
    if whole and out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="haywire-scenes-") as tmp:
        home, project, url = _start_studio(Path(tmp))
        failure = None
        try:
            with start_blocking_portal() as portal, sync_playwright() as pw, ExitStack() as stack:
                browser = pw.chromium.launch()
                stack.callback(browser.close)
                studio = Studio(url, project, portal, browser, stack)
                for scene in scenes:
                    scene_began = time.monotonic()
                    try:
                        path = _capture(studio, scene, out)
                    except (SceneError, PlaywrightError) as exc:
                        # Caught here, inside the portal, so the MCP client's task group does not wrap it.
                        failure = f"scene {scene.name!r}: {exc}"
                        if studio.last_page is not None and not studio.last_page.is_closed():
                            studio.last_page.screenshot(path=str(out / f"{scene.name}.failed.png"))
                            failure += f"\nthe page where it stopped: {scene.name}.failed.png"
                        break
                    size = path.stat().st_size / 1024
                    print(f"  {scene.name}: {time.monotonic() - scene_began:.1f} s, {size:.0f} KiB")
        finally:
            _haywire(home, project, "stop")
        if failure is not None:
            log = (project / ".haywire" / "studio.log").read_text(encoding="utf-8", errors="replace")
            print(f"error: {failure}\nlast lines of the studio log:\n{log[-3000:]}", file=sys.stderr)
            return 1
    print(f"{len(scenes)} scenes in {time.monotonic() - began:.1f} s → {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check", action="store_true", help="Check that pages and scenes match; start nothing."
    )
    parser.add_argument(
        "--only", action="append", default=[], metavar="NAME", help="Capture only this scene (repeatable)."
    )
    parser.add_argument(
        "--out", type=Path, default=OUT_DIR, help="Where the pictures go (default: %(default)s)."
    )
    args = parser.parse_args()
    if args.check:
        return check()
    known = {scene.name: scene for scene in SCENES}
    unknown = [name for name in args.only if name not in known]
    if unknown:
        parser.error(f"no such scene: {', '.join(unknown)} (scenes: {', '.join(known)})")
    scenes = [known[name] for name in args.only] if args.only else list(SCENES)
    return generate(scenes, args.out.resolve(), whole=not args.only and args.out.resolve() == OUT_DIR)


if __name__ == "__main__":
    sys.exit(main())
