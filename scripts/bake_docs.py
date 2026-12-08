"""Bake the full ``docs/`` tree to pure markdown for the haywire-core wheel.

Farmhand serves docs to the attached agent as MCP resources. Raw ``docs/`` is
unservable in four ways: ``--8<--`` snippet directives ship unexpanded,
relative ``.md`` cross-links don't resolve over MCP, and relative source-file
links (``../../../barn/...``) point at paths that don't exist in the wheel and
already 404 on the published site; pictures are not in the wheel. This script
fixes all four at build time:

1. **Snippet expansion** — every ``--8<-- "file:section"`` is expanded to the
   referenced source via ``pymdownx.snippets.SnippetPreprocessor`` (markdown →
   markdown, no HTML; ``mkdocs-material`` never enters the wheel).
2. **Cross-doc ``.md`` links** — rewritten to ``farmhand://docs/<path>`` URIs the
   agent passes straight to ``read_resource``.
3. **Source-file link targets** — rewritten to versioned GitHub blob/tree URLs
   ``https://github.com/going-haywire/haywire/blob/v{version}/<repo-path>``.
4. **Pictures under ``docs/``** — rewritten to their URL in the release line's version
   of the published site (``site_url`` in ``mkdocs.yml`` plus ``0.6/`` for v0.6.11), the
   alt text kept: the pictures of the studio are generated and gitignored, so GitHub has
   none of them, and the wheel ships no images. The rewrite needs only the link, not the
   file.

The result is written to a gitignored mirror under the haywire-core package dir
(``src/haywire/_baked_docs/``) that the wheel force-includes as ``haywire/docs``.

Run before ``uv build`` in the full workspace (barn packages installed so
snippet sources resolve), after ``scripts/generate_reference.py`` has written
the API reference and the ADR index into ``docs/``:

    uv run python scripts/bake_docs.py [--version vX.Y.Z] [--out DIR]

``--version`` feeds the GitHub-URL rewrite and the site version of the picture links;
it defaults to the current haywire-core version read from its pyproject.
"""

from __future__ import annotations

import argparse
import logging
import re
import shutil
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

import markdown
from pymdownx.snippets import SnippetExtension, SnippetPreprocessor

from haywire.core.docs import links

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_ROOT = REPO_ROOT / "docs"
DEFAULT_OUT = REPO_ROOT / "packages" / "haywire-core" / "src" / "haywire" / "_baked_docs"
#: The page ``scripts/generate_reference.py`` writes first; without it the wheel would ship no API reference.
API_INDEX = DOCS_ROOT / "reference" / "api" / "index.md"
CORE_PYPROJECT = REPO_ROOT / "packages" / "haywire-core" / "pyproject.toml"
MKDOCS_YML = REPO_ROOT / "mkdocs.yml"
#: The files the site serves as pictures; a link to one under ``docs/`` points at the site.
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp"})

GITHUB_BLOB_BASE = "https://github.com/going-haywire/haywire/blob"
GITHUB_TREE_BASE = "https://github.com/going-haywire/haywire/tree"


def core_version() -> str:
    data = tomllib.loads(CORE_PYPROJECT.read_text(encoding="utf-8"))
    return data["project"]["version"]


def site_url() -> str:
    """The published site's root URL, ``site_url`` in ``mkdocs.yml``, ending in ``/``.

    Read by pattern, not parsed: ``mkdocs.yml`` holds ``!!python/name`` tags a plain YAML
    loader rejects.
    """
    match = re.search(r"^site_url:\s*(\S+)", MKDOCS_YML.read_text(encoding="utf-8"), re.MULTILINE)
    if match is None:
        raise RuntimeError(f"No site_url in {MKDOCS_YML}")
    return match.group(1).rstrip("/") + "/"


def release_line(version_tag: str) -> str:
    """The site version a release's docs are deployed to: its major and minor (``v0.6.11`` → ``0.6``)."""
    return ".".join(version_tag.removeprefix("v").split(".")[:2])


def _normalise_version(version: str) -> str:
    """Accept ``0.0.26`` or ``v0.0.26``; always emit the ``v``-prefixed tag."""
    return version if version.startswith("v") else f"v{version}"


def build_snippet_preprocessor() -> SnippetPreprocessor:
    """A SnippetPreprocessor pinned to the resolved repo root.

    ``mkdocs.yml`` uses ``base_path: ['.']`` because MkDocs runs from the repo
    root. This script must not assume its cwd, so we pin an absolute path.
    ``check_paths=True`` makes a moved snippet source fail loudly
    (``SnippetMissingError``) instead of silently baking a dead directive.
    """
    md = markdown.Markdown(
        extensions=[
            SnippetExtension(
                base_path=[str(REPO_ROOT)],
                check_paths=True,
                dedent_subsections=True,
            )
        ]
    )
    for pp in md.preprocessors:
        if isinstance(pp, SnippetPreprocessor):
            return pp
    raise RuntimeError("SnippetPreprocessor not found on the Markdown instance")


def _file_url(doc_path: Path, version_tag: str, site: str) -> Callable[[Path], str | None]:
    """Map a linked file other than a page to the URL an agent can open.

    A picture under ``docs/`` maps to its URL on the site at ``site``, whether or not it
    exists yet (the pictures of the studio are generated, see the module docstring); any
    other file or folder of the repository to its GitHub URL at ``version_tag``.
    """
    docs_root = DOCS_ROOT.resolve()

    def url(target: Path) -> str | None:
        if target.suffix.lower() in IMAGE_SUFFIXES and target.is_relative_to(docs_root):
            return f"{site}{target.relative_to(docs_root).as_posix()}"
        try:
            rel = target.relative_to(REPO_ROOT.resolve())
        except ValueError:
            print(f"  WARN: {doc_path}: link target not under repo root — left as-is: {target}")
            return None
        if not target.exists():
            print(f"  WARN: {doc_path}: link target does not exist — left as-is: {rel}")
            return None
        base = GITHUB_TREE_BASE if target.is_dir() else GITHUB_BLOB_BASE
        return f"{base}/{version_tag}/{rel.as_posix()}"

    return url


def rewrite_links(text: str, doc_path: Path, version_tag: str, site: str) -> str:
    """Point page links at ``farmhand://docs/…``, pictures at the site, source links at GitHub."""
    file_url = _file_url(doc_path, version_tag, site)
    return links.rewrite_links(text, doc_path, DOCS_ROOT, lambda path: f"farmhand://docs/{path}", file_url)


def bake_file(
    src: Path, preprocessor: SnippetPreprocessor, doc_path: Path, version_tag: str, site: str
) -> str:
    lines = src.read_text(encoding="utf-8").splitlines()
    expanded = preprocessor.run(list(lines))
    text = "\n".join(expanded)
    if not text.endswith("\n"):
        text += "\n"
    return rewrite_links(text, doc_path, version_tag, site)


def bake(out_dir: Path, version: str) -> int:
    version_tag = _normalise_version(version)
    preprocessor = build_snippet_preprocessor()
    # The wheel links the pictures of its own release line (docs/reference/docs-pipeline.md).
    site = f"{site_url()}{release_line(version_tag)}/"

    # Idempotent: clear and rewrite the whole mirror.
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)

    # Restore the committed .gitkeep. The directory is force-included into the
    # haywire-core wheel, so it must exist in a fresh checkout or every editable
    # install (`uv sync`) fails the build on a missing force-include target. The
    # baked *.md contents are gitignored; only this placeholder is tracked, so a
    # bake must leave it in place (rmtree above would otherwise delete it).
    (out_dir / ".gitkeep").touch()

    md_files = sorted(DOCS_ROOT.rglob("*.md"))
    for src in md_files:
        rel = src.relative_to(DOCS_ROOT)
        baked = bake_file(src, preprocessor, rel, version_tag, site)
        dest = out_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(baked, encoding="utf-8")

    print(f"Baked {len(md_files)} docs → {out_dir} (version {version_tag})")
    return len(md_files)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version",
        default=None,
        help="Version tag for GitHub URLs (e.g. v0.0.26). Defaults to haywire-core's pyproject version.",
    )
    parser.add_argument(
        "--out",
        default=str(DEFAULT_OUT),
        help=f"Output directory for the baked mirror (default: {DEFAULT_OUT}).",
    )
    args = parser.parse_args(argv)
    # The shared link rewriter warns through logging; show its warnings like this script's own.
    logging.basicConfig(format="  WARN: %(message)s", level=logging.WARNING)

    if not API_INDEX.is_file():
        print(f"No API reference at {API_INDEX}: run scripts/generate_reference.py first.", file=sys.stderr)
        return 1
    version = args.version or core_version()
    bake(Path(args.out), version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
