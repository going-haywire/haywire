---
name: Slow tests — the two shapes that actually cost minutes
description: A multi-second test in a suite that otherwise runs tens of milliseconds each is almost always an accidental network call paid as a timeout, or serial subprocess spawns — not real work. Also covers sys.modules.pop() teardown bugs, which produce the 'assert Foo is Foo' signature.
type: project
---

# Slow tests: the two shapes that cost minutes

A non-browser test runs in tens of milliseconds. One that takes seconds is doing something
of a different kind, and it is rarely "a lot of work". Find them first
(`--durations=25`, as in `tests/README.md`), then look for:

1. **An accidental network call, paid as a timeout.** A code path pointed at an unroutable
   host (`git@example.com:…`) does not fail fast: it blocks until the production timeout,
   then passes. **Tell:** a duration equal to a timeout constant (60 s, 30 s, 10 s). Grep
   the exercised path for `timeout=` and look for an offline fixture (a local
   `git init --bare` remote such as `bare_remote` usually exists). In the pytest process
   itself the guard of `tests/outside_connections.py` now fails such a test, naming the
   address ([tests/README.md, *Home and network*](../tests/README.md#home-and-network)); a
   subprocess is not guarded, so this tell still applies to one.
2. **Serial subprocess spawns.** A loop around `subprocess.run` that proves isolation one
   interpreter at a time. The spawns usually need to be separate, not sequential: overlap
   them with a `ThreadPoolExecutor`.

## `sys.modules.pop()` in a teardown is not cleanup

**Signature:** `assert <class X> is <class X>` fails with two identical reprs. A test that
planted a fake module and cleans up with `sys.modules.pop()` *removes* an entry that
existed before, so the next importer re-executes the module and builds a second set of
classes; anything holding the originals then fails `is`.

- **It needs two files:** a test that imports the real module must run first, so it shows
  only under selections that order them that way (`-m unit`, not the full suite).
- **Restoring only what you planted is not enough:** `remove_library()` ejects every
  `haybale_core.*` submodule by prefix, including ones the test never touched. Snapshot and
  restore `sys.modules` **by prefix**.

The same signature comes from a registry scan that passes `force_reload=True` on an initial
(non-hot-reload) scan of a module already in `sys.modules`; check new call sites of
`module_scan_for_classes` first. See also
[feedback_barn_module_reload_test_trap.md](feedback_barn_module_reload_test_trap.md).
