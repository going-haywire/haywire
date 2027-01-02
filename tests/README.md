# Writing and running tests

Commands live in [docs/guides/development.md](../docs/guides/development.md). This file is the why behind them — read it before
writing a test, when a run behaves oddly, when you are changing test infrastructure, or
when you are about to write off a failure as flakiness. What makes a test worth keeping,
and how a test is written, is [Coding standards, *V · Tests*](../docs/reference/coding-standards.md#v-tests).

## Tiers

| command | tests | serial | `-n 4` |
| --- | --- | --- | --- |
| `-m "not browser and not perf"` | 5769 | ~250s | ~90s |
| `-m browser` | 135 | ~138s | ~43s |
| `-m unit` | 1252 | ~100s | — |
| everything | 5904 | ~385s | — |

Pick the smallest tier that covers the change. Run the full suite once at the
end, not on every iteration.

The browser tier runs in Chromium only. After touching browser-side input,
clipboard or canvas code, also run it in Firefox once:
`uv run pytest -m browser -n 4 --dist worksteal --browser firefox`. Playwright's synthetic input
differs per engine: Firefox's `ClipboardEvent` constructor drops a
`clipboardData` init, and Control+A has no native effect in a field on macOS.
A test that fakes input must hold in both engines.

## Parallelism

Both tiers parallelise with `-n 4 --dist worksteal` (pytest-xdist). Together that is roughly
386s → 133s.

**The browser tier is safe because each xdist worker gets its own harness
server.** `tests/ui/harness/ports.py` gives each checkout a block of 20 ports
derived from its path, so two worktrees can run the browser tier at once, and
each worker takes the next port in its block (`gw0` → base, `gw1` → base + 1, …).
The fixture passes the port to the subprocess as `HAYWIRE_HARNESS_PORT`. Every
test builds its URL from the `harness` fixture; nothing hardcodes a port. If you add a
harness test, take `harness` as a parameter and build the URL from it — a
hardcoded port will pass alone and send every worker to worker 0's server
under `-n`.

**Stick to `-n 4`.** At `-n 8` the cost-measuring browser tests
(`test_edge_batch_cost`, `test_edge_drag_cost`) intermittently exceed their 30s
Playwright timeout on a loaded box. They measure work per frame, so contention
*is* the failure — there is nothing to fix in the test.

**Never use `--dist loadfile`.** It was tried as the textbook fix for the
shared-directory hazard below and is strictly worse: ~5 failures on every run,
in rotating macro/registry tests, *and* it silently collects fewer tests than
exist (3689–4242 instead of 5769).

**`--dist worksteal`, as CI runs it.** The graph editor's studio tests take 2–7 s each and
tend to finish last. Under the default `--dist load` each worker keeps its own queue of the
remaining tests, so one worker can be left with a run of them while the others sit idle:
the last 10 % of a CI run took longer than the first 90 % (#538). With `worksteal` an idle
worker takes queued tests from a busy one.

**Run the tiers in separate calls.** The browser-last sort (*Browser tests run last*) orders
the tests each worker collects, but a worker that has run browser tests can still steal async
tests from another worker's queue, and they fail with `Cannot run the event loop while another
loop is running`. `tests/tiers_apart.py` stops a `worksteal` run whose selection holds both
before its first test, and names the two commands. A serial run of both is safe, and so is one
under `--dist load`, which hands out tests in collection order. One coverage report over both
tiers: the second call takes `--cov-append` (*Tests* in `docs/guides/development.md`).
A coverage run that `addopts`' `--maxfail=5` stops still prints a whole report, over a part of the
tier that differs from run to run under `-n 4`. A run meant for a comparison takes `--maxfail=0`,
and is compared only with one whose pass count matches
([.insights/project_coverage_run_stopped_at_maxfail.md](../.insights/project_coverage_run_stopped_at_maxfail.md)).

### A parallel hang is a real bug, not flakiness

Going parallel surfaced a genuine deadlock — a Subgraph validating on a
background timer while its host validated inline, deadlocking through the
Graph-node card that spans both graphs. It hung ~1 run in 13 and never failed
serially. Fixed 2026-09-23; see
[.insights/project_subgraph_scheduler_deadlock.md](../.insights/project_subgraph_scheduler_deadlock.md).

Keep the lesson: a run that **hangs** to the 120s timeout, rather than
failing, is a lock cycle until proven otherwise. Do not write one off as xdist
flakiness — the suite is the only place this class of bug is currently
observable, and the same cycle can hang a real studio session.

## Browser tests run last

pytest-playwright's sync API parks a running event loop in the main thread from the first
browser test to the end of the session. Every async (anyio) test that runs after it fails
with `RuntimeError: Cannot run the event loop while another loop is running`, or
`Runner is closed` once anyio's cached runner is poisoned. `tests/conftest.py` keeps them
apart: a `tryfirst` `pytest_collection_modifyitems` marks everything under
`tests/ui/harness/` `browser`, and the `_BrowserTestsLast` plugin (`trylast`) sorts
browser tests to the end of every run. Keep both halves. A Playwright test outside
`tests/ui/harness/` carries `@pytest.mark.browser` itself, or it reopens the trap. A loop in
a worker thread (`asyncio.new_event_loop()` inside a `threading.Thread`) is unaffected.

## Ambient DI in tests

Take the `test_injector` fixture; never call `create_test_injector()` in a test. Its
providers repoint the ambient DI globals on first use, and the fixtures snapshot and
restore them; without that, a later test that reads the ambient context fails depending
on the order the tests ran in.

A test that builds a library system of its own makes it ambient: `initialize()` publishes it
and its injector. The fixture that builds it restores the ambient context after the test, with
`_snapshot_ambient_di()` / `_restore_ambient_di()` (`own_library_system_injector` in
`tests/core/test_state/conftest.py`). The autouse `_ambient_library_system_kept` fails a test
that leaves `_global_library_system` or `_global_injector` changed after its function-scoped
fixtures are torn down, and names the test and what changed (#678). Session and module fixtures
lie outside what it compares.

A fixture that outlives its test must not hold the ambient context past it. The farmhand
server (`tests/farmhand/conftest.py`) is built once per session, with a library system of its
own that makes itself ambient, its settings registry included. It puts the previous ambient
context back as soon as it is built and sets its own again only for each test that takes
`farmhand_server` (#672): left in place, a bare `NodeSkinSettings()` in a later test would read
the server's values, since a library or framework bag built with no registry reads the ambient
one.

An earlier test can still leave another library system ambient. A graph builds its nodes
through the ambient factories, so a fixture whose graph must use the session library system
takes `own_ambient_di`, as `graph_with_library_system` and the `studio` fixtures do. It points
the ambient settings registry at the session's too: a fixture that draws cards through the
session `SkinFactory` takes it, or the skins the factory caches would read another registry's
settings for the rest of the run. A test that builds a `SettingsRegistry()` of its own for a
bare library or framework bag makes it ambient with `set_settings_registry`, which the autouse
`_ambient_settings_registry` puts back after the test.

## Validation in tests

Use `force_immediate_validation()` only when the test needs the `ValidationResult`
synchronously, or for a graph left on the default (timer) scheduler. See ADR 0002.

## Test data

A test reads only files inside `tests/` or the `barn/haybale-testing` library, never the
working graphs in `graphs/` or `haystacks/`: those are edited and resaved during normal
work, and a resave silently changes what the test checks. A test that needs a saved graph
gets a frozen copy under `tests/` (for example `tests/core/test_graph/fixtures/`) or
builds it in code.

## Text in tests

A test never pins wording: [CS-V6](../docs/reference/coding-standards.md#cs-v6-a-test-never-pins-wording).

## Shared mutable state

A test never writes into `barn/`: every worker of the run reads it, and the
studio of the same checkout watches it and reloads each file written there:
[.insights/project_tests_never_write_into_barn.md](../.insights/project_tests_never_write_into_barn.md).
A library system built with `enable_file_watching=False`, the fixtures' default,
starts no watcher; a test that turns watching on stops its own watchers.
The docs generator tests work on a copy under `tmp_path` and run `haywire docs`
in a subprocess that imports the copy.

### A frozen library system

The `library_system` fixture ends its setup with `gc.collect()` and `gc.freeze()`: everything
alive then, the session library system first of all, moves to the collector's permanent
generation, so the full collections NiceGUI's `user` fixture runs before and after each test
skip it (#620). A graph that runs freezes the heap too (`haywire.core.execution.gc_freeze`), and
when the last graph stops it unfreezes all of it, the library system's objects included. So
after a test in which that happened, the autouse `_library_system_stays_frozen` collects and
freezes again, once the test's fixtures are torn down: everything alive at that moment is
frozen, whichever test built it.

A frozen object is still freed when its last reference goes, but never by a collection: one
in a reference cycle stays until the next unfreeze, and `gc.get_objects()` does not list it.
So a test that checks an object is released (a weak reference that dies, no `UINode` left in
`gc.get_objects()`):

- checks an object it built itself: anything built before the test, in a fixture of wider
  scope or by an earlier test, may be frozen;
- stops its graphs before the check, since a running graph keeps everything built until then
  frozen;
- plants the leak once to see the check fail (CS-V9).

A check after the test, in a fixture's teardown, comes before the re-freeze.

## Home and network

**The session has a home folder of its own.** `tests/conftest.py` calls
`tests/session_home.py`'s `enter_session_home()` before it imports anything of Haywire's.
Each pytest process, the controller and every xdist worker, gets an
empty folder of its own as `HOME`, removed when it exits; a subprocess a test starts inherits
it. So `Path.home()`, `~/.haywire` and `library_storage_dir()` resolve under it, and a run reads
nothing of the developer's settings, volumes or security document. Its marketplace file
subscribes to nothing, so the marketplace state that every real shell enables fetches no feed.
Playwright's browsers and uv's cache keep their place under the real home
(`PLAYWRIGHT_BROWSERS_PATH`, `UV_CACHE_DIR`). A test that needs a home of its own still takes
one on `tmp_path` (`monkeypatch.setenv("HOME", …)`, as `tests/models/conftest.py` does).

Code reads the home when it uses a path under it, never at import (#742), so a test that moves
`HOME` moves `~/.haywire` for all it runs, and nothing outlives the test. A marketplace state
enabled under such a home finds no marketplace file there and writes the default, which
subscribes to the real feeds: a test that moves the home and enables one writes a file of its
own first (`fake_home` in `tests/test_marketplace_state.py`).

**No test reaches another machine.** `tests/outside_connections.py` refuses every TCP connection
to an address that is not loopback (or `localhost`, or the unspecified address) and fails the
test phase during which it was tried, naming the test and the address, even when the code under
test caught the error. A test that needs a server serves one on loopback (`FakeServer` in
`tests/models/conftest.py`). The guard covers the pytest process only: a subprocess connects
unguarded. No test is exempt; a test that truly needs the network is a question for the owner.

**No test opens a client on the sound server.** A JACK client on PipeWire can hang the whole
worker when it closes ([.insights/project_pipewire_jack_cancel_hang.md](../.insights/project_pipewire_jack_cancel_hang.md)),
and CI has no sound server, so only a developer's run would show it. `tests/audio_clients.py` does
two things:

- The session autouse `_no_sound_server` (`tests/conftest.py`) makes `NoSoundServer`, a sound
  system with no device and no watch, the one every `AudioDevicesState` lists its devices
  through: the session library system's, and every state a test builds. A test that gives a state
  a sound system of its own sets `state.system`, as `tests/audio` does.
- The guard refuses to import `jack` (JACK-Client) and `sounddevice` (which starts PortAudio as it
  is imported), as on a computer without them, and fails the test phase during which an import
  was tried, naming the test, even when the code under test took the refusal for a missing
  library. A fake a test puts into `sys.modules` itself (`tests/audio/conftest.py`'s
  `no_jack_server`) is never refused, and neither is a lookup that imports nothing
  (`importlib.util.find_spec`).

A test that needs the server takes the `sound_server` fixture: the libraries import, and a state
built during the test lists the real devices; on CI it finds none. No test takes it today. The
guard covers the pytest process only: a subprocess (`pactl`) reaches the server unguarded.

## Nightly mutation testing

A test can pass and protect nothing ([CS-V9](../docs/reference/coding-standards.md#cs-v9-a-test-can-fail)).
Every night `.github/workflows/mutation.yml` makes small changes (*mutants*: `<` for `<=`, a
`not` added, a decorator dropped) to the production lines under `packages/` and `barn/` that
changed since the last nightly (*The base*, below), and runs against each mutant the tests that
execute its lines. A mutant no test fails on *survives*: a behaviour no test checks, or a change that
makes no difference. The tool is cosmic-ray, which writes each mutant into the file itself, so
the workspace's editable installs import it; mutmut copies the code elsewhere and the editable
installs never see its mutants. The logic is `scripts/mutation.py`; the design and the trial
behind it are §2b of `workbench/plans/2026-12-09-test-signal-and-pass-3.md`.

- **The base** is the commit of the last nightly on `master` whose `plan` job succeeded,
  whatever its shards did, so it moves forward every night. A night whose plan failed or was
  cancelled mutated nothing: the next one covers its lines too. A run started by hand, or on
  another branch, never moves the base. A night with no new commits mutates nothing and ends
  green. With no such nightly to be found, the base is the commit a day back; when GitHub does
  not answer, the plan fails, and the next night covers the lines.
- **Which tests.** One run of the non-browser tier with `--cov-context=test` maps each line to
  the tests that execute it. A line that only runs when its module is imported (a constant, a
  decorator, a default) maps to every test of that file. A test that already failed in that run
  is left out, so it cannot kill a mutant.
- **A hang.** The map and the mutants' tests run with pytest-timeout's `thread` method: a test
  that outlives the suite's 120 s timeout, its teardown included, prints every thread's stack and
  ends its process. Under `-n` xdist reports it failed, starts another worker and goes on; the
  coverage of the run's workers can go with it, so that night's map misses tests. The suite's
  own `signal` method raises once, in whatever the main thread runs at that moment: another task
  of the test's event loop keeps the exception, and the run waits until the job's limit (#565).
- **What is dropped.** A mutant in a type annotation or an `if TYPE_CHECKING:` block (never
  evaluated), a docstring, a log call, the bare `*` or `/` of a signature, and one that does not
  compile.
- **The budget.** Four shards on four runners, each starting mutants for 60 minutes. A mutant's
  tests stop after 60 s plus ten times what they took in the mapping run; that timeout counts
  as a kill. The mutant still running 15 minutes after the budget is stopped too, inside the
  job's 80 minutes: that says nothing about it, so it is counted `budget`, like the mutants
  that never started.
- **The memory.** A mutant can loop forever and fill the runner's 16 GB, and the runner then dies
  with the shard's results. On GitHub a shard and all it starts therefore share 12 GB: beyond
  that the kernel stops the mutant's tests, which counts as a kill, and the shard goes on. The
  step *Memory the shard used* shows the peak and how often that happened (`oom_kill`). When the
  cap cannot be set up, the shard runs without one and the run shows a warning.
- **The results** are written one by one, a JSON object per line, and uploaded even when the
  shard failed or was cancelled, so the report has what a cut-off shard finished. The rest of
  its mutants count as `lost`. A runner that is shut down or stops answering, for whatever
  reason, takes its results with it: all of its shard is `lost`, and the cap does not change that.
- **The report** is the run's job summary, and the `mutation-report` artifact (the plan with
  every mutant's tests, each shard's results, the report). It lists each survivor (file, line,
  the change, the tests that ran), the mutants not tested (`budget` or `lost`, by file and
  line) and the lines no test runs. The base moves on past the mutants not tested: no later
  night runs them until their lines change again. The report fails nothing and opens no
  issue: whether a survivor ever does is the owner's decision once a week of reports shows how
  much of it is noise.

**Reading a survivor.** Some are noise: `frozen=True` dropped, a default every caller passes.
The rest are a boundary or a branch no test reaches; a test for it goes in with the next
change to that file, and it fails against the mutant before it passes (CS-V9).

**Running it locally**, on a clean checkout (it writes into the file it mutates, and puts it
back; `run` refuses a file that changed since `plan`):

```sh
uv run python scripts/mutation.py plan --out .mutation/plan.json \
    --paths packages/haywire-studio/src/haywire_studio/security/posture.py --tests="-n 4 tests/security"
uv run python scripts/mutation.py run .mutation/plan.json --out .mutation/results.jsonl
uv run python scripts/mutation.py report .mutation/plan.json .mutation/results.jsonl
```

`plan --since <commit>` takes the changed lines instead of whole files; without `--tests` the
mapping runs the whole non-browser tier. A run on GitHub with another base: *Actions →
Mutation → Run workflow*, with `since`.

## Reading a long run

`addopts` includes `-v`, so a full run emits thousands of lines and the tail is
easily buried under the studio's post-run update banner. Redirect, then read
the exit code — that is the actual pass/fail signal:

```sh
uv run pytest -m "not browser and not perf" -q > /tmp/t.log 2>&1; echo "exit=$?"
grep -E "^FAILED|^ERROR" /tmp/t.log            # what broke
grep -E "passed|failed" /tmp/t.log | tail -1   # the summary line
```

Use a timeout ≥ 600000 ms for the full suite. `--durations=25` shows where the
time goes; anything over ~5s in the non-browser suite is worth a look — a 60s
outlier is usually an accidental network call, not real work.

## Waiting

CI runners are heavily loaded: anything a test leaves to the clock fails there
sooner or later. Wait on the thing you are about to assert, never on a duration,
and never assert how long something took:

- `nav.goto_ready(page, url)` — navigate and wait for the client to be
  interactive (`data-hw-synced`, stamped last by every harness page and by
  the studio's shell). Always use this over `page.goto`.
- `nav.wait_for_canvas_settled(page)` — the canvas centres itself after
  `goto_ready` returns, through a server round trip, which moves every pin.
  Every canvas stamps `data-hw-fit-done` once the fit has run; this waits
  for the stamp, then for the transform to hold still. Call it before reading
  geometry, instead of sleeping.
- `nav.next_frames(page, n)` — for work the page defers to
  `requestAnimationFrame` (an edge repaint, a cull pass).
- A retrying `expect(locator)` assertion needs no wait in front of it at all.
- `assert nav.wait_until(page, check), "…"` polls any condition in the browser;
  `assert tests.wait.wait_until(check), "…"` in a plain test waiting on another thread, a
  timer or a server. Neither raises: each returns `False` at its timeout, so its result is
  asserted, or branched on where the code goes on either way (a watcher thread that
  dispatches only once the file is written).
- On the NiceGUI event loop (`user` and `studio_user` tests), `tests/ui/user_wait.py` has one
  wait for each kind of assertion, and each stands under an `assert`:
  - `assert await eventually(check), "…"` for something that must happen: it polls until
    `check` is true and returns `False` at its timeout, so the assertion fails with its message;
  - `assert await quiet(happened, for_s=0.5), "…"` for something that must not happen (a
    refused edit, a menu that must not open): it watches `happened` for the time it names and
    returns `False` as soon as it comes true.

  Neither raises. `tests/test_user_wait.py` fails any call of these two or of either
  `wait_until` whose result is dropped: a wait nobody reads is a sleep that can't fail
  (CS-V9, #753, #768). A test with both outcomes, a parameter that allows or refuses,
  branches: `eventually` where it acts, `quiet` where it must not.

The condition you wait on must be false *before* the action, or the wait returns
at once and the assertion races the app. Check it against the state you start
from: `to_contain_text("set")` already matches `"None|unset"`; a toolbar still up
from the previous selection already passes a visibility wait; a field the browser
scrolled into view is "in view" a frame before the canvas turns that scroll into
a pan. Wait on the whole state the assertion reads. The reverse races too: a check
that something is gone passes only until the app's next step brings it back in another
form. After a pick from the node search, "no popup" holds until the selection toolbar,
a popup too, opens over the new node (#590). Look for the one thing that must be gone,
not for anything of its kind. The same holds outside the
browser: a fake file watcher waits for the file's text, not for the file to exist
(`open(path, "x")` creates it empty). Such a test fails once on a busy runner, usually
macOS in CI, and passes on re-run: suspect the wait before calling it flaky.
CI runs a pull request's tests on macOS only when it needs them: a release PR, a change to a
path on CI's list (the code that branches on the platform, file watching, library registration
and discovery, and their tests), or the `macos` label, which the maintainer adds on request
([development.md, *Where macOS runs*](../docs/guides/development.md#where-macos-runs)). A
new test file of such code outside the listed folders is not on the list: ask for the label,
and propose the file for the list in the pull request.

The other rules:

- **Order, not latency.** To show that A does not wait for B, hold B on a gate the
  test opens after A has finished (the Farmhand stall test holds Block until
  Release reaches it), instead of timing A against B's sleep. A server that stalls
  serves Release only after Block gives up, so the test fails for a stall and for
  nothing else. Before calling a timing failure a stall, read the numbers: an
  elapsed time, measured from before B started, that is still shorter than B's
  sleep means A returned while B ran; the runner was slow.
- **Time the code reads, the test controls.** A throttle or a debounce window is
  tested with a patched clock or with timers the test fires itself
  (`test_needs.py`, `test_file_watcher.py`), not by sleeping past the window. Device Out
  takes its clock as an argument: a hold moves the test's clock on, never sleeps
  (`tests/audio/test_latency.py`). A test that needs a real thread to see a state
  within a window of the wall clock, which no such clock can stand in for, is marked
  `@linux_only` (`tests/wait.py`): macOS runners in demand wake a sleep tens of
  milliseconds late, and a CI run is not failed for the runner's load.
- **A rate is order and count:** each delivery after the previous one, none early;
  never deliveries per second. A paced real-time loop never delivers early, but a
  busy runner can deliver any block late: only the lower bound on wall-clock time
  is exact.
- **A timeout only bounds a failing run.** Make it generous (10 s and more): a
  passing run never waits for it.
- **A fake server records before it answers.** The client can finish and the test
  assert before the server thread runs its next line.

**Reproducing a race.** Uniform CPU load and Chromium CPU throttling rarely reproduce
these. Delay the one call the test races instead (a monkeypatched sleep, a delayed
server handler, a forced thread switch from a scratch pytest plugin), or record the
intermediate state in the page (a capture-phase listener logging values with
`performance.now()`).

A sleep survives only before a negative assertion ("nothing happens"), where there
is nothing to wait *for*, or where the sleep is itself the work under test. Each
carries a comment saying why. If a sleep genuinely cannot be replaced, keep it and
say why in a comment. On the NiceGUI event loop the negative wait is `quiet`, the one
sanctioned there: it names its time in the call and fails as soon as the thing happens.
