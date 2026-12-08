from __future__ import annotations

from haywire.core.marketstall.parsing import parse_marketstall_body


def test_parse_reads_examples_and_tests_path():
    body = (
        "[[haybales]]\n"
        'name = "lib"\n'
        'version = "1.0.0"\n'
        'examples_path = "barn/lib/examples/"\n'
        'tests_path = "barn/lib/tests/"\n'
    )
    hb = parse_marketstall_body(body)[0]
    assert hb.examples_path.endswith("/examples/")
    assert hb.tests_path.endswith("/tests/")
