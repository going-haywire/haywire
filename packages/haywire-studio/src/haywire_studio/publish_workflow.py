"""The CI files ``haywire init`` writes so a tag push can publish to PyPI.

Two files: ``.github/workflows/publish.yml`` and the planner it calls,
``.github/publish_plan.py``. The workflow is always present. Its first job runs
the planner, which reads ``[tool.haywire.marketstall] distribute`` from the root
``pyproject.toml`` and ends the run green without publishing unless it is
``"pypi"``. A git-distributed project therefore carries the workflow at no cost
and switches to PyPI by changing one line.

The build and publish jobs run once per ``barn/*`` library. Each library is its
own PyPI project and needs its own pending publisher; all of them share the same
owner, repository, workflow name and environment.

A library is built from its own ``barn/<name>`` directory, which works whatever the
root looks like. The root's tests run first only when the root can resolve its own
dependencies on a runner. A ``--dev`` project cannot: its ``[tool.uv.sources]`` link
to a haywire checkout by path, and that checkout does not exist in CI. The planner
detects such a root and the workflow skips the tests for it.
"""

from __future__ import annotations

PLAN_SCRIPT_PATH = ".github/publish_plan.py"
WORKFLOW_PATH = ".github/workflows/publish.yml"

PLAN_SCRIPT = '''\
"""Decide what publish.yml does. Standard library only; reads the checked-out project.

Writes ``enabled``, ``matrix``, ``standalone`` and ``tag`` to $GITHUB_OUTPUT. ``tag`` is set
only for a push to the default branch that releases a version without a tag: the workflow
then creates it. Such a push changed the libraries' versions (a merged release PR), or kept
them and pinned marketstall.toml to the untagged version (a merged first-release PR, which
publishes the version already declared). Exits 1, with a message, when
publishing was requested but the run cannot be trusted to publish the right thing.
"""

import json
import os
import pathlib
import subprocess
import sys
import tomllib


def emit(enabled, matrix, standalone, tag=""):
    line = (
        f"enabled={'true' if enabled else 'false'}\\n"
        f"matrix={json.dumps(matrix)}\\n"
        f"standalone={'true' if standalone else 'false'}\\n"
        f"tag={tag}\\n"
    )
    target = os.environ.get("GITHUB_OUTPUT")
    if target:
        with open(target, "a") as handle:
            handle.write(line)
    print(line, end="")


def fail(message):
    print(f"::error::{message}")
    sys.exit(1)


root = pathlib.Path(".")
config = tomllib.loads((root / "pyproject.toml").read_text())


def leaves_the_checkout(path):
    target = pathlib.Path(path)
    target = target if target.is_absolute() else root / target
    try:
        target.resolve().relative_to(root.resolve())
    except ValueError:
        return True
    return False


# A root that links to something outside this checkout (a --dev project's haywire
# checkout) cannot be installed on a runner, so its tests cannot run there.
sources = config.get("tool", {}).get("uv", {}).get("sources", {})
standalone = not any(
    isinstance(source, dict) and "path" in source and leaves_the_checkout(source["path"])
    for source in sources.values()
)
distribute = config.get("tool", {}).get("haywire", {}).get("marketstall", {}).get("distribute", "git")

if distribute != "pypi":
    print(f"distribute = {distribute!r}: nothing to publish to PyPI.")
    emit(False, [], standalone)
    sys.exit(0)

ref_type = os.environ.get("GITHUB_REF_TYPE")
# A push to the default branch publishes when it changed the versions (a merged release PR).
on_default_branch = os.environ.get("GITHUB_EVENT_NAME") == "push" and ref_type == "branch"
if on_default_branch and os.environ.get("GITHUB_REF_NAME") != os.environ.get("DEFAULT_BRANCH"):
    print("A push to a branch other than the default branch: nothing to publish.")
    emit(False, [], standalone)
    sys.exit(0)
if ref_type != "tag" and not on_default_branch:
    fail("Publishing runs on a version tag only. Retry with: gh workflow run publish.yml --ref vX.Y.Z")

libraries = []
for directory in sorted((root / "barn").glob("*")):
    manifest = directory / "pyproject.toml"
    if directory.is_symlink() or not manifest.is_file():
        continue
    project = tomllib.loads(manifest.read_text())["project"]
    libraries.append({"dist": project["name"], "version": project["version"], "path": directory.as_posix()})

if not libraries:
    fail("No library under barn/ to publish.")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True)


def marketstall_refs(revision):
    """The set of refs the marketstall rows name at *revision*; empty without a marketstall."""
    shown = git("show", f"{revision}:marketstall.toml")
    if shown.returncode != 0:
        return set()
    try:
        rows = tomllib.loads(shown.stdout).get("haybales", [])
    except tomllib.TOMLDecodeError:
        return set()
    return {row.get("ref", "") for row in rows if isinstance(row, dict)}


if on_default_branch:
    versions = {item["version"] for item in libraries}
    before = os.environ.get("BEFORE_SHA", "")
    if len(versions) != 1 or not before.strip("0"):
        print("No single new version to release in this push.")
        emit(False, [], standalone)
        sys.exit(0)
    tag = f"v{versions.pop()}"
    earlier = set()
    for item in libraries:
        old = git("show", f"{before}:{item['path']}/pyproject.toml")
        if old.returncode == 0:
            earlier.add((item["dist"], tomllib.loads(old.stdout)["project"]["version"]))
    # share pins every marketstall row to the tag it releases; a first release keeps the version.
    first_release = marketstall_refs("HEAD") == {tag} and marketstall_refs(before) != {tag}
    if earlier == {(item["dist"], item["version"]) for item in libraries} and not first_release:
        print("The versions did not change in this push: nothing to release.")
        emit(False, [], standalone)
        sys.exit(0)
    if git("rev-parse", "--verify", "--quiet", f"refs/tags/{tag}").returncode == 0:
        print(f"{tag} is already tagged: nothing to release.")
        emit(False, [], standalone)
        sys.exit(0)
    emit(True, libraries, standalone, tag)
    sys.exit(0)

tag = os.environ.get("GITHUB_REF_NAME", "")
wrong = [item for item in libraries if tag != f"v{item['version']}"]
if wrong:
    names = ", ".join(f"{item['dist']} {item['version']}" for item in wrong)
    fail(f"Tag {tag} does not match the committed version of: {names}. Nothing was uploaded.")

emit(True, libraries, standalone)
'''

WORKFLOW = """\
name: Publish

# Publishes every barn/* library to PyPI on a version tag, when the root
# pyproject.toml declares  [tool.haywire.marketstall] distribute = "pypi".
# With any other value the run ends green without publishing.
# A push to the default branch that changes the versions (the merge of a release PR),
# or that pins marketstall.toml to an untagged version (the merge of a first-release PR),
# tests, builds, tags the merge commit and publishes in this one run.
# To retry a failed run: gh workflow run publish.yml --ref vX.Y.Z
# Every action is pinned to a commit, its version in the comment.

on:
  push:
    tags:
      - 'v*.*.*'
    branches:
      - main
      - master
  workflow_dispatch:

env:
  PYTHON_VERSION: '3.12'

jobs:
  guard:
    name: Plan
    runs-on: ubuntu-latest
    outputs:
      enabled: ${{ steps.plan.outputs.enabled }}
      matrix: ${{ steps.plan.outputs.matrix }}
      standalone: ${{ steps.plan.outputs.standalone }}
      tag: ${{ steps.plan.outputs.tag }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0
      - name: Decide what to publish
        id: plan
        env:
          DEFAULT_BRANCH: ${{ github.event.repository.default_branch }}
          BEFORE_SHA: ${{ github.event.before }}
        run: python3 .github/publish_plan.py

  build:
    name: Build ${{ matrix.lib.dist }}
    needs: guard
    if: needs.guard.outputs.enabled == 'true'
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        lib: ${{ fromJSON(needs.guard.outputs.matrix) }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2 # v10.3.3
        with:
          enable-cache: true
      - run: uv python install ${{ env.PYTHON_VERSION }}
      # The tests need a root that resolves its own dependencies. A --dev project's root
      # links to a haywire checkout by path, which a runner does not have: run them locally.
      - name: Run tests
        if: needs.guard.outputs.standalone == 'true' && hashFiles('tests/**') != ''
        run: |
          uv sync --frozen
          uv run --frozen pytest -q
      - name: Build wheel and sdist
        working-directory: ${{ matrix.lib.path }}
        run: uv build --out-dir "${GITHUB_WORKSPACE}/dist"
      - uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2
        with:
          name: dist-${{ matrix.lib.dist }}
          path: dist/
          if-no-files-found: error

  # A clean environment resolves every dependency from PyPI, as a consumer's install does;
  # the project's path sources and lock play no part. The wheels go in together, so
  # libraries released side by side find each other.
  smoke:
    name: Install and load the wheels
    needs: [guard, build]
    if: needs.guard.outputs.enabled == 'true'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          pattern: dist-*
          path: dist/
          merge-multiple: true
      - uses: astral-sh/setup-uv@68559e99cc807c1eb7e9238fd43a15bba460eec2 # v10.3.3
      - name: Install the wheels
        run: |
          uv venv --python "$PYTHON_VERSION" "$RUNNER_TEMP/smoke"
          VIRTUAL_ENV="$RUNNER_TEMP/smoke" uv pip install dist/*.whl
      - name: Load every library as the studio does
        env:
          MATRIX: ${{ needs.guard.outputs.matrix }}
        run: |
          "$RUNNER_TEMP/smoke/bin/python" - <<'PY'
          import importlib.metadata
          import json
          import os

          for lib in json.loads(os.environ["MATRIX"]):
              dist = importlib.metadata.distribution(lib["dist"])
              points = [ep for ep in dist.entry_points if ep.group == "haywire.libraries"]
              if not points:
                  raise SystemExit(f"{lib['dist']} declares no haywire.libraries entry point")
              for point in points:
                  point.load()
                  print(f"{lib['dist']}: loaded {point.name} = {point.value}")
          PY

  tag:
    name: Tag ${{ needs.guard.outputs.tag }}
    needs: [guard, build, smoke]
    if: needs.guard.outputs.enabled == 'true' && needs.guard.outputs.tag != ''
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - name: Tag the merge commit
        env:
          TAG: ${{ needs.guard.outputs.tag }}
        run: |
          git tag "$TAG" "$GITHUB_SHA"
          git push origin "refs/tags/$TAG"

  publish:
    name: Publish ${{ matrix.lib.dist }}
    needs: [guard, build, smoke, tag]
    if: >-
      ${{ !cancelled()
      && needs.guard.outputs.enabled == 'true'
      && needs.build.result == 'success'
      && needs.smoke.result == 'success'
      && needs.tag.result != 'failure' }}
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        lib: ${{ fromJSON(needs.guard.outputs.matrix) }}
    environment:
      name: pypi
      url: https://pypi.org/project/${{ matrix.lib.dist }}/
    permissions:
      contents: read
      id-token: write
    steps:
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          name: dist-${{ matrix.lib.dist }}
          path: dist/
      - name: Publish to PyPI
        uses: pypa/gh-action-pypi-publish@7245906fb61fa33a13554f9d5fb856fe61758086 # v1.14.3
        with:
          skip-existing: true
"""


def render_publish_workflow() -> str:
    """Return the text of ``.github/workflows/publish.yml``."""
    return WORKFLOW


def render_publish_plan() -> str:
    """Return the text of ``.github/publish_plan.py``, the planner the workflow's first job runs."""
    return PLAN_SCRIPT
