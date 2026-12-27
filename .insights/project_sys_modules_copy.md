---
name: Iterating sys.modules while a thread imports
description: A loop or comprehension straight over sys.modules (or its .items()/.keys()) raises 'dictionary changed size during iteration' when another thread imports meanwhile; copy it first with list(sys.modules)
type: project
---

`sys.modules` is a plain dict that any thread changes when it imports. A loop, a list or
dict comprehension, or a generator straight over it, its `.keys()` or its `.items()`,
steps through the dict in Python bytecode, and the GIL can pass to another thread between
two steps. When that thread imports a module meanwhile, the loop raises
`RuntimeError: dictionary changed size during iteration`.

In tests the other thread is usually the app's own: a hot reload's worker, a page's
background task, a library watcher. The failure comes once in many runs, under load, most
often in a teardown that drops a test library's modules by prefix.

**How to apply:** copy first, then filter. `list(sys.modules)` and
`list(sys.modules.items())` copy the dict in one C call, which does not hand the GIL to
another thread part way through:

```python
for name in [m for m in list(sys.modules) if m == prefix or m.startswith(prefix + ".")]:
    del sys.modules[name]

kept = {name: module for name, module in list(sys.modules.items()) if name.startswith(prefix)}
```

A check for one key (`name in sys.modules`, `sys.modules.get(name)`, `pop`) needs no copy.
Removing by prefix has a trap of its own:
[project_slow_test_outliers.md](project_slow_test_outliers.md), *`sys.modules.pop()` in a
teardown is not cleanup*.
