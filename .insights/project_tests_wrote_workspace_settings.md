---
name: A settings path the app writes needs its own test override
description: tests keep the real workspace_root for library discovery, so any settings file derived from it that the app writes back to must be redirected separately (workspace_settings_path), or test runs write into the developer's own .haywire/settings.json
type: project
---

# A settings path the app writes needs its own test override

**Symptom:** the studio renders every node with the error skin
(`Skin 'skin-fw' not found, using error skin as fallback`), or keys like
`test.persistent.framework.name` turn up in `<repo>/.haywire/settings.json`: a test run
wrote into the developer's real workspace settings.

**The trap:** the test fixtures pass the real repo root as `workspace_root`, so library
discovery works. Any path derived from `workspace_root` that the app *writes* lands in the
developer's files. The workspace settings tier is such a path, so `create_test_injector`
redirects it separately (`HaywireModule.workspace_settings_path`) under `use_temp_settings`,
guarded by `tests/core/test_di/test_settings_path_isolation.py`. The write is easy to miss:
`registry.set_global()` only changes the tier dict; the disk write comes from a settings
descriptor's `__set__` (`save_to_json_debounced()`).

**How to apply:** a new settings tier or file derived from `workspace_root` that the app
ever writes needs its own override. To check isolation, checksum both settings files
around a full run (`shasum -a 256 .haywire/settings.json ~/.haywire/settings.json >
/tmp/b.txt`, then `shasum -a 256 -c /tmp/b.txt`); both must report OK.
