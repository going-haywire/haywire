from __future__ import annotations

from haybale_studio.editors.component_docs_editor import _without_title


def test_the_editor_drops_the_title_and_description_its_header_shows():
    page = "# Load Image\n\nReads an image\n\nReads it into an `Image`.\n\n## Inlets\n"
    assert _without_title(page, "Load Image", "Reads an image") == "Reads it into an `Image`.\n\n## Inlets"


def test_the_editor_keeps_a_page_that_opens_otherwise():
    page = "Some prose first.\n\n## Inlets\n"
    assert _without_title(page, "Load Image", "Reads an image") == "Some prose first.\n\n## Inlets"
