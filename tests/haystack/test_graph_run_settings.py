"""GraphRunSettings — purely-local per-entry run policy bag."""

from __future__ import annotations


def test_to_dict_emits_non_default():
    from haybale_haystack.settings.graph_run_settings import GraphRunSettings

    s = GraphRunSettings()
    s.autorestart = True
    assert s._to_dict() == {"values": {"autorestart": True}, "promoted": {}}


def test_from_dict_restores_value():
    from haybale_haystack.settings.graph_run_settings import GraphRunSettings

    s = GraphRunSettings()
    s._from_dict({"values": {"autorestart": True}, "promoted": {}})
    assert s.autorestart is True


def test_from_dict_ignores_unknown_keys():
    """Forward compatibility — unknown keys are silently ignored."""
    from haybale_haystack.settings.graph_run_settings import GraphRunSettings

    s = GraphRunSettings()
    s._from_dict({"values": {"autorestart": True, "future_flag": "x"}, "promoted": {}})
    assert s.autorestart is True
