"""Haybale-Audio: audio blocks shared by speech, streaming and device libraries.

Provides:
  - AudioBlock (``haybale_audio.value``): one block of planar float32 samples with its
    sample rate, passed between nodes by reference and never mutated.

Component folders (registered in ``register_components``):
  - ``settings``: how the audio device manager watches the devices.
  - ``states``: the audio device manager, this machine's device list and each device's health.
  - ``types``, ``nodes``: the AUDIO and AUDIO_CALLBACK types and the audio nodes.
  - ``editors``: the Audio Devices editor.
  - ``panels``: the Audio settings panel, on the Barns tab.
  - ``farmhands``: ``haybale-audio_status``, the audio nodes' counters and the devices' health.
"""

from __future__ import annotations

from pathlib import Path

from haywire.api import BaseLibrary, NodeRegistry, SettingsRegistry, TypeRegistry, library
from haywire.api.workbench import EditorRegistry, FarmhandRegistry, PanelRegistry, StateRegistry


@library(
    file_watcher=True,
)
class Library(BaseLibrary):
    """Audio library — audio block value, types, events and the audio device manager."""

    def register_components(self):
        """Register the component folders with their registries."""
        base_path = Path(__file__).parent

        self.add_folder_to_registry(folder_path=str(base_path / "settings"), registry_cls=SettingsRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "states"), registry_cls=StateRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "types"), registry_cls=TypeRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "nodes"), registry_cls=NodeRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "editors"), registry_cls=EditorRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "farmhands"), registry_cls=FarmhandRegistry)
        self.add_folder_to_registry(folder_path=str(base_path / "panels"), registry_cls=PanelRegistry)

    def validate(self) -> bool:
        return True
