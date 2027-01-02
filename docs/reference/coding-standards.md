---
status: draft
version: dev
doc_template: reference
scope: The rules Python code in this repository is written and reviewed by — what tools enforce, what review checks, and which rules also protect authors' libraries
see-also:
  - design-principles.md
  - component-naming.md
  - ../architecture/errors/errors-arch.md
---

# Coding standards

These rules hold for all Python in this repository: `packages/`, `barn/`, `tests/` and
`scripts/`. A review cites a rule by its ID ("breaks CS-E2"). The node templates that
`haywire init` and the New Node wizard copy into authors' libraries follow every rule.

## How to read a rule

Each rule has a stable ID, `CS-<area><n>`, and these lines:

- **Why**: what goes wrong without it.
- **Example**: ✗ the wrong form, ✓ the right one.
- **Enforced by**: the tool that checks it, or *review*. Review skips what a tool checks.
- **Scope**: *repo* is this repository's house style. *libraries too* means the rule
  protects a mechanism that also runs in an author's library (hot reload, annotations
  the framework reads, docstrings the studio displays), so a library that ignores it breaks.

Formatting, line length (109) and the lint rules in `[tool.ruff]` and `[tool.mypy]` of
the root `pyproject.toml` are part of this standard; the comments there say why each is
on. Run them as [Checks](../guides/development.md#checks) describes.

## Adding or changing a rule

A rule belongs here only when all three hold:

1. No tool can check it. A rule a tool can check is a line of config instead.
2. Breaking it has cost something in this repository: a bug, rework, a trap in
   `.insights/`, a review comment that keeps coming back. The proposal names that evidence.
3. It is specific to haywire, or the code disagrees with itself on it.

Changes go through a pull request the maintainer reads line by line, like any file that
steers agents. When a tool starts enforcing a rule, the rule shrinks to one line and its
**Enforced by** names the tool. A dropped rule keeps its ID as `CS-X9 · retired`, with one
line saying why, so old citations still resolve.

---

## D · Docstrings and comments

A docstring tells a caller what the code does and how to use it. A comment tells a
maintainer why a specific line is written the way it is. Everything else belongs
somewhere else.

### CS-D1 · Each kind of information has one place

| Information | Place |
|---|---|
| What it does, arguments, return value, exceptions, side effects, observable edge cases | Docstring |
| Usage example, when correct use isn't obvious from the signature | Docstring |
| What implementers of an overridable method or Protocol must guarantee | Docstring |
| Why a non-obvious line is written the way it is | Comment on that line |
| What changed and what it used to be | Commit message |
| Design reasoning and rejected alternatives | ADR in `docs/adr/`; a comment may point to it (`# See ADR 0017.`) |
| Meaning of domain terms | [Glossary](glossary.md) |
| Behavior of another class or function | That component's docstring; reference it instead of restating it |

**Why**: information in the wrong place goes stale where nobody looks for it.
**Enforced by**: review. **Scope**: repo.

### CS-D2 · A docstring states the contract, for a reader who sees only the signature

- Start with a one-line summary of what the code does or returns ("Return ...",
  "Reset ...", "A setting that ..."). It must make sense alone in an IDE tooltip.
- Describe behavior, not implementation.
- State edge cases as outcomes: "Returns ``None`` if the pin isn't promoted." Don't
  explain why the outcome is right.
- In user-facing API (settings, node base classes, anything a library author touches),
  use the words users see in the UI. Keep internal terms (bag, cell, tier, descriptor) to
  internal code.
- Refer to another component by name ("See ``DataField.accepts_absence``.") instead of
  describing what it does.
- Don't describe callers. Test: if the sentence would become false when some other code
  changes, it describes that code, not this one.
- Keep timing and threading guarantees that callers or implementers rely on: "Called once
  when the edge is built, so the result must not depend on the current value."

Before writing a sentence, check: can the caller act on it? Would it stay true if the
implementation were rewritten with the same behavior? Does it mention the past or a
rejected alternative? Only a yes, yes, no sentence goes in.

✗

```python
def _element_type(self) -> type[IType] | None:
    """The wrapped IType, read off the cell rather than declared here.

    ``type_cls``, NOT ``get_stored_type()``: the two deliberately disagree
    for a wrapper field. ``type_cls`` is what the field IS ... (five more lines)
    """
    wrapper = self.port.data.type_cls
```

✓

```python
def _element_type(self) -> type[IType] | None:
    """Return the element type of this row's wrapper field (``INT`` for ``OPTIONAL[INT]``), or ``None``."""
    # type_cls, not get_stored_type(): the stored type is already the element type.
    wrapper = self.port.data.type_cls
```

**Why**: callers read docstrings in tooltips and Component Docs; narration and rationale
there bury the contract and go stale with the implementation.
**Enforced by**: review. **Scope**: repo.

### CS-D3 · Arguments, return values and exceptions are documented when the type doesn't say it

- Document an argument or return value of a plain type (`str`, `int`, `float`, `bool`),
  `dict`, `list`, `tuple`, `Any`, a union or a callable: what the value represents, plus
  whichever apply: units, valid range, format, allowed values, what `None` means, where
  to get one.
- Skip the entry for a documented framework class, and when the name alone says
  everything (`label: str`; but `port_id: str` needs one if ids have a format).
- A precise name or type beats an explanation: `timeout_s: float` needs no "in seconds".
  Choose names and types so that fewer entries are needed.
- Document every exception a caller can reasonably handle, with the condition that
  raises it.
- Sections in this order: `Args:`, `Returns:`, `Raises:`, then the example. In a private
  helper, a phrase in the summary is enough.

```python
Args:
    iou_threshold: Minimum overlap between two boxes, from 0 to 1, for the
        lower-scoring box to be dropped.
    port: The port to connect.   # ✗ delete: framework type, clear name
```

**Why**: the entry carries what the signature can't; an entry that repeats it is noise.
**Enforced by**: review. **Scope**: repo.

### CS-D4 · Public classes, and public functions whose use isn't obvious, have an example

- Show each typical way to use it: the plain call, and every argument, context block or
  mode that changes the result, each with a short comment on its effect. Never cut a
  correct example to save space.
- Examples must be correct for the current code; take them from the tests and real call
  sites.
- In reST docstrings, the example follows the sections, introduced by `Example::` and
  indented. In displayed docstrings (CS-D5), use a fenced block.

**Why**: an example is the fastest way to use an API correctly, and a wrong one is worse
than none. **Enforced by**: review. **Scope**: repo.

### CS-D5 · Displayed docstrings are Markdown in the user's words; all others are reST

**Displayed docstrings** are the class docstrings of registered components (nodes,
types, widgets, skins, panels, and anything else the studio shows in Component Docs or
returns from `describe_component`). They are user documentation rendered as Markdown:

- single backticks for code: `OPTIONAL[INT]`;
- fenced code blocks with a language tag, not indented blocks;
- no reST: no double backticks, no `::`, no roles like `:class:`;
- the words users see in the UI, with internals left out.

**All other docstrings** (methods, functions, modules, non-component classes) use reST:
double backticks for code, and `::` followed by an indented block for examples.

**Why**: the studio renders a component's class docstring as Markdown; reST shows up as
literal markup in Component Docs and in what Farmhand returns.
**Enforced by**: review. **Scope**: libraries too.

### CS-D6 · A comment says why, in the present tense, on the line it explains

- Explain why, not what. If a better name or a small helper would make the code say it,
  change the code instead.
- Write about the code as it is now, on the line it explains, not in the docstring.
- Aim for one or two lines. A comment longer than four lines is usually design reasoning
  that belongs in an ADR.
- Leave markers (`# TODO`, `# noqa`, `# type: ignore`, `# pragma`, licence headers) as
  they are.

**Why**: a comment that narrates the code or its history drifts from it.
**Enforced by**: review. **Scope**: repo.

### CS-D7 · Docstrings and comments never carry history, argument or session reasoning

- No history: "used to", "previously", "no longer", "was changed to". Git keeps it.
- No arguments against alternatives: "NOT X", "deliberately", "rather than". Say what
  the code does. Where a maintainer could plausibly reintroduce a bug, one present-tense
  line is enough: `# type_cls, not get_stored_type(): the stored type is already the element type.`
- No reasoning from the work session that produced the code.
- No emphasis in ALL CAPS or bold. If a word needs emphasis to be understood, rewrite the
  sentence.

**Why**: these read as contract and aren't; they are where agent-written text drifts most.
**Enforced by**: review. **Scope**: repo.

### CS-D8 · Length follows the kind of code

Counting prose lines only (examples, section entries and blank lines don't count):

- Private helper: one line; up to about five with edge cases. No docstring is fine when
  the name says it all.
- Public function or method: summary plus up to about ten lines.
- Public class: summary, when to use it, an example, edge cases; rarely over 20 lines.
- Module: what it contains and when to use it; rarely over 25 lines.

These are guides, not limits: cut rationale, history and narration, never contract.
**Enforced by**: review. **Scope**: repo.

### CS-D9 · Docstring shape follows the Google convention

Summary on the first line, a blank line after it, sections as in CS-D3.
**Enforced by**: ruff `D2xx`/`D4xx` (Google convention, without D415 and D417); in tests,
the summary line (D205) by review. **Scope**: repo.

---

## T · Typing

### CS-T1 · Annotations use the modern syntax

`list[str]`, `X | None`, `A | B`, `Self`, `def f[T](x: T) -> T`, and `Callable` from
`collections.abc`; never `List`, `Optional`, `Union` or a `TypeVar` for a plain generic.
**Enforced by**: ruff `UP`. **Scope**: repo.

### CS-T2 · Every module starts with `from __future__ import annotations`

Forward references then need no quotes: ✗ `-> "Graph"` ✓ `-> Graph`.
**Enforced by**: ruff `I002` and `UP037`. **Scope**: repo.

### CS-T3 · A type in an annotation the framework reads at runtime is imported at runtime

The framework resolves annotations with `get_type_hints` or `inspect.signature` on
settings classes, state classes, Farmhand tools and node worker methods. With CS-T2,
every annotation is a string resolved at that moment against the module's globals, so a
name imported only under `TYPE_CHECKING`, or a class defined inside a function (a test,
typically), raises there, far from the import.

✗

```python
if TYPE_CHECKING:
    from my_library.devices import Camera

class CameraState(AppState):
    camera: Camera | None = None   # get_type_hints(CameraState) raises NameError
```

✓ import `Camera` at module level. If that is a cycle, annotate with a type that resolves
at runtime (`SessionState.session` is annotated `weakref.ref` for this reason) rather
than hiding the import under `TYPE_CHECKING`.

**Why**: the failure is silent until the class is read, often at registration or in an
agent's tool call. **Enforced by**: review. **Scope**: libraries too.

### CS-T4 · Public functions and methods are fully annotated

Every parameter and the return value, `-> None` included. Private helpers and UI
callbacks may omit annotations; a signature is never half annotated.
**Why**: a half-typed signature looks checked and isn't; mypy skips the body of an
unannotated function.
**Enforced by**: mypy `check_untyped_defs` for the bodies, `disallow_incomplete_defs`
(planned) for half-annotated signatures; review for the public surface. **Scope**: repo.

### CS-T5 · Every escape hatch names its code and its reason

`# type: ignore[code]`, `# noqa: RULE` and `cast()` carry a reason on the same line or
the line above, unless the code says it (`import-untyped`). An escape hatch that no
longer suppresses anything is deleted.

✗ `value = cast(int, raw)` ✓ `value = cast(int, raw)  # the INT widget only ever stores int`

**Why**: an unexplained suppression is never removed, and a stale one hides the next real
error on that line.
**Enforced by**: mypy `ignore-without-code` and `warn_unused_ignores`; ruff `PGH004` and
`RUF100`; review for the reason. **Scope**: repo.

### CS-T6 · `Any` only where the type is unknowable

At a real boundary: parsed JSON or TOML, a `**kwargs` passthrough, an untyped third-party
API. Not as a stand-in for a type nobody worked out.
**Why**: `Any` switches checking off for everything it touches, silently.
**Enforced by**: review, for new code. **Scope**: repo.

---

## E · Errors

How failures reach the error ledger, and the list of named boundaries, is
[errors-arch.md](../architecture/errors/errors-arch.md). These rules cover how ordinary
code raises and catches.

### CS-E1 · A rejection correct code can reach is a `Refusal`

Bad input, a stale id after another session's edit, a name collision: raise `Refusal`
(`haywire.core.errors`, and `haywire.api` for libraries). Anything only a bug can reach
raises any other exception. Never `ValueError` for an expected rejection.
**Why**: a `Refusal` goes back to the user or agent with its own message; anything else is
recorded as a failure in the ledger.
**Enforced by**: review. **Scope**: libraries too.

### CS-E2 · A broad `except` is a boundary or best-effort code that logs

`except Exception` appears only:

- at a named boundary, which calls `report_failure`
  ([errors-arch, *The boundaries*](../architecture/errors/errors-arch.md#the-boundaries)), or
- in best-effort code (cleanup, teardown, an optional feature) that logs with
  `exc_info` and says on the line why a failure there is harmless.

Never a silent `pass`, `continue` or `return`.

✗

```python
try:
    watcher.stop()
except Exception:
    pass
```

✓

```python
try:
    watcher.stop()
except Exception:
    # Teardown: a watcher that fails to stop dies with the process.
    logger.debug("watcher stop failed", exc_info=True)
```

**Why**: a swallowed exception is the silent failure this codebase loses the most time to.
**Enforced by**: ruff `S110`/`S112` in `packages/` and `barn/` (a silent `pass` or
`continue`); review for a silent `return`. **Scope**: repo.

### CS-E3 · Catch the narrowest exception the code expects

✗ `except Exception` around a dict lookup ✓ `except KeyError`.
**Why**: a broad catch turns an unrelated bug into the expected fallback.
**Enforced by**: review. **Scope**: repo.

---

## I · Imports

### CS-I1 · Imports are sorted: standard library, third party, first party

**Enforced by**: ruff `I` with `known-first-party`. **Scope**: repo.

### CS-I2 · Dependencies point one way

`haybale-*` → `haywire-studio` → `haywire-core`; libraries import the framework through
the Author API (ADR 0084). **Enforced by**: ruff `TID251`. **Scope**: libraries too
(`haywire init` configures it).

### CS-I3 · No relative imports in a barn library

**Why**: hot reload resolves a library's modules through `sys.modules` and mis-resolves a
relative import mid-reload, silently. **Enforced by**: ruff `TID252` (barn/ only).
**Scope**: libraries too.

### CS-I4 · An import inside a function names its reason

Imports are at module level. A local import is allowed for one of three reasons, named
in a short comment:

- `# cycle: <module> imports this one`;
- a heavy or optional dependency (`torch`, `cv2`, a model hub), loaded only when used;
- `# reload:` a barn module that must be looked up fresh after a hot reload.

✗

```python
def load(self):
    from haywire.core.graph import BaseGraph
```

✓

```python
def load(self):
    from haywire.core.graph import BaseGraph  # cycle: graph imports node, node imports this
```

**Why**: an unexplained local import is the one the next reader tidies to the top and
turns into a cycle or a stale reference after reload. Tests follow
[tests/README.md](https://github.com/going-haywire/haywire/blob/master/tests/README.md).
**Enforced by**: review. **Scope**: repo.

### CS-I5 · A third-party requirement has a floor, and a cap only for a known break

`"numpy>=1.26"`, not `"numpy"` (any version, so the resolver may pick one that does not
build) and not `"numpy==2.3.5"` (refuses every other version). The floor is the oldest
version known to work. It goes up only for a feature or fix the code needs, with the
reason in a comment when the code doesn't make it obvious. A cap (`<2`) or an exact pin
names the break it guards. Internal `haywire-*` and `haybale-*` floors follow ADR 0087
instead.

**Why**: a library installs next to others in one environment. A floor with no reason
(`opencv-contrib-python>=5.0.0.93`) kept visiongraph 1.3.0 from installing (ADR 0095).
**Enforced by**: the `floors` CI job (each floor works) and review (a reason for every
cap, and for a floor the code doesn't explain). **Scope**: libraries too.

---

## S · State and dependency injection

### CS-S1 · An app-scoped service comes from the injector

Services are provided by `HaywireModule` (`haywire.core.di.config`) and reach the objects
the injector builds through their constructors.
**Why**: a service reached any other way can't be replaced in a test or an embedding.
**Enforced by**: review. **Scope**: repo.

### CS-S2 · Objects the injector doesn't build read services through `haywire.core.di.context`

Nodes, ports, edges and other objects built from graph data or by authors' code call an
accessor such as `get_node_factory()`. Adding an accessor is an architecture decision
for the maintainer.
**Why**: these constructors are author-facing and rebuilt by hot reload, so they can't
take services as arguments; each accessor is process-wide state.
**Enforced by**: review. **Scope**: repo.

### CS-S3 · No other module-level mutable state

A module-level variable that changes after import is allowed only for a process-wide
fact, named by its kind and commented with why it is process-wide: an
[observable store](glossary.md) (error ledger, activity tracker), a strategy hook (a
module-level strategy whose absence is a valid mode, such as the access provider), or a
process switch (GC freeze, GIL switch). A new one is an architecture decision for the
maintainer.
**Why**: module state outlives sessions and survives or resets across hot reload in ways
tests don't show; see
[the DI context trap](https://github.com/going-haywire/haywire/blob/master/.insights/project_settings_registry_construction_side_effects.md).
**Enforced by**: review. **Scope**: repo.

### CS-S4 · Never `ContextVar` for app state

**Why**: a hot-reloaded module captures a different `ContextVar` instance than the rest of
the app, so lookups miss silently; see
[project_di_context.md](https://github.com/going-haywire/haywire/blob/master/.insights/project_di_context.md).
**Enforced by**: review. **Scope**: repo.

---

## L · Logging and output

### CS-L1 · Each module logs through `logging.getLogger(__name__)`

**Why**: the logger tree follows the package tree, so one setting silences or raises a
whole library. **Enforced by**: review. **Scope**: repo.

### CS-L2 · `print` only for a command-line tool's output to its user

Everything else logs. **Why**: an embedder of the library system or a test can't silence
a print. **Enforced by**: ruff `T20`, with per-file ignores for the CLI modules and scripts
(`pyproject.toml`, `barn/ruff.toml`) and a `noqa: T201` for each other print that stays.
**Scope**: repo.

### CS-L3 · Log levels mean the same everywhere

| Level | For |
|---|---|
| `DEBUG` | diagnostics a developer turns on |
| `INFO` | lifecycle a user would recognise: a library loaded, a graph saved |
| `WARNING` | degraded but working: a fallback taken, a setting ignored |
| `ERROR` | a failure; on a pathway the ledger covers, report it with `report_failure` instead of `logger.error` |

**Why**: a `logger.error` on a ledger pathway is a failure the Errors editor never shows
([errors-arch](../architecture/errors/errors-arch.md#the-boundaries)). **Enforced by**: review. **Scope**: repo.

### CS-L4 · A command that changes things never prompts; it acts, and `--dry-run` previews

Every command-line tool (a `haywire` subcommand, a script under `scripts/` or a skill's
`scripts/`) takes all it needs from its flags. Run plainly, it does the work. With
`--dry-run` it runs the same checks, prints what it would do, writes nothing, and exits 0
when the real run would go ahead. No `input()` y/N, and no `--yes`, `--apply` or `--force`
to get past one.

Two exceptions:

- A command that deletes something it can't restore lists by default and acts on `--yes`
  (`finish.py --sweep`).
- Credentials are typed, never passed as flags, which would leave them in the shell's
  history: `haywire auth` asks for the username and password (`getpass` for the password),
  and `haywire user` for a new password. It asks nothing else.

**Why**: an agent's shell keeps stdin open and sends nothing, so a prompt hangs the run
(`haywire rename --map` in the S4 library tasks, #201). A tool's safety is its own checks
and its undo (a clean tree before a rewrite, a rollback on failure), not a question the
user answers by reflex.

**Example**:

```python
# ✗
if not args.yes and input("Proceed? [y/N] ").strip().lower() != "y":
    return 1

# ✓
print(render_plan(plan))
if args.dry_run:
    print("Dry run — nothing was changed.")
    return 0
```

**Enforced by**: review. **Scope**: repo.

---

## V · Tests

A test earns its place by what it protects. Four properties decide that
([Khorikov](#sources-for-tests), ch. 4):

- **Protection against regressions**: it fails when a behaviour someone relies on breaks.
- **Resistance to refactoring**: it stays green when the code changes and the behaviour
  does not.
- **Fast feedback**: it runs in the cheapest tier that can see the behaviour.
- **Maintainability**: a reader sees what it checks and why.

The rules below apply them to Haywire. The general reasoning is in the
[sources](#sources-for-tests). A bad pattern goes by its name in the
[Open Catalog of Test Smells](https://test-smell-catalog.readthedocs.io/) ("Fragile Test",
"Eager Test"), so a review comment or a deletion can cite it. Running tests, tiers,
fixtures and waiting are in
[tests/README.md](https://github.com/going-haywire/haywire/blob/master/tests/README.md).

### CS-V1 · A test is kept or deleted for what it protects, not for how its assertion looks

To delete a test, name the property it fails or the smell it has ("Fragile Test: pins the
label", "duplicate of `test_x`: same path"). An assertion on object identity, a surface
id or a count can be the only guard of a real behaviour. Read the docstring (CS-V7), and
check with coverage whether another test still runs the code.

**Why**: the purge in #435 (PR #436, closed) judged each test by the shape of its
assertion. Of a random 27 it deleted, 9 guarded behaviour no other test covers. Line
coverage fell from 82.8 % to 76.6 %, and branch coverage from 74.3 % to 65.2 %.
**Enforced by**: review. **Scope**: repo.

### CS-V2 · A test goes through a seam

A seam is a boundary someone depends on. Test at the cheapest seam that can see the
behaviour:

| Seam | Who depends on it | The test |
|---|---|---|
| Graph model and execution | users' graphs | build a graph in code, run it, check outputs and state |
| Saved files | old graphs and haystacks | load a frozen copy under `tests/`; save and reload |
| Library contract (registries, DI, hot reload, the component canons) | library authors | register a small library and use the component through the framework |
| UI without a browser | users | NiceGUI's `user` fixture: act, then check what is shown |
| Farmhand tools, CLI | agents, scripts | input to result: error code, exit code, `STATE:` and `NEXT:` lines |
| Browser | users | Playwright, only for what the `user` fixture can't see (CS-V8) |

Never through a private member, the source text or a signature.

✗

```python
assert "depth" in inspect.signature(StackedNodeSkin._render_group).parameters
```

✓ render a nested group and check that its rows are indented.

**Why**: a test that restates the code breaks on every refactor and passes every bug: the
change-detector test ([Google Testing Blog](#sources-for-tests)).
**Enforced by**: review; ruff `TID251` on `inspect.signature`, `inspect.getsource` and
`inspect.getsourcelines` in `tests/` (`tests/ruff.toml`); a scan of a whole module for an
invariant (its imports, its layering) keeps a `noqa` with its reason; `scripts/test_seams.py`
in CI, whose counts of private reads and `__new__` builds per file (`tests/seam_baseline.json`)
may only fall. The private count leaves out a settings bag's framework members
(`bag._to_dict()`, `bag._subscribe(cb)`): by the
[field-name rule](glossary.md#settings-system) they are the bag's API. They are the `_` methods
of `Settings` that its docstring names or that production code reads from outside
`settings.py`, found in the code on each run. **Scope**: repo.

### CS-V3 · A double stands only at the edge of the process

Fake what the test can't control: audio devices, the network, the clock, subprocesses,
model downloads. Everything inside the process is real: a graph, a library system
(`graph_with_library_system`), the injector (`test_injector`), a registry. Check the state
or the output the code leaves behind, not the calls it made to other Haywire code.

✗ (`tests/core/test_graph/test_clipboard_payload.py`, before #772)

```python
wrapper = MagicMock()
...
build_clipboard_payload(g, ["n1"], [])
wrapper.serialize.assert_called_once_with(include_data=True)
```

✓ copy a real node with a value set, paste it, and check that the pasted node has the
value.

**Why**: a mock of Haywire's own code passes while the real code is broken, and it breaks
when the code is refactored ([Software Engineering at Google](#sources-for-tests), ch. 13).
`master` carries 553 call assertions in 101 test files. A mock graph behaves unlike a real
one: [project_execution_group_lock_order.md](https://github.com/going-haywire/haywire/blob/master/.insights/project_execution_group_lock_order.md).
**Enforced by**: review; `scripts/test_seams.py` in CI, whose counts of mocks and call checks
per file (`tests/seam_baseline.json`) may only fall. **Scope**: repo.

### CS-V4 · One behaviour per test, and one case per path and per boundary

The name states the behaviour as a sentence (`test_a_submitted_questionnaire_offers_discard_only`),
not the method it calls. A parametrized case belongs if it takes a different path through
the code or sits on a boundary: for a comparison, the equal values as well as one on each
side; for a range, each end. `import a; import b` and `import a, b` parse differently, so
both stay; a second number inside the same range adds nothing.

**Why**: a test of several behaviours hides which one failed (Eager Test). A case that
repeats another adds run time and no protection, but a missing boundary lets a bug
through. In a trial for #435, Control Switch tests with one case above and one below
each operator passed with `>` written as `>=`, and missed three of four such bugs; the
equal case catches each of them.
**Enforced by**: review. **Scope**: repo.

### CS-V5 · A test doesn't test Python, pydantic or NiceGUI

✗ `pytest.raises(FrozenInstanceError)` on a frozen dataclass; a default argument restated.
✓ a default tested where a user sees its effect.

**Why**: such a test fails only when the library itself breaks, which that library's own
tests catch. `master` has six files that check `FrozenInstanceError`.
**Enforced by**: review. **Scope**: repo.

### CS-V6 · A test never pins wording

Error and validation messages, hints, tooltips, labels, placeholders, empty-state text,
dialog sentences, and prose for the command line or agents are rewritten whenever a
reader misunderstands them, and that must not break the suite. A test may check:

- that a message exists (non-empty, a notification shown, the exception type);
- the facts it carries: a file path, a node or port name, an id, a count, a value;
- names with a function: a command the user types, a tool or parameter an agent calls,
  an error code, a protocol marker (`STATE:`, `STOP:`), a URI;
- text the test itself supplies (a fixture's description passed through).

For `pytest.raises(ValueError)`, which ruff (PT011) requires a `match=` for, match one of
those facts, never a phrase. To tell two refusals apart, check the state each leaves
behind, or the fact each names.

**Why**: a wording fix broke tests that checked no behaviour; #165 pruned them.
**Enforced by**: review. **Scope**: repo.

### CS-V7 · A test says why when its assertion doesn't

A test whose assertion checks a mechanism (object identity, a surface id, a call count)
states in its docstring the behaviour it guards. A regression test names its bug: the
issue (`#123`) or the `.insights/` file.

✓

```python
def test_a_selection_keeps_the_same_select(...):
    """Rebuilding the select on a pick would close its dropdown after every value."""
```

**Why**: of the 9 tests the purge in #435 deleted wrongly, 4 carried their reason and were
judged by their assertion anyway (CS-V1). The other 5 said nothing, and only coverage
showed what they protected.
**Enforced by**: review. **Scope**: repo.

### CS-V8 · A test runs in the cheapest tier that can see the behaviour

In order: a plain call, the NiceGUI `user` fixture, the browser. A browser test is for
layout, geometry, drag, focus, scrolling and JavaScript; a test that only clicks and
reads text belongs to the `user` fixture.

**Why**: on `master` at `-n 4`, 459 browser tests take 264 s and 10,964 others take 272 s,
so a browser test costs about 23 times as much.
**Enforced by**: review. **Scope**: repo.

### CS-V9 · A test can fail

Before it checks that something holds, a test makes sure the thing is there: `all()`,
`every()` and a loop are true of nothing, a wait that times out returns `False` without
raising, and a locator that finds no element finds no fault in it. Plant the bug the test
is for (delete the call, flip the condition) and see it fail.

✗ (`tests/ui/harness/test_inspector_gate.py`, before #442)

```python
assert page.evaluate("(sel) => [...document.querySelectorAll(sel + ' *')]"
                     ".every((el) => !window.hwAccess.isGated(el))", info)
```

✓ check first that the panel drew its rows, then that none of them is gated:

```python
expect(page.locator(f"{info} .q-btn").first).to_be_visible()
```

**Why**: a test that cannot fail protects nothing and still counts as coverage. The
inspector-gate check above passed on a panel with no rows; only a text locator, which
CS-V6 removes, had kept it honest. In the purge passes of #441 and #442, planted bugs
found 6 behaviours no test guarded.
**Enforced by**: review, with a planted bug for each test written or deleted;
mutation testing of changed code, nightly. **Scope**: repo.

### CS-V10 · An expected value comes from outside the code

It comes from the requirement, the docs, an issue, or values the test itself sets up,
never from the code's own output. For a test written from existing code:

- A test whose only source is the current behaviour says so in its docstring, as
  `tests/share_pipeline/test_public_surface.py` does ("A characterization test").
- When the current behaviour looks wrong, the test doesn't pin it: report the behaviour
  as a finding.
- A failing test isn't changed to match the code until it is clear which of the two is
  wrong.

✗ (`tests/studio/test_docs_gen/test_extract.py`, before `4e189044e`) the code's own
two-way split, which reported every config port as an outlet:

```python
for p in n.ports:
    assert p.direction in ("inlet", "outlet")
```

✓ (`tests/core/test_node/test_inspector.py`) the direction the node under test declares,
here with `INT.as_config("port_count", ...)`:

```python
by_id = {p.id: p.direction for p in inspector.ports()}
assert by_id["port_count"] == "config"
```

**Why**: a test that expects a bug passes while the bug is there and fails on the fix, as
the ✗ above did (`cb3396c64`). Planted bugs and mutation testing (CS-V9) don't catch it:
they change the code, the test fails, and it looks like a good one. In #533 a rewritten
test passed in some runs and failed in others, because the code made an arbitrary node
active. The test was dropped and the behaviour reported as #539; #543 fixed the code and
added the test.
**Enforced by**: review. **Scope**: repo.

### Sources for tests

- Vladimir Khorikov, *Unit Testing: Principles, Practices, and Patterns*,
  [ch. 4, the four pillars](https://livebook.manning.com/book/unit-testing/chapter-4).
- Kent Beck, [Test Desiderata](https://medium.com/@kentbeck_7670/test-desiderata-94150638a4b3):
  the properties of a good test, and why one is given up only for a more valuable one.
- *Software Engineering at Google*,
  [ch. 12, Unit Testing](https://abseil.io/resources/swe-book/html/ch12.html), and
  [ch. 13, Test Doubles](https://abseil.io/resources/swe-book/html/ch13.html).
- Google Testing Blog:
  [Test Behaviors, Not Methods](https://testing.googleblog.com/2014/04/testing-on-toilet-test-behaviors-not.html);
  [Prefer Testing Public APIs](https://testing.googleblog.com/2015/01/testing-on-toilet-prefer-testing-public.html);
  [Change-Detector Tests Considered Harmful](https://testing.googleblog.com/2015/01/testing-on-toilet-change-detector-tests.html).
- [The Open Catalog of Test Smells](https://test-smell-catalog.readthedocs.io/), after
  Gerard Meszaros, *xUnit Test Patterns*.

---

## See also

- [Component naming](component-naming.md): names of nodes, types and other components.
- [Design principles](design-principles.md): what the framework refuses and how
  machinery is shaped.
- [Errors architecture](../architecture/errors/errors-arch.md): boundaries and the ledger.
- [tests/README.md](https://github.com/going-haywire/haywire/blob/master/tests/README.md):
  how tests are written.
- [.insights/INDEX.md](https://github.com/going-haywire/haywire/blob/master/.insights/INDEX.md):
  known traps, NiceGUI and async among them.
