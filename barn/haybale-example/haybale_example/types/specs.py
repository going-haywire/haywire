# Custom data type for testing
from __future__ import annotations

from haywire.api import FLOAT, type


# --8<-- [start:temperature_type]
@type(
    label="Temperature",
    description="Temperature data types",
    widget_key="haybale-example:widget:TemperatureWidget",
    widget_config={"properties": {"unit": "°D"}},
)
class TEMPERATURE(FLOAT):
    """Temperature measurement type.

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
    """

    pass


# --8<-- [end:temperature_type]
