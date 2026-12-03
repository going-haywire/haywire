# Marketplace

Searchable list of installed and available libraries.

Shows a searchable list of required, enabled, disabled and available libraries.

On selection, sets ``context.active_library`` (which emits on the bus) and
reveals :class:`LibraryOverviewEditor`. The manager comes from
``LibraryManagerState``.

## Reference

- default_slot: `action`
- opens: `OpenBehavior.REQUIRED`
- order: `30`
