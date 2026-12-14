# A write under `barn/` reaches every worker's registries

**Symptom.** A test that checks a fresh error ledger finds an error it never caused,
in one run out of several, on CI more than locally:
`Failed loading document 'haybale-testing:catalog:index' in library 'Testing'`
(#530, in `tests/studio/test_error_hooks.py`).

**Cause.** Three facts together:

- `enable_file_watching=False` only stops the *forced* watching of every library. A
  library that asks for it with `@library(file_watcher=True)` is watched all the same:
  haybale-testing, haybale-studio, haybale-graph-editor and most of `barn/`. So every
  library system a test builds, the session `library_system` fixture included, starts
  watchdog observers on the real `barn/` folders.
- Nothing stops them when the test ends: `LibrarySystemService` has no shutdown, and a
  library's watcher stops only in `BaseLibrary.disable()` or `library.file_watcher.stop()`.
- The library-root fallback routes every file under a library to every registry, and a
  `DocumentRegistry` claims a file by suffix alone. `docs/index.json`, which
  `haywire docs` writes, reaches the `CatalogRegistry`, which refuses it as a catalog
  entry and logs the refusal. The ledger is process-global, so the error lands in
  whatever ledger the worker has current, from the watcher's thread.

So one worker writing under `barn/` logs errors into the tests of other workers.

**Rule.**

- A test never writes into `barn/`. Work on a copy under `tmp_path`; the docs generator
  tests run `haywire docs` in a subprocess with the copy first on `PYTHONPATH`
  (`tests/studio/test_docs/test_generate.py`), since the generator writes where the
  imported library lives.
- A test that builds its own library system stops every library's watcher at teardown:
  `registry.get_library(name).file_watcher.stop()` for each name in
  `LibraryRegistry.list_names()` (`tests/core/test_state/conftest.py`).

**Check.** List the observers still running after a test:
`[t for t in threading.enumerate() if isinstance(t, watchdog.observers.api.BaseObserver)]`.
