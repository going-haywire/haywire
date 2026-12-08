"""scripts/release_sweep.py: name lists, import scan, Waits for line, reminders and floors reports."""

from __future__ import annotations

import json

import pytest

from scripts import release_sweep as sweep

pytestmark = pytest.mark.unit

OLD = """
COMPONENT = ["BaseNode", "OldThing", "Kept"]
WORKBENCH = ["hui", "Panel"]
COMPONENT_DEPRECATED: list[str] = []
WORKBENCH_DEPRECATED: list[str] = []
"""

NEW = """
COMPONENT = ["BaseNode", "NewThing"]
WORKBENCH = ["hui"]
COMPONENT_DEPRECATED: list[str] = ["Kept"]
WORKBENCH_DEPRECATED: list[str] = []
"""


def test_parse_names_counts_deprecated_names_as_served():
    parsed = sweep.parse_names(NEW)
    assert parsed["haywire.api"]["served"] == {"BaseNode", "NewThing", "Kept"}
    assert parsed["haywire.api"]["deprecated"] == {"Kept"}
    assert parsed["haywire.api.workbench"]["served"] == {"hui"}


def test_api_changes_lists_removed_then_newly_deprecated_names():
    changes = sweep.api_changes(sweep.parse_names(OLD), sweep.parse_names(NEW))
    assert changes == [
        sweep.NameChange("haywire.api", "OldThing", "removed"),
        sweep.NameChange("haywire.api", "Kept", "deprecated"),
        sweep.NameChange("haywire.api.workbench", "Panel", "removed"),
    ]


def test_imports_of_reads_from_imports_aliases_and_internal_modules():
    source = """
from haywire.api import BaseNode, OldThing
from haywire.api.workbench import hui
import haywire.api as api
from haywire.core.node import Something
import haywire.ui.elements

class N(api.Kept):
    pass
"""
    found, internal = sweep.imports_of(source)
    assert found == {
        ("haywire.api", "BaseNode"),
        ("haywire.api", "OldThing"),
        ("haywire.api.workbench", "hui"),
        ("haywire.api", "Kept"),
    }
    assert internal == 2


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Waits for: going-haywire/haywire@840d29a21 (#107)\n\nrest", "840d29a21"),
        ("## Needs\n\nWaits for: going-haywire/haywire@c944cf7cd3fdad1f (#108)", "c944cf7cd3fdad1f"),
        ("Needs going-haywire/haywire#108", None),
        ("Waits for: going-haywire/other@840d29a21", None),
        ("", None),
    ],
)
def test_waits_for(body, expected):
    assert sweep.waits_for(body) == expected


def test_reminders_report(monkeypatch, capsys):
    issues = [
        {
            "repository": {"nameWithOwner": "going-haywire/haybale-a"},
            "number": 1,
            "title": "Raise the floor",
            "url": "https://github.com/going-haywire/haybale-a/issues/1",
            "body": "Waits for: going-haywire/haywire@aaaaaaa (#1)",
        },
        {
            "repository": {"nameWithOwner": "going-haywire/haybale-b"},
            "number": 2,
            "title": "Old style",
            "url": "https://github.com/going-haywire/haybale-b/issues/2",
            "body": "Needs #2",
        },
    ]
    monkeypatch.setattr(sweep, "run", lambda *cmd, cwd=None: json.dumps(issues))
    monkeypatch.setattr(sweep, "commit_status", lambda sha, ref: "released")

    assert sweep.main(["reminders", "--ref", "v9.9.9", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [(r["issue"], r["status"]) for r in report["reminders"]] == [
        ("going-haywire/haybale-a#1", "released"),
        ("going-haywire/haybale-b#2", "no Waits for line"),
    ]


PACKAGES = ["haywire-core", "haybale-image"]

LIBRARY = """
[project]
dependencies = [
    "haywire-core>=0.5.4",
    "haybale_image>=0.5.3",
    "nicegui>=9.0",
    "haybale-models>=0.9.0",
]

[project.optional-dependencies]
extra = ["haywire-core[x]>=0.6.0; python_version >= '3.12'"]
"""


@pytest.mark.parametrize(
    ("requirement", "expected"),
    [
        ("haywire-core>=0.5.4", ("haywire-core", "0.5.4")),
        ("Haybale_Image >= 0.5.3, <1", ("haybale-image", "0.5.3")),
        ("haywire-core[x]>=0.6.0; python_version >= '3.12'", ("haywire-core", "0.6.0")),
        ("haywire-core~=0.5.2", ("haywire-core", "0.5.2")),
        ("haywire-core>0.5.2,>=0.5.1", ("haywire-core", "0.5.2")),
        ("haywire-core<1", None),
        ("haywire-core", None),
        ("haywire-core @ git+https://example.org/x.git", None),
    ],
)
def test_lower_bound(requirement, expected):
    assert sweep.lower_bound(requirement) == expected


def test_floors_above_the_release_wait():
    found = sweep.floors_of("o/lib", LIBRARY, PACKAGES, "v0.5.3", None)
    assert [(f.package, f.bound, f.status) for f in found] == [
        ("haywire-core", "0.5.4", "waiting"),
        ("haywire-core", "0.6.0", "waiting"),
    ]


def test_a_release_unblocks_the_floors_it_reaches_and_the_rest_keep_waiting():
    found = sweep.floors_of("o/lib", LIBRARY, PACKAGES, "v0.5.4", "v0.5.3")
    assert [(f.bound, f.status) for f in found] == [("0.5.4", "unblocked"), ("0.6.0", "waiting")]


def test_floors_with_a_ref_name_the_tag_before_it(monkeypatch, tmp_path, capsys):
    checkout = tmp_path / "lib"
    (checkout / "barn" / "haybale-lib").mkdir(parents=True)
    (checkout / "barn" / "haybale-lib" / "pyproject.toml").write_text(LIBRARY)
    monkeypatch.setattr(sweep, "release_tags", lambda: ["v0.5.3", "v0.5.4"])
    monkeypatch.setattr(sweep, "publish_order", lambda: PACKAGES)
    monkeypatch.setattr(sweep, "library_repos", lambda: ["going-haywire/haybale-lib"])
    monkeypatch.setattr(sweep, "clone_repo", lambda repo, workdir: checkout)

    assert sweep.main(["floors", "--ref", "v0.5.4", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["previous"] == "v0.5.3"
    assert [(f["bound"], f["status"]) for f in report["floors"]] == [
        ("0.5.4", "unblocked"),
        ("0.6.0", "waiting"),
    ]


NIGHTLY = [{"path": ".github/workflows/nightly.yml", "state": "active"}]


def _run(status="completed", conclusion="success"):
    return {
        "status": status,
        "conclusion": conclusion,
        "createdAt": "2026-11-18T03:17:00Z",
        "url": "https://github.com/going-haywire/haybale-lib/actions/runs/1",
    }


@pytest.mark.parametrize(
    ("workflows", "runs", "expected"),
    [
        ([{"path": ".github/workflows/ci.yml", "state": "active"}], [], ("no workflow", "")),
        (NIGHTLY, [], ("no run", "")),
        (NIGHTLY, [_run()], ("passed", "success")),
        (NIGHTLY, [_run(conclusion="failure")], ("failed", "failure")),
        (NIGHTLY, [_run(conclusion="timed_out")], ("failed", "timed_out")),
        (NIGHTLY, [_run(conclusion="cancelled")], ("inconclusive", "cancelled")),
        (NIGHTLY, [_run(status="in_progress", conclusion="")], ("running", "in_progress")),
        (
            [{"path": ".github/workflows/nightly.yml", "state": "disabled_inactivity"}],
            [_run()],
            ("disabled", "disabled_inactivity"),
        ),
    ],
)
def test_nightly_of(workflows, runs, expected):
    result = sweep.nightly_of("going-haywire/haybale-lib", workflows, runs)
    assert (result.status, result.detail) == expected
    assert (result.url is not None) == bool(runs)
