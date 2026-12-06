"""Base adapter classes for type conversion"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar, TypeVar

from haywire.core.library.identity import LibraryIdentity
from haywire.core.library.utils import ADAPTER, derive_library_identity, reg_key
from haywire.core.registry.identity import BaseIdentity

if TYPE_CHECKING:
    from haywire.core.types.interface import IType

# ============================================================================
#    Decorator
# ============================================================================

T = TypeVar("T")


def adapter(**kwargs: Any) -> Callable[[type[T]], type[T]]:
    """Register a ``BaseAdapter`` subclass as the conversion from one datatype to another.

    Always called with parentheses. The adapter registers when the library's
    ``adapters/`` module loads, and edges between the two types use it from then on,
    also as one step of a longer chain (see ``BaseAdapter``).

    Args:
        converts_from: The datatype the adapter receives, an ``IType`` class. Required.
        converts_to: The datatype the adapter returns, an ``IType`` class. Required.
        label: The name shown in the studio; the class name if omitted.
        description: One sentence shown with the adapter.
        priority: Which adapter wins when two convert the same pair of types: the
            higher one. Defaults to 0.
        deprecation_warning: A message shown wherever the adapter is used, for one
            that is on its way out.
        registry_id: The adapter's id in its library's registry key; the class
            name if omitted.

    Raises:
        TypeError: If the decorated class is not a ``BaseAdapter`` subclass.

    Example::

        @adapter(description="Convert bool to integer", converts_from=TEST_BOOL, converts_to=TEST_INT)
        class BoolToIntAdapter(BaseAdapter):
            def convert(self, value: bool) -> int:
                return int(value)

            def get_test_value(self) -> bool:
                return random.choice([True, False])
    """

    def decorator(inner_cls: type[T]) -> type[T]:
        if not issubclass(inner_cls, BaseAdapter):
            raise TypeError(f"@adapter can only be applied to BaseAdapter subclasses, got {inner_cls}")

        # Set defaults from class name if not provided
        kwargs.setdefault("registry_id", inner_cls.__name__)
        kwargs.setdefault("label", inner_cls.__name__)

        # Get library identity (survives hot-reload)
        library_identity = derive_library_identity(inner_cls)

        # Auto-derive registry_key
        kwargs["registry_key"] = reg_key(library_identity.name, ADAPTER, kwargs["registry_id"])

        # Set source info from the class itself
        kwargs["class_name"] = inner_cls.__name__
        kwargs["module"] = inner_cls.__module__

        # Create and attach identity and library
        inner_cls.class_identity = AdapterIdentity(**kwargs)
        inner_cls.class_library = library_identity
        return inner_cls

    return decorator


@dataclass(kw_only=True)
class AdapterIdentity(BaseIdentity):
    """Core identifying attributes of an adapter.

    IType-based: converts_from and converts_to are IType classes.
    """

    converts_from: type[IType]  # Source IType (FLOAT, TEMPERATURE, etc.)
    converts_to: type[IType]  # Target IType (INT, MeshData, etc.)
    priority: int = 0  # Priority (higher = preferred)


# ============================================================================
#    Adapter Interface
# ============================================================================


class IAdapter(ABC):
    """Interface for all adapters.

    All adapters must implement:
    - convert(): Transform a value
    - execute(): Execute this adapter, then chain to next
    - get_registry_keys(): Get all registry keys in chain
    """

    # IDENTITY ATTRIBUTES (set by @type decorator)
    class_identity: ClassVar[AdapterIdentity]
    class_library: ClassVar[LibraryIdentity]

    @abstractmethod
    def convert(self, value: Any) -> Any:
        """Method to convert value.

        This method ONLY performs conversion.
        Use execute() to run the full adapter chain.

        Args:
            value: Input value to convert
        Returns:
            Converted value by this adapter only
        """
        pass

    @abstractmethod
    def execute(self, value: Any) -> Any:
        """Main method to execute adapter-chain.

        Args:
            value: Input value to convert
        Returns:
            Converted value after executing entire chain
        """
        pass

    @abstractmethod
    def _get_registry_keys(self) -> list[str]:
        """Get all registry keys in chain"""
        pass

    @abstractmethod
    def get_test_value(self) -> Any:
        """Return a sample value of the type this adapter converts from, unwrapped.

        When an edge that uses the adapter is built, the studio runs its whole chain on
        this value; an exception anywhere in the chain refuses the edge. Return a value
        the conversion accepts; a random one over the valid range tests more of it.
        """
        return True

    def get_test_repetitions(self) -> int:
        """Return how many times an edge's chain runs on the test value when the edge is built.

        The edge's adapter test also measures the chain's time per run from these runs.
        ``0`` skips the test.
        """
        return 10

    @abstractmethod
    def test(self, value: Any) -> Any:
        """Run the chain on a sample value and return the result; raise if it fails.

        Args:
            value: A value from ``get_test_value()``.
        """
        return True


# ============================================================================
#    Base Adapter Class
# ============================================================================


class ReturnAdapter(IAdapter):
    """Terminal adapter that returns values unchanged.

    Used as the default terminal adapter in chains.
    Does not have a registry key (not registered).
    """

    def convert(self, value: Any) -> Any:
        """Pass through unchanged"""
        return value

    def execute(self, value: Any) -> Any:
        """Terminal - just return value"""
        return value

    def get_test_value(self) -> Any:
        """Terminal - always succeeds"""
        return True

    def test(self, value: int) -> Any:
        return self.execute(value)

    def _get_registry_keys(self) -> list[str]:
        """Terminal - no registry keys"""
        return []


class BaseAdapter(IAdapter):
    """Base class of an adapter: one conversion from a value of one datatype to another.

    Implement ``convert`` and ``get_test_value``, and register the class with
    ``@adapter(converts_from=..., converts_to=...)``. Both methods work on unwrapped
    values: a ``float`` for ``FLOAT``, the instance itself for a ``BaseType``.

    An adapter is one step. When the user connects two ports of different types, the
    studio builds the edge's chain:

    - a type connects to itself and to its ancestors without an adapter;
    - otherwise the studio takes the shortest path of at most three registered
      adapters, trying the source type first and then each of its ancestors, so an
      adapter from a parent type serves the types derived from it;
    - from an ancestor to a derived type there is no path unless an adapter
      registers one.

    Before the edge links, the studio runs the chain ``get_test_repetitions()`` times
    on ``get_test_value()``; an exception refuses the edge. When an adapter's module
    reloads, every edge that uses it builds and tests its chain again.

    Example::

        @adapter(description="Convert integer to float", converts_from=TEST_INT, converts_to=TEST_FLOAT)
        class IntToFloatAdapter(BaseAdapter):
            def convert(self, value: int) -> float:
                return float(value)

            def get_test_value(self) -> int:
                return int(random.randrange(0, 100))
    """

    def __init__(self, child: IAdapter | None = None):
        """Initialize adapter with child in chain"""
        self._chain: IAdapter = child if child is not None else ReturnAdapter()

    @abstractmethod
    def convert(self, value: Any) -> Any:
        """Return ``value`` converted to the target type.

        Implement this step alone; callers run ``execute``, which passes the result on
        to the rest of the chain. Never called with ``None``: an absent value is not
        converted.

        Args:
            value: The source value, unwrapped: ``25.0``, not ``FLOAT(25.0)``; the
                instance itself for a ``BaseType``.

        Returns:
            The converted value, unwrapped: the field of the target type wraps it.
        """
        pass

    def execute(self, value: Any) -> Any:
        """Execute this adapter, then delegate to chain.

        Args:
            value: Input value (unwrapped)

        Returns:
            Transformed value after executing entire chain
        """
        converted = self.convert(value)
        return self._chain.execute(converted)

    def test(self, value: int) -> Any:
        return self.execute(value)

    def _get_registry_keys(self) -> list[str]:
        """Get all registry keys for this adapter and any nested adapters.

        Base implementation returns this adapter's key plus chained keys.
        Compound adapters (ArrayArrayAdapter, StructuralAdapter) should
        override to include nested adapter keys.

        Returns:
            List of registry keys for hot-reload dependency tracking
        """
        keys = [self.class_identity.registry_key]
        keys.extend(self._chain._get_registry_keys())
        return keys


class ConversionError(Exception):
    """Raised when a type conversion fails"""

    pass
