from __future__ import annotations

from haybale_marketplace.editors.library_overview_editor import collect_overview_links
from haywire.core.library.haybale import Haybale

_SPEC = "lib @ git+https://github.com/me/repo.git@v1.2.3#subdirectory=barn/lib"


def test_directory_paths_link_to_the_tree_form():
    """A trailing slash is a directory; /blob/ on a directory 404s."""
    pkg = Haybale(
        name="lib",
        version="1.0.0",
        origin="https://github.com/me/repo",
        install_spec=_SPEC,
        examples_path="barn/lib/examples/",
    )
    examples = dict(collect_overview_links(pkg))["Examples"]
    assert examples == "https://github.com/me/repo/tree/v1.2.3/barn/lib/examples/"


def test_notes_links_to_the_blob_form_inside_the_module_dir():
    """`notes` is a bare filename; the module directory it sits in is derived
    from install_spec rather than stored.
    """
    pkg = Haybale(
        name="lib",
        version="1.0.0",
        origin="https://github.com/me/repo",
        install_spec=_SPEC,
        notes="NOTES.md",
    )
    notes = dict(collect_overview_links(pkg))["Notes"]
    assert notes == "https://github.com/me/repo/blob/v1.2.3/barn/lib/lib/NOTES.md"
