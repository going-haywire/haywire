"""Unit tests for Compatibility Warning semver parsing + trigger logic."""

from __future__ import annotations

import pytest

from haywire.core.library.compatibility import (
    CompatibilityChecker,
    CompatibilityFinding,
    CompatibilityWarning,
    SavedNode,
    SemverError,
    parse_semver,
)


@pytest.mark.unit
class TestParseSemver:
    def test_rejects_underscore_form(self):
        with pytest.raises(SemverError) as exc:
            parse_semver("0_0_14")
        assert "MAJOR.MINOR.PATCH" in str(exc.value)


def _history_lookup(table):
    """Return a warnings-by-library-id lookup backed by a dict."""
    return lambda lib_id: table.get(lib_id, [])


@pytest.mark.unit
class TestCompatibilityChecker:
    def test_node_warning_fires_when_saved_below_version(self):
        warnings = [
            CompatibilityWarning(
                version="0.0.14",
                component="haybale-testing:node:Foo",
                message="inlet widget strategy became author-declared",
            )
        ]
        checker = CompatibilityChecker(_history_lookup({"testing": warnings}))
        saved = [
            SavedNode(
                node_id="n1",
                registry_key="haybale-testing:node:Foo",
                library_id="testing",
                saved_version="0.0.13",
            )
        ]
        findings = checker.check(saved)
        assert findings == [
            CompatibilityFinding(
                node_id="n1",
                message="inlet widget strategy became author-declared",
                source_version="0.0.13",
            )
        ]

    def test_does_not_fire_when_saved_equals_or_above_version(self):
        warnings = [
            CompatibilityWarning(
                version="0.0.14",
                component="haybale-testing:node:Foo",
                message="x",
            )
        ]
        checker = CompatibilityChecker(_history_lookup({"testing": warnings}))
        saved = [
            SavedNode("n1", "haybale-testing:node:Foo", "testing", "0.0.14"),
            SavedNode("n2", "haybale-testing:node:Foo", "testing", "0.1.0"),
        ]
        assert checker.check(saved) == []

    def test_missing_saved_version_treated_as_infinitely_old(self):
        warnings = [
            CompatibilityWarning(version="0.0.14", component="haybale-testing:node:Foo", message="x")
        ]
        checker = CompatibilityChecker(_history_lookup({"testing": warnings}))
        saved = [SavedNode("n1", "haybale-testing:node:Foo", "testing", saved_version=None)]
        findings = checker.check(saved)
        assert findings == [CompatibilityFinding("n1", "x", source_version=None)]

    def test_library_wide_warning_fires_once_per_graph(self):
        warnings = [CompatibilityWarning(version="0.0.14", component=None, message="lib-wide")]
        checker = CompatibilityChecker(_history_lookup({"testing": warnings}))
        saved = [
            SavedNode("n1", "haybale-testing:node:Foo", "testing", "0.0.13"),
            SavedNode("n2", "haybale-testing:node:Bar", "testing", "0.0.13"),
        ]
        findings = checker.check(saved)
        # Exactly one library-wide finding, not one per node. node_id is None.
        lib_wide = [f for f in findings if f.node_id is None]
        assert lib_wide == [CompatibilityFinding(None, "lib-wide", source_version=None)]
