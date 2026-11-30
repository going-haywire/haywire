# NumberWidget

Fast number input widget

Blender-style number input widget for float and int ports.

Drag horizontally to change the value, click to type, or use
the arrow buttons that appear on hover.

Config options (via ``NumberWidget.config(properties={...})``):

- ``min`` (int | float): Minimum allowed value.
- ``max`` (int | float): Maximum allowed value.
- ``step`` (int | float): Step increment for drag / arrows.
- ``precision`` (int): Decimal places to display (-1 = auto from step).
  Bound to an ``INT`` port, this defaults to ``0`` (no decimal point)
  instead of the usual auto-from-step behaviour; pass ``precision``
  explicitly to override. An ``INT`` port's ``step`` defaults to ``1``.
- ``prefix`` (str): Text shown before the value (e.g. ``'$'``).
- ``suffix`` (str): Text shown after the value (e.g. ``'kg'``).
- ``sensitivity`` (float): Drag sensitivity multiplier (default 1.0).

Example::

    NumberWidget.config(properties={'min': 0, 'max': 200, 'step': 0.5})

## Reference

- Key: `haywire-core:widget:NumberWidget` · kind: widget · class: `NumberWidget`
