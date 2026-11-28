"""Which sound devices the device menus offer, and what each delivers, per system."""

from __future__ import annotations

import importlib
from typing import Any

import pytest

from haybale_audio.io.devices import label
from haybale_audio.io.portaudio_system import catalogue, default_index

pytestmark = pytest.mark.unit


def _device(name: str, api: int, inputs: int, outputs: int, rate: float = 48000.0) -> dict[str, Any]:
    return {
        "name": name,
        "hostapi": api,
        "max_input_channels": inputs,
        "max_output_channels": outputs,
        "default_samplerate": rate,
    }


def _apis(*names: str, default_input: int = -1, default_output: int = -1) -> list[dict[str, Any]]:
    return [
        {"name": name, "default_input_device": default_input, "default_output_device": default_output}
        for name in names
    ]


#: A Linux machine with PipeWire and its JACK layer, as PortAudio 19.7 lists it (measured, 2026-11-28).
_PIPEWIRE = [
    _device("HDA Intel PCH: ALC1220 Analog (hw:0,0)", 0, 2, 6, 44100.0),
    _device("HyperX Virtual Surround Sound: USB Audio (hw:4,0)", 0, 0, 2, 44100.0),
    _device("sysdefault", 0, 128, 128),
    _device("dmix", 0, 0, 2),
    _device("pipewire", 0, 128, 128, 44100.0),
    _device("pulse", 0, 32, 32, 44100.0),
    _device("default", 0, 128, 128, 44100.0),
    _device("HyperX Virtual Surround Sound Analog Stereo", 2, 4, 2),
    _device("Built-in Audio Analog Stereo", 2, 4, 2),
    _device("Quickshell Peak Detect/quickshell", 2, 2, 2),
    _device("USB Microphone Mono", 2, 1, 0),
]
_LINUX_APIS = _apis("ALSA", "OSS", "JACK Audio Connection Kit")


def _offered(kind: Any, devices: Any, apis: Any, platform: str, server: Any) -> dict[str, int]:
    return {e.name: e.channels for e in catalogue(kind, devices, apis, platform, server) if e.offered}


def test_pipewire_offers_its_card_entries_with_their_microphone_only():
    assert _offered("input", _PIPEWIRE, _LINUX_APIS, "linux", "pipewire") == {
        "HyperX Virtual Surround Sound Analog Stereo": 2,
        "Built-in Audio Analog Stereo": 2,
        "USB Microphone Mono": 1,
    }, "no hw: or ALSA plugin entries; a program's stream and the cards' monitors left out"


def test_pipewire_offers_every_card_and_stream_to_play_on():
    assert _offered("output", _PIPEWIRE, _LINUX_APIS, "linux", "pipewire") == {
        "HyperX Virtual Surround Sound Analog Stereo": 2,
        "Built-in Audio Analog Stereo": 2,
        "Quickshell Peak Detect/quickshell": 2,
    }


def test_an_alsa_plugin_that_takes_any_count_records_stereo():
    entries = {e.name: e for e in catalogue("input", _PIPEWIRE, _LINUX_APIS, "linux", "pipewire")}
    assert (entries["default"].channels, entries["default"].reported) == (2, 128)
    assert entries["default"].open_ended
    assert entries["pulse"].channels == 2
    assert entries["HDA Intel PCH: ALC1220 Analog (hw:0,0)"].channels == 2, "a card's own count"


def test_a_real_jack_server_keeps_every_channel():
    devices = [_device("system", 0, 8, 2)]
    apis = _apis("JACK Audio Connection Kit")
    assert _offered("input", devices, apis, "linux", None) == {"system": 8}, "no PipeWire: no monitor"


def test_linux_without_a_sound_server_offers_alsa_as_it_is():
    devices = [_device("HDA Intel PCH: ALC1220 Analog (hw:0,0)", 0, 2, 6), _device("default", 0, 128, 128)]
    assert _offered("input", devices, _apis("ALSA"), "linux", None) == {
        "HDA Intel PCH: ALC1220 Analog (hw:0,0)": 2,
        "default": 2,
    }


def test_pulseaudio_host_api_leaves_out_the_monitor_sources():
    devices = [
        _device("Built-in Audio Analog Stereo", 1, 2, 0),
        _device("Monitor of Built-in Audio", 1, 2, 0),
    ]
    apis = _apis("ALSA", "PulseAudio")
    assert _offered("input", devices, apis, "linux", "pulseaudio") == {"Built-in Audio Analog Stereo": 2}


#: A Windows machine: every device once per host API, MME cutting names to 31 characters.
_WINDOWS = [
    _device("Microsoft Sound Mapper - Input", 0, 2, 0, 44100.0),
    _device("Microphone (Realtek(R) Audio)", 0, 2, 0, 44100.0),
    _device("Primary Sound Capture Driver", 1, 2, 0, 44100.0),
    _device("Microphone (Realtek(R) Audio)", 1, 2, 0, 44100.0),
    _device("Microphone (Realtek(R) Audio)", 2, 2, 0),
    _device("Speakers (Realtek(R) Audio)", 2, 0, 8),
    _device("Microphone (Realtek HD Audio Mic input)", 3, 2, 0),
]
_WINDOWS_APIS = _apis("MME", "Windows DirectSound", "Windows WASAPI", "Windows WDM-KS", default_input=4)


def test_windows_offers_each_device_once_through_wasapi():
    entries = [e for e in catalogue("input", _WINDOWS, _WINDOWS_APIS, "win32", None) if e.offered]
    assert [(e.index, e.name) for e in entries] == [(4, "Microphone (Realtek(R) Audio)")]


def test_windows_system_default_is_wasapis():
    assert default_index("input", _WINDOWS_APIS, "win32") == 4
    assert default_index("input", _WINDOWS_APIS, "linux") is None, "elsewhere PortAudio's own default"


def test_windows_without_wasapi_offers_what_there_is():
    devices = [_device("Microphone (Realtek(R) Audio)", 0, 2, 0)]
    assert _offered("input", devices, _apis("MME"), "win32", None) == {"Microphone (Realtek(R) Audio)": 2}


def test_macos_offers_every_core_audio_device():
    devices = [_device("MacBook Pro Microphone", 0, 1, 0), _device("Aggregate", 0, 10, 10, 96000.0)]
    assert _offered("input", devices, _apis("Core Audio"), "darwin", None) == {
        "MacBook Pro Microphone": 1,
        "Aggregate": 10,
    }


def test_labels_say_what_an_entry_delivers():
    linux = {e.name: e for e in catalogue("output", _PIPEWIRE, _LINUX_APIS, "linux", "pipewire")}
    assert label(linux["Built-in Audio Analog Stereo"], "output", "linux") == (
        "Built-in Audio Analog Stereo — 2 out · 48 kHz"
    )
    assert label(linux["default"], "output", "linux") == "default — 44.1 kHz", "any count: none shown"
    windows = catalogue("output", _WINDOWS, _WINDOWS_APIS, "win32", None)
    assert label(windows[0], "output", "win32") == "Speakers (Realtek(R) Audio) — 8 out · 48 kHz · WASAPI"


# --- the Device In node's Channels setting --------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("All device channels", None),
        ("All (8)", None),
        ("", None),
        ("2", 2),
        ("1-2", (0, 1)),
        ("4-8", (3, 4, 5, 6, 7)),
        ("4–8", (3, 4, 5, 6, 7)),
        ("1, 3", (0, 2)),
        ("3,1", (2, 0)),
        ("1-2,5", (0, 1, 4)),
    ],
)
def test_channels_setting_reads_counts_ranges_and_lists(text, expected):
    parse_channels = importlib.import_module("haybale_audio.nodes.device_in").parse_channels
    assert parse_channels(text) == expected


@pytest.mark.parametrize("text", ["0", "3-1", "x", "1-", "-2", "1,,2", "0-2"])
def test_channels_setting_refuses_text_that_names_no_channels(text):
    from haywire.api import Refusal

    parse_channels = importlib.import_module("haybale_audio.nodes.device_in").parse_channels
    with pytest.raises(Refusal, match="counted from 1"):
        parse_channels(text)


def test_channels_menu_follows_the_device(monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    monkeypatch.setattr(mod, "input_channel_count", lambda device: {"Interface": 8, "Headset": 2}[device])

    class _Bag:
        device = "Interface"

    assert mod.channel_options(_Bag()) == {
        "All device channels": "All (8)",
        **{str(n): f"{n} (ch 1)" if n == 1 else f"{n} (ch 1–{n})" for n in range(1, 9)},
        "3-4": "3-4 (ch 3–4)",
        "5-6": "5-6 (ch 5–6)",
        "7-8": "7-8 (ch 7–8)",
    }
    _Bag.device = "Headset"
    assert mod.channel_options(_Bag()) == {
        "All device channels": "All (2)",
        "1": "1 (ch 1)",
        "2": "2 (ch 1–2)",
    }


def test_channels_menu_of_a_large_interface_stays_short(monkeypatch):
    mod = importlib.import_module("haybale_audio.nodes.device_in")
    monkeypatch.setattr(mod, "input_channel_count", lambda device: 64)
    keys = list(mod.channel_options(None))
    assert keys == [
        "All device channels",
        "1",
        "2",
        "3",
        "4",
        "5",
        "6",
        "7",
        "8",
        "16",
        "32",
        "64",
        "3-4",
        "5-6",
        "7-8",
    ]
