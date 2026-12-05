# No relative imports in haybale libraries

The rule: [CS-I3](../docs/reference/coding-standards.md#cs-i3-no-relative-imports-in-a-barn-library),
enforced by ruff `TID252`, scoped to `barn/**` in `pyproject.toml` (`packages/` is not
covered).

The trap behind it: hot reload's `DependencyGraph._resolve_relative_import` needs the
importing module in `sys.modules` to know whether it is a package (one dot means something
else in an `__init__.py`), so a relative import in a module not loaded yet, or mid-reload,
resolves one level off, silently, to the wrong module or none. Copying a file (node cloning
rewrites them for this reason, templates, a move between haybales) and loading one by path
(`spec_from_file_location`: "attempted relative import with no known parent package") break
them too.

**Not fixed by either style:** `from pkg import submodule` (and `from . import submodule`)
records a dependency on `pkg`, not on `pkg.submodule`.
