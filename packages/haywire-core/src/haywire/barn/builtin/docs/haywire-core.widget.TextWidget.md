# TextWidget

Fast text input widget

Text input widget for string ports.

An inline single-line input plus an expand-to-modal button: the button pops
out a full-size ``autogrow`` textarea (``text_modal``) for editing long or
multi-line values, writing the confirmed text back through the port cell so
the inline input re-syncs automatically.

Config options (via ``TextWidget.config(properties={...})``):

- ``label`` (str): Input label shown above the field.
- ``placeholder`` (str): Placeholder text shown when the field is empty.
- ``password`` (bool): If ``True``, input is masked as a password field.
- ``commit`` (bool): If ``True``, write only on Enter or when the field
  loses focus. While typing, nothing is written. Default ``False``: every
  keystroke is written.

Example::

    TextWidget.config(properties={'label': 'Name', 'placeholder': 'Enter name...'})
    # A path field whose consumer should never see a half-typed value
    TextWidget.config(properties={'commit': True})

## Reference

- Key: `haywire-core:widget:TextWidget` · kind: widget · class: `TextWidget`
