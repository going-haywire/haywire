# A test never writes into `barn/`

**Symptom.** An error a test never caused shows up in an error ledger: a test that checks a
fresh ledger (`tests/studio/test_error_hooks.py` in #530), or the Errors editor of the
studio you have running while the suite runs. Or a test reads a generated file another
worker is rewriting at that moment.

**What is no longer the cause.** A library system built with watching off
(`enable_file_watching=False`, every test fixture's default) starts no watcher, whatever a
library's `@library(file_watcher=…)` says (#536). So a write by one pytest worker no longer
reaches the registries of the others, as it did in #530.

**Why the rule still holds.**

- `barn/` is the checkout's tracked source, shared by every worker of the run. A test that
  rewrites a file there races the workers that read it, and leaves the developer's tree
  changed, or reverted if it restores with git.
- The studio of the same checkout watches every editable and folder library: a test run
  while it is up makes it hot-reload each file written under `barn/`, and a reload that
  fails lands in the studio's error ledger.
- A test that turns watching on itself watches the folders of its libraries. Under `barn/`,
  any other worker's write there reaches it.

**Rule.**

- Work on a copy under `tmp_path`. The docs generator tests run `haywire docs` in a
  subprocess with the copy first on `PYTHONPATH`
  (`tests/studio/test_docs/test_generate.py`), since the generator writes where the
  imported library lives.
- A test that turns watching on uses a library under `tmp_path` and stops its own watchers
  at the end: `BaseLibrary.disable()`, or `library.file_watcher.stop()`
  (`tests/core/test_libraries/test_library_watching.py`).

**Check.** List the observers still running after a test:
`[t for t in threading.enumerate() if isinstance(t, watchdog.observers.api.BaseObserver)]`.
