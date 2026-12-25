# SliderWidget

slider widget

Horizontal slider widget for numeric ports.

Config options (via `SliderWidget.config(properties={...})`):

- `min` (int | float): Minimum value (default: `0`).
- `max` (int | float): Maximum value (default: `100`).
- `step` (int | float): Step increment (default: `1`).

A drag sets the value as it goes, and on release sets the value the slider shows.
A port picks the range with `config()`:

```python
SliderWidget.config(properties={'min': -1.0, 'max': 1.0, 'step': 0.01})
```
