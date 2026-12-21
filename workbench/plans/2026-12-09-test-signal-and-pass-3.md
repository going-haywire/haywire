# Test signal: CS-V9, a seam ratchet, nightly mutation testing; then purge pass 3 (CS-V3)

| | |
|---|---|
| Status | proposed; decided 2026-12-09 (1a 2c 3a, in the `test/purge-low-signal-tests` task thread) |
| Branch | `test/signal-ratchet-cs-v9` (CS-V9 and the ratchet); the nightly and pass 3 follow on their own branches |
| Follows | [#437](https://github.com/going-haywire/haywire/pull/437) (the V area), [#441](https://github.com/going-haywire/haywire/pull/441) (pass 1), [#442](https://github.com/going-haywire/haywire/pull/442) (pass 2) |

The owner's question after pass 2: is the standard good enough, or does it need more signal?
The rules held: every gap the passes found was a rule not yet applied. What it lacked was one
rule (a test that cannot fail) and any way to see whether a test protects something, apart from
review. Review missed things in both passes; planted bugs and a coverage diff found the six
behaviours no test guarded. Decided:

1. **1a**: a new rule, CS-V9 *A test can fail*.
2. **2c**: a seam ratchet in CI, and mutation testing of changed code at night.
3. **3a**: pass 3 on CS-V3, the doubles of Haywire's own code.

## 1. CS-V9 · A test can fail (on this branch)

In `docs/reference/coding-standards.md` after CS-V8, and in `.claude/rules/tests.md`: before a
test checks that something holds, it makes sure the thing is there (`all()`, `every()`, a loop,
a wait that returns `False`, a locator that finds nothing are each true of nothing). The
example is #442's inspector-gate test. Enforced by review, with a planted bug per test written
or deleted, and by the nightly mutation run (3).

## 2a. The seam ratchet (on this branch)

`scripts/test_seams.py` counts, per test module, four ways around a seam:

| Count | Rule | On `master` (e2c51ff2a) |
|---|---|---|
| `private`: a private member of anything but `self`/`cls` | CS-V2 | 4,385 |
| `new`: an object built with `__new__` | CS-V2 | 117 |
| `mocks`: `Mock`, `MagicMock`, `AsyncMock`, `create_autospec` made | CS-V3 | 1,442 |
| `call_asserts`: `assert_called*` and kin, `call_args`, `call_count` | CS-V3 | 766 |

549 of the test modules have a non-zero count. `tests/seam_baseline.json` holds them;
`--check` (a step of CI's `lint` job) fails when a module's count rises or a module the
baseline doesn't know has one. `--update` lowers the baseline and refuses to raise it without
`--allow-rise`, kept for a double at the edge of the process (CS-V3 allows those), so the raise
is a line a review reads.

**Merge order.** #441 and #442 only lower counts, except the four tests #442 adds after its
coverage diff (`test_group_verbs.py`, `test_haystack_editor_remove.py`), which follow their
files' mock pattern. If this branch merges first, #442 needs one `--update --allow-rise` commit,
or those tests move to real objects first (pass 3 does that anyway). After #441 merges, CS-V2's
*Enforced by* names the ratchet too (left out here: #441 edits that line).

## 2b. Nightly mutation testing (next branch)

**The tool.** mutmut 3.10 does not work here: it copies the code into `mutants/`, and the
editable installs of the uv workspace keep importing the originals, so it ran no test against
any mutant (trial on `haybale_models/needs.py`). cosmic-ray mutates the file in place, as the
hand-planted bugs of passes 1 and 2 did, so the editable install sees the mutant.

**Trial** (cosmic-ray 8, `haywire_studio/security/posture.py` against `tests/security`):
195 mutants in 5.4 minutes (1.7 s each, one worker, `-x`).

| Outcome | Mutants |
|---|---|
| killed | 96 |
| survived, in a type annotation (noise: never evaluated) | 66 |
| survived, in code | 33 |

So 74 % of the mutants that matter are killed. The 33 survivors hold both noise and real
gaps:

- **Noise or near-noise:** `frozen=True` dropped, a keyword-only `*` changed, the default of an
  argument every caller passes.
- **Real gaps:**
  - `_is_broad` (line 585), where a range counts as broad at `/8` and wider for IPv4 and
    `/32` for IPv6. Neither boundary is tested (CS-V4: one case on each side), and IPv6 not
    at all. A security finding can move without a test noticing.
  - The negated `if posture.allowlist_open` (463) and `if not posture.farmhand_enabled` (543)
    in the report.
  - The `_ORDER` of severities (54).
  - The reachability check's error paths (180–191).

These go to pass 3's first shard. The trial's worth for the design: a third of the raw
mutants are annotation noise (filter them), and what is left points at tested-looking code
with an untested boundary, which review and coverage both missed.

**Design**, report-only at first:

- `.github/workflows/mutation.yml`, `schedule` once a night and `workflow_dispatch`, on `master`.
- Scope: the production lines changed since the last nightly run (`git diff` hunks under
  `packages/` and `barn/`), not whole modules.
- Each mutant runs only the tests that execute its line: one instrumented run first
  (`pytest --cov --cov-context=test`) maps line to tests.
- Filters: no mutant in a type annotation, a docstring or a `log` call (cosmic-ray mutates
  `str | None` into `str - None`, which never runs under `from __future__ import annotations`).
- A time budget (60 minutes), split over four workers.
- Output: the job summary lists each surviving mutant (file, line, the change, the tests that
  ran), also as an artifact. It fails nothing at first. Whether a survivor later fails the
  nightly, or opens an issue, is the owner's decision once the noise is known.

**Built** on `test/nightly-mutation`: `.github/workflows/mutation.yml` calls
`scripts/mutation.py` (`plan`, `run`, `report`; tests in `tests/scripts/test_mutation.py`), and
`tests/README.md`, *Nightly mutation testing*, says how to read and run it. As designed, with
these differences:

- **cosmic-ray as a library, not its CLI.** Its `exec` runs one test command for every mutant;
  the script takes cosmic-ray's operators and its in-place mutation, and runs each mutant's own
  tests. `cosmic-ray==8.9.0` is a pinned dev dependency.
- **More filters.** Besides annotations, docstrings and log calls: an `if TYPE_CHECKING:` block,
  the bare `*` or `/` of a signature (the trial's "keyword-only `*` changed"), and a mutant that
  does not compile (the trial counted those 21 as kills).
- **A line only an import runs** (a constant such as `_ORDER`, a decorator, a default) executes
  under no test, so the map gives it every test of its file. A mutant on a line no test runs at
  all is not run; the report lists those lines instead.
- **Four workers are four runners**, since a mutant is written into the checkout: each stops
  starting mutants after 60 minutes, so the nightly takes about an hour and a half with setup.
- **"Since the last nightly"** is the commit of the last nightly on `master` whose `plan` job
  succeeded (until #561: the last run that was green throughout), asked of GitHub
  (`actions: read`); without one, or when `master` no longer holds it, a day back. A
  manual run takes `since`.
- **A test that fails in the mapping run** is left out of every mutant's tests, so it cannot
  count as a kill. A mutant's tests time out after 60 s plus ten times their mapped duration.

The trial again, through the script (`plan --paths …/posture.py --tests="-n 4 tests/security"`):
195 mutants, as in the trial: 66 dropped as annotations, 22 as signature markers (the 21 that
do not compile and one `*` made `/`), 6 on lines `tests/security` never runs (184, 190–191,
229, 583–584), and 101 run in 3 minutes (one worker): 75 killed, 26 survived. The trial's 96
kills are these 75 and the 21 that do not compile; its 33 survivors are these 26, the 6 not
run and the `/`. The survivors hold the gaps listed above (585, 463, 543, `_ORDER` at 54).

## 3. Pass 3: CS-V3, doubles of Haywire's own code (after 2a merges)

The ratchet's counts say where: `tests/graph_editor` and `tests/ui/test_canvas_handlers` hold
most call checks (`test_graph_editor_views.py` alone: 112 private uses, 34 mocks, 30 call
checks). They build a `GraphEditor` by hand: a `MagicMock` wrapper, private `_levels`, a
`SimpleNamespace` context. No fixture opens a real graph editor under the `user` fixture yet.

**Step 0, the fixture.** A real graph editor in a real session under NiceGUI's `user` fixture,
with a haystack holding a graph, in `tests/graph_editor/conftest.py`. Without it, a test of the
editor has nothing real to go through, and the rewrite would trade one mock for another.

**Per file**, three outcomes, each with its reason in the PR:

| The double stands for | Then |
|---|---|
| the edge of the process (audio device, network, clock, subprocess, download) | kept (CS-V3 allows it) |
| Haywire code whose effect shows in state or output | rewritten: real objects, check the state |
| wiring another test already covers through a seam | deleted, with the covering test named and the coverage diff (CS-V1) |

**Gates**, the ones passes 1 and 2 used: the coverage diff of the production files the branch
does not change stays level; each rewritten test fails against a planted bug (CS-V9); the
ratchet's baseline falls. No count target: deleting a good test to move a number is the worst
outcome (owner, pass 1).

**Method**: shards to agents briefed with CS-V1, V2, V3, V9 and this plan; my review; the
gates. Graph editor first (the fixture's first user), then canvas handlers, haystack, studio.

## Open

- The nightly's noise rate decides whether survivors ever gate. Known after a week of runs.
- CS-V2's *Enforced by* after #441 merges (2a).
