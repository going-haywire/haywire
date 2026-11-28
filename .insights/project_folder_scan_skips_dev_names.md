---
name: A component file named with "_dev" or "dev_" is never registered
description: The registry folder scan skips every file whose name contains "dev_" or "_dev" by default, so audio_devices_state.py or a dev_tools.py is silently left out, with no error
type: project
---

**A registry's folder scan leaves out every `.py` file whose name contains `dev_` or `_dev`**
(`FolderScanMixin.folder_scan_for_pyfiles`, `haywire/core/registry/folder_scan.py`): those are the
default `exclude_patterns` of `BaseLibrary.add_folder_to_registry`, meant for scratch files.
The match is a substring of the whole file name, so ordinary words hit it: `audio_devices_state.py`
and `midi_device_list.py` are both skipped; `devices_state.py` is not.

Nothing reports it. The module is never imported by the scan, the class is not in its registry,
and the library loads without an error; the component is simply missing (no editor in its slot,
`ctx.app_data[MyState]` raises `KeyError`, `haywire docs` writes no page for it).

**Check:** a state, editor, node or panel that does not appear while its import works by hand
(`python -c "import haybale_x.states.my_state"`): look at its file name first. Name files
without `dev_`/`_dev` (`devices_state.py`), or pass `exclude_patterns` explicitly.
