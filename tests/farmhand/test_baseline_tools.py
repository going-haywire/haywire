"""Baseline haybale-studio_* tools, driven directly (no MCP transport)."""

from __future__ import annotations

import asyncio

import pytest

from haywire.core.farmhand import FarmhandContext, FarmhandError

pytestmark = pytest.mark.integration


def run_tool(tool_cls, **kwargs):
    return asyncio.run(tool_cls().run(FarmhandContext(), **kwargs))


@pytest.fixture(autouse=True)
def _ambient(library_system, tmp_path):
    """All baseline tools resolve services from the ambient DI context.

    library_system wires the injector but not the ambient workspace_root (that
    is HaywireApp's job in the real app), so set it here to an empty tmp dir.
    Note: the write gate keys off install_type (editable), NOT the workspace
    root, so the barn/haybale-* editable libraries ARE writable targets here
    regardless of this path — that is the intent of an editable install.
    """
    from haywire.core.di import context as di_context

    previous = di_context._workspace_root
    di_context.set_workspace_root(str(tmp_path))
    yield
    di_context._workspace_root = previous


def test_list_components_filters_by_library_and_kind():
    from haybale_studio.farmhands.catalog import StudioListComponentsTool

    result = run_tool(StudioListComponentsTool, library="haybale-testing", kind="node")
    assert result["total"] >= 1
    rows = result["components"]
    # Default row is identity only — description is the bulk of a large listing.
    assert all(set(row) == {"registry_key", "label"} for row in rows)
    assert all(row["registry_key"].startswith("haybale-testing:node:") for row in rows)

    detailed = run_tool(StudioListComponentsTool, library="haybale-testing", kind="node", detail=True)
    assert all(set(row) == {"registry_key", "label", "description"} for row in detailed["components"])


def test_list_components_search_matches_label_or_description():
    from haybale_studio.farmhands.catalog import StudioDescribeComponentTool, StudioListComponentsTool

    listing = run_tool(StudioListComponentsTool, library="haybale-testing", kind="node", limit=1)
    key = listing["components"][0]["registry_key"]
    label = run_tool(StudioDescribeComponentTool, registry_key=key)["label"]

    found = run_tool(StudioListComponentsTool, search=label)
    assert key in {row["registry_key"] for row in found["components"]}

    empty = run_tool(StudioListComponentsTool, search="zzz_no_component_should_match_this_zzz")
    assert empty["total"] == 0


def test_describe_unknown_component_is_stable_error():
    from haybale_studio.farmhands.catalog import StudioDescribeComponentTool

    with pytest.raises(FarmhandError) as exc_info:
        run_tool(StudioDescribeComponentTool, registry_key="nope:node:missing")
    assert exc_info.value.code == "component_not_found"


# The write gate is `project_writable_libraries` / `resolve_target_library`. Test the
# gate DECISION directly rather than driving the full write tool: a real write lands
# in the target library's actual on-disk folder (library_folder resolves to the real
# barn path — there is no test isolation for it), which would litter a shared barn
# library with artifacts. The gate function is the unit that actually changed.


def test_editable_library_is_a_writable_target():
    """An editable (pip -e) barn library is authorable — that is the intent of -e.

    The barn/haybale-* libraries are editable installs, so the gate must accept
    them regardless of the workspace root.
    """
    from haybale_studio.farmhands._helpers import project_writable_libraries, resolve_target_library

    locals_ = project_writable_libraries(FarmhandContext())
    assert "haybale-testing" in locals_, f"editable library 'testing' should be writable, got {locals_}"
    # resolve_target_library returns it without raising the gate error.
    assert resolve_target_library(FarmhandContext(), "haybale-testing") == "haybale-testing"


def test_write_gate_rejects_unknown_library():
    """A library that is not an editable, in-repo install is rejected by name."""
    from haybale_studio.farmhands._helpers import resolve_target_library

    with pytest.raises(FarmhandError) as exc_info:
        resolve_target_library(FarmhandContext(), "__does_not_exist__")
    assert exc_info.value.code == "not_project_library"


def test_get_errors_counts_unseen_entries_since_seq_hides():
    """An error raised before the poll's since_seq is out of view; the result says so (#244)."""
    from haybale_studio.farmhands.errors import StudioGetErrorsTool
    from haywire.core.errors.haywire_exception import HaywireException

    early = HaywireException.create("raised at graph start").log().ledger_seq
    seen = HaywireException.create("already triaged").log()
    seen.seen = True
    result = run_tool(StudioGetErrorsTool, since_seq=seen.ledger_seq)
    assert result["total"] == 0
    assert result["unseen_before"] >= 1
    assert "call without since_seq" in result["summary"]
    assert any(e["seq"] == early for e in run_tool(StudioGetErrorsTool, limit=10_000)["errors"])


def test_dismiss_errors_removes_one_entry():
    from haybale_studio.farmhands.errors import StudioDismissErrorsTool, StudioGetErrorsTool
    from haywire.core.errors.haywire_exception import HaywireException
    from haywire.core.errors.ledger import get_error_ledger

    seq = HaywireException.create("dismiss-one test error").log().ledger_seq
    assert any(e.ledger_seq == seq for e in get_error_ledger().query(limit=10_000).entries)

    result = run_tool(StudioDismissErrorsTool, seq=seq)
    assert result["summary"] == f"Dismissed entry {seq}."
    # Entry is gone, but the monotonic cursor is untouched.
    assert not any(e.ledger_seq == seq for e in get_error_ledger().query(limit=10_000).entries)
    assert run_tool(StudioGetErrorsTool)["cursor"] >= seq


def test_dismiss_requires_exactly_one_target():
    from haybale_studio.farmhands.errors import StudioDismissErrorsTool

    # Neither seq nor all.
    with pytest.raises(FarmhandError) as exc_info:
        run_tool(StudioDismissErrorsTool)
    assert exc_info.value.code == "invalid_args"
    # Both seq and all.
    with pytest.raises(FarmhandError) as exc_info:
        run_tool(StudioDismissErrorsTool, seq=1, all=True)
    assert exc_info.value.code == "invalid_args"
