# Library Detail

Detailed information for the selected library.

Full center-panel port of LibraryManagerPage.

Displays:
- Fixed header: name, version, dist name, badges, action buttons, metadata
- Scrollable content: tabs (Overview, Examples, Notes, Nodes, Macros, Widgets, Types,
  Adapters, Renderers) for installed libraries, or async overview for marketplace-only.

Rebuilds on LIBRARY_STATE_CHANGED.

## Reference

- default_slot: `edit`
- opens: `OpenBehavior.ON_CONTEXT`
- order: `100`
