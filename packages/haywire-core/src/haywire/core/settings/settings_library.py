# haywire/core/settings/settings_library.py
"""LibrarySettings — library plugin-defined settings schemas.

Registered via BaseRegistry hot-reload machinery (_register_class /
_unregister_class). May be instantiated by library code for live reactive
access.

A bag built with no arguments reads the ambient settings registry when that
registry registered its class (see ``LibrarySettings``).
"""

from __future__ import annotations

from typing import ClassVar, dataclass_transform

from haywire.core.library.identity import LibraryIdentity
from haywire.core.settings.decorator import SettingsClassIdentity
from haywire.core.settings.descriptor import persistent_setting, setting, shadow
from haywire.core.settings.settings import Settings, _ambient_registry_for


@dataclass_transform(field_specifiers=(setting, shadow))
class LibrarySettings(Settings):
    """Library plugin-defined settings schema.

    Decorate with ``@settings`` to be discoverable by ``SettingsRegistry``.
    Subclassing a subclass raises ``TypeError``, and so does a ``mirrors=``
    field (including ``shadow()``/``watch()``).

    A bare construction reads the studio's settings registry once that registry
    has registered the class, so it needs no registry passed in::

        @settings(namespace='general', label='My Library')
        class GeneralSettings(LibrarySettings):
            quality = setting[INT](80, label='Quality')

        self.settings = GeneralSettings()   # no explicit injection

    Construct it once its library has loaded: in a state, an editor, a panel or a
    node. One built at import time (at module or class level), or from a class the
    registry no longer holds (one a hot reload replaced), reads defaults, persists
    nothing and is never upgraded. Instances share their values through
    the registry, so constructing several is fine; each subscribes on its own.
    Reading another library's settings needs that library as a dependency, so it
    loads first.
    """

    # Injected by the @settings decorator; declared here so hot-reload and type
    # checkers see them as class attributes.
    class_identity: ClassVar[SettingsClassIdentity]
    class_library: ClassVar[LibraryIdentity]

    def __init_subclass__(cls, namespace: str = "", **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)

        # Block deep inheritance
        for base in cls.__bases__:
            if base is not LibrarySettings and isinstance(base, type) and issubclass(base, LibrarySettings):
                raise TypeError(
                    f"Subclassing a LibrarySettings subclass is not allowed. "
                    f"'{cls.__name__}' cannot extend '{base.__name__}'. "
                    f"Extend LibrarySettings directly instead."
                )

        if namespace:
            cls._namespace = namespace

            for name, val in cls._settings_descriptors().items():
                if val._mirror_key:
                    raise TypeError(
                        f"mirrors= is not allowed in LibrarySettings: '{cls.__name__}.{name}'. "
                        f"Use plain setting() without mirrors=, shadow(), or watch()."
                    )
                val._setting_key = f"{namespace}.{name}"
                # _mirror_key stays empty: it means "mirrors another setting".
                # Persistence keys off _setting_key and the registry-owned cell.
                val.__class__ = persistent_setting

        # No registry touch here — registration runs on the BaseRegistry hot-reload path.

    def __init__(self) -> None:
        super().__init__(registry=_ambient_registry_for(type(self)))
