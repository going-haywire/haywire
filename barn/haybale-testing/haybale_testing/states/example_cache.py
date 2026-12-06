"""ExampleCacheState: the state canon's AppState example, an app-wide cache."""

from __future__ import annotations

from haybale_testing.settings.testing import TestingSettings
from haywire.api.workbench import AppState, signal_field, state


# --8<-- [start:example_cache_state]
@state(label="Example Cache", description="An app-wide cache, emptied when the library is disabled.")
class ExampleCacheState(AppState):
    """Keeps values for every session and every graph, up to a capacity the library's settings set."""

    size: int = signal_field(0)
    """How many values the cache holds. A write redraws its subscribers in every session."""

    def __init__(self) -> None:
        super().__init__()
        self._values: dict[str, object] = {}
        self.capacity = 0

    def on_enable(self) -> None:
        # Every library has registered its components by now, so settings are readable.
        self.capacity = TestingSettings().default_count

    def on_disable(self) -> None:
        self._values.clear()
        self.size = 0

    def put(self, key: str, value: object) -> None:
        """Keep `value` under `key`, dropping the oldest value when the cache is full."""
        if self.capacity <= 0:
            return
        if key not in self._values and len(self._values) >= self.capacity:
            del self._values[next(iter(self._values))]
        self._values[key] = value
        self.size = len(self._values)

    def get(self, key: str) -> object | None:
        """Return the value kept under `key`, or `None`."""
        return self._values.get(key)


# --8<-- [end:example_cache_state]
