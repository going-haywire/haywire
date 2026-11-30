# Temperature

Temperature data types

Temperature measurement type.

A specialized float type for representing temperature values with
a custom widget for temperature input/display.

**Inherits:** FLOAT: Base float type (value: float, cls=float)

**widget_key** = 'example:widget:TemperatureWidget' - Temperature-specific input control

**widget_config** = {'properties': {'unit': '°D'}} - Display unit for temperature values

Usage:
    TEMPERATURE.as_inlet('temp', default=25.0)
    TEMPERATURE.as_outlet('result')

Note: This class inherits the 'value: float' field from FLOAT.
No need to redefine it - the decorator auto-extracts cls=float from FLOAT.

## Reference

- Key: `haybale-example:type:TEMPERATURE` · kind: type · class: `TEMPERATURE`
- wire_type: `haywire-core:wire:DataWire`
- default: `{'value': 0.0}`
- widget_key: `haybale-example:widget:TemperatureWidget`
- color: `#50b0ff`
