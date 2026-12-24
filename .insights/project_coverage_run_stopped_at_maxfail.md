---
name: A coverage run stopped at --maxfail
description: a coverage run of a tier that stops at addopts' --maxfail=5 still prints a full-looking report over a partial run, and under -n 4 a different part each time, so two such runs compare different subsets of the tests
type: project
---

# A coverage run stopped at --maxfail

**Symptom:** two coverage runs of the same tier, over the same production code, report
different totals, thousands of lines apart. The report itself looks complete: every file
is listed, with a `TOTAL` line.

**Cause:** `pyproject.toml`'s `addopts` holds `--maxfail=5`. Five failures stop the run,
and pytest-cov still combines and reports what it measured until then. Under `-n 4` the
workers have run different tests by the time it stops, so each stopped run covers a
different part of the suite, and a diff of two of them compares different subsets.

**Check:** the run's last lines, never the coverage table alone. A stopped run says
`stopping after 5 failures` (`xdist.dsession.Interrupted` under `-n`), and its pass count
falls short of the tier's.

**For a coverage comparison:** add `--maxfail=0` to the command, which lifts the limit
(the command line comes after `addopts`). Then every test runs, failures included, and a
failing test's lines are still counted. Compare only runs whose pass counts match.
