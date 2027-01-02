from __future__ import annotations

import re

from haywire.core.library.kinds import doc_filename  # noqa: F401  (re-exported for generate.py)
from haywire.core.node.inspector import PortInfo, SettingInfo
from haywire_studio.packaging.docs.model import ComponentRecord, LibraryDoc

#: A node page's port sections, in page order. Within a section ports keep their declaration order.
_PORT_SECTIONS = (
    ("inlet", "Inlets"),
    ("swinglet", "Swinglets"),
    ("config", "Config"),
    ("outlet", "Outlets"),
)

#: Kinds documented by their interface, with port and settings sections.
_PORT_BEARING_KINDS = ("node", "macro")

_KIND_ORDER = [
    "node",
    "macro",
    "catalog",
    "type",
    "adapter",
    "widget",
    "setting",
    "farmhand",
    "state",
    "panel",
    "editor",
    "skin",
    "theme",
]

_MARKER_RE = re.compile(
    r"<!-- marketstall:share-url:start -->.*?<!-- marketstall:share-url:end -->",
    re.DOTALL,
)
_PLACEHOLDER = (
    "<!-- marketstall:share-url:start -->\n"
    "*Subscribe URL not yet published — run `uv run --frozen haywire share --bump patch`.*\n"
    "<!-- marketstall:share-url:end -->"
)


def _visible(doc: LibraryDoc) -> list[ComponentRecord]:
    return [c for c in doc.components if not c.hidden]


def render_quickref(doc: LibraryDoc) -> str:
    """Agent steering index: registry_key — label — description, grouped by kind."""
    lines = [f"# {doc.library_id} — component index (v{doc.version})", ""]
    by_kind: dict[str, list[ComponentRecord]] = {}
    for c in _visible(doc):
        by_kind.setdefault(c.kind, []).append(c)
    for kind in _KIND_ORDER:
        recs = by_kind.get(kind)
        if not recs:
            continue
        lines.append(f"## {kind}")
        for c in sorted(recs, key=lambda r: r.registry_key):
            tags = f"  _tags: {', '.join(c.search_tags)}_" if c.search_tags else ""
            dep = "  **DEPRECATED**" if c.deprecation else ""
            lines.append(f"- `{c.registry_key}` — {c.label} — {c.description}{tags}{dep}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_overview(doc: LibraryDoc, notes: str = "") -> str:
    """Human catalog: the title, the description, the notes page, then the components by label.

    Nodes are grouped by menu category. ``notes`` is the library's notes page, placed
    verbatim between the description and the catalog with no heading of its own; an
    empty or blank one leaves the page as if there were none.
    """
    lines = [f"# {doc.label}", "", doc.description, ""]
    if notes.strip():
        lines += [notes.strip(), ""]
    return "\n".join(lines + _catalog(doc)).rstrip() + "\n"


def _catalog(doc: LibraryDoc) -> list[str]:
    """The overview's component lines: nodes by menu category, then each other kind by label."""
    lines: list[str] = []
    nodes = [c for c in _visible(doc) if c.kind == "node"]
    if nodes:
        lines.append("## Nodes")
        by_cat: dict[str, list[ComponentRecord]] = {}
        for n in nodes:
            cat = (n.menu.split("/")[0] if n.menu else "misc").title()
            by_cat.setdefault(cat, []).append(n)
        for cat in sorted(by_cat):
            lines.append(f"### {cat}")
            for n in sorted(by_cat[cat], key=lambda r: r.label):
                lines.append(f"- **{n.label}** — {n.description}")
            lines.append("")
    for kind in (k for k in _KIND_ORDER if k != "node"):
        recs = [c for c in _visible(doc) if c.kind == kind]
        if not recs:
            continue
        lines.append(f"## {kind.title()}s")
        for c in sorted(recs, key=lambda r: r.label):
            lines.append(f"- **{c.label}** — {c.description}")
        lines.append("")
    return lines


def render_component(rec: ComponentRecord) -> str:
    """Deep doc for one component, prose first and identifiers last.

    The page reads top to bottom as a person needs it: what the component is
    (description, docstring, deprecation), how to wire it (one bullet per visible
    port, grouped by direction, then settings), agent instructions, and last a
    *Reference* with port and setting ids, full type keys and kind details.
    Bullets rather than tables, so the page wraps in a narrow editor slot.
    """
    lines = [f"# {rec.label}", ""]
    if rec.description:
        lines += [rec.description, ""]
    if rec.docstring:
        lines += [rec.docstring, ""]
    if rec.deprecation:
        lines += [f"> **Deprecated:** {rec.deprecation}", ""]
    ports = [p for p in rec.ports if not p.hidden] if rec.kind in _PORT_BEARING_KINDS else []
    for direction, heading in _PORT_SECTIONS:
        section = [p for p in ports if p.direction == direction]
        if section:
            lines += [f"## {heading}", ""]
            lines += [_port_bullet(p) for p in section]
            lines.append("")
    settings = [st for st in rec.settings if st.bag != "props"] if rec.kind in _PORT_BEARING_KINDS else []
    if settings:
        lines += ["## Settings", ""]
        lines += [_setting_bullet(st) for st in settings]
        lines.append("")
    if rec.instructions:
        lines += ["## Agent Instructions", "", rec.instructions, ""]
    reference = _reference(rec, ports, settings)
    if reference:
        lines += ["## Reference", "", *reference, ""]
    return "\n".join(lines).rstrip() + "\n"


def _short_type(registry_key: str | None) -> str:
    """The name part of a type's registry key: ``lib:type:FILE_PATH`` -> ``FILE_PATH``."""
    return registry_key.rsplit(":", 1)[-1] if registry_key else ""


def _port_bullet(port: PortInfo) -> str:
    parts = f"- **{port.label or port.id}**"
    if port.data_type:
        parts += f" · `{_short_type(port.data_type)}`"
    if port.description:
        parts += f" — {_inline(port.description)}"
    if port.deprecation:
        parts += f" — **Deprecated:** {_inline(port.deprecation)}"
    return parts


def _setting_bullet(setting: SettingInfo) -> str:
    parts = f"- **{setting.label or setting.name}** ({setting.bag}) · default `{setting.default!r}`"
    if setting.description:
        parts += f" — {_inline(setting.description)}"
    return parts


def _reference(rec: ComponentRecord, ports: list[PortInfo], settings: list[SettingInfo]) -> list[str]:
    """Port and setting ids with full type keys, and the kind's declared details.

    The registry key, class and module are not here: the editor shows them in its
    *Identifiers* panel, and a reader online fetched the page by its key.
    """
    lines: list[str] = []
    if ports:
        ids = ", ".join(f"`{p.id}`" + (f" (`{p.data_type}`)" if p.data_type else "") for p in ports)
        lines.append(f"- Ports: {ids}")
    if settings:
        lines.append(f"- Settings: {', '.join(f'`{st.bag}.{st.name}`' for st in settings)}")
    for key, value in rec.extra.items():
        if value not in (None, "", [], {}):
            lines.append(f"- {key}: `{value}`")
    return lines


def coverage_report(doc: LibraryDoc) -> list[str]:
    """One line per component with a gap the author should fill. Never fabricates content.

    A node's or macro's ports without a description of their own (none, or only
    their type's) are its last gap, named by id, hidden ports included. A node
    template is not checked for them: the New Node wizard clones its ports, and
    a description it carried would pass the check in every clone.
    """
    report: list[str] = []
    for c in doc.components:
        gaps = []
        if not c.description:
            gaps.append("no description")
        # A macro and a catalog entry are documents: their prose is the
        # description alone, so the missing docstring is the format, not a gap.
        if not c.docstring and c.kind not in ("macro", "catalog"):
            gaps.append("no docstring")
        if c.build_error:
            gaps.append(f"no ports, building it failed: {c.build_error}")
        elif c.kind in _PORT_BEARING_KINDS and not c.ports:
            gaps.append("no ports")
        checks_ports = c.kind in _PORT_BEARING_KINDS and not c.template
        undescribed = [p.id for p in c.ports if not p.has_own_description] if checks_ports else []
        if undescribed:
            gaps.append(
                f"ports without a description of their own: {', '.join(f'`{pid}`' for pid in undescribed)}"
            )
        if gaps:
            report.append(f"{c.registry_key}: {', '.join(gaps)}")
    return report


_SCREAMING_SNAKE = re.compile(r"[A-Z][A-Z0-9_]*")


def _label_letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _naming_problems(c: ComponentRecord) -> list[str]:
    problems: list[str] = []
    name = c.class_name
    if not name or c.template:
        return problems
    if c.kind == "node":
        if not name.endswith("Node"):
            problems.append(f"N1 class `{name}` does not end in `Node`")
        elif _label_letters(c.label) != _label_letters(name[: -len("Node")]):
            problems.append(f"N1 class `{name}` is not its label {c.label!r} + `Node`")
        if name.startswith("Test"):
            problems.append(f"N9 class `{name}` starts with `Test`")
    elif c.kind == "widget" and not name.endswith("Widget"):
        problems.append(f"W1 class `{name}` does not end in `Widget`")
    elif c.kind == "type" and not _SCREAMING_SNAKE.fullmatch(name):
        problems.append(f"T1 type `{name}` is not SCREAMING_SNAKE")
    return problems


def naming_report(doc: LibraryDoc) -> list[str]:
    """One line per break of the component naming scheme's checkable rules.

    Checks node, widget and type class names against the rules N1, N7, N9, W1
    and T1 of ``docs/reference/component-naming.md``: one line per component,
    then one per misnamed node base class, keyed by the library id. Report
    only: a line never fails a run. A node template, and a record without
    ``class_name``, is skipped.
    """
    report: list[str] = []
    subclasses: dict[str, list[str]] = {}
    for c in doc.components:
        problems = _naming_problems(c)
        if problems:
            report.append(f"{c.registry_key}: naming: {'; '.join(problems)}")
        if c.kind == "node":
            for base in c.node_bases:
                subclasses.setdefault(base, []).append(c.class_name)
    for base, names in sorted(subclasses.items()):
        if not (base.startswith("Base") and base.endswith("Node")):
            of = ", ".join(names)
            report.append(f"{doc.library_id}: naming: N7 base class `{base}` (of {of}) is not `Base<X>Node`")
    return report


def _catalog_body(doc: LibraryDoc) -> str:
    """The README catalog: the overview without its title and notes, which the README places itself."""
    body = render_overview(doc)
    return body.split("\n", 1)[1].lstrip("\n") if "\n" in body else body


def render_readme(doc: LibraryDoc, notes: str, existing_readme: str | None) -> str:
    """README with NOTES prefix and preserved marker block.

    The block between `<!-- marketstall:share-url:start -->` and
    `<!-- marketstall:share-url:end -->` is owned by `haywire share`
    and must be preserved verbatim. If no existing README or no marker found,
    insert a placeholder marker.
    """
    marker = _PLACEHOLDER
    if existing_readme:
        found = _MARKER_RE.search(existing_readme)
        if found:
            marker = found.group(0)
    parts = [f"# {doc.label}", ""]
    if notes.strip():
        parts += [notes.strip(), ""]
    parts += [marker, "", _catalog_body(doc)]
    return "\n".join(parts).rstrip() + "\n"


def _inline(text: str) -> str:
    """*text* kept inside its bullet: each line break becomes a Markdown hard break."""
    return text.replace("\n", "  \n  ")
