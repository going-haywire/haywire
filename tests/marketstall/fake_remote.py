"""A library that is not installed, served from a fake repository: its catalog row and its index (#506).

The network is the edge of the process (CS-V3): :func:`serve` answers ``fetch_doc``'s requests
from a dict and keeps its cache in a temporary folder.
"""

from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path

import pytest

from haywire.core.library.haybale import Haybale
from haywire.core.marketstall import cache

ROW = Haybale(
    name="haybale-remote",
    version="1.0.0",
    label="Remote",
    origin="https://github.com/acme/repo",
    install_spec="haybale-remote==1.0.0",
    ref="v1.0.0",
    path="libs/haybale-remote",
    examples_path="examples/haybale-remote/",
)

INDEX_URL = (
    "https://raw.githubusercontent.com/acme/repo/v1.0.0/libs/haybale-remote/haybale_remote/docs/index.json"
)

FACE_MASK = "haybale-remote:node:FaceMask"
BLUR = "haybale-remote:node:Blur"

_DATA = "haywire-core:wire:DataWire"
_IMAGE = "haybale-image:type:IMAGE"
_MASK = "haybale-remote:type:MASK"


def _port(port_id: str, direction: str, type_key: str) -> dict:
    return {
        "id": port_id,
        "direction": direction,
        "wire": _DATA,
        "type": [type_key],
        "data_type": [type_key],
        "hidden": False,
    }


def index(version: str = "1.0.0") -> dict:
    """The index of haybale-remote *version*: two nodes, one example that places FaceMask."""
    return {
        "schema": 1,
        "library": "haybale-remote",
        "version": version,
        "source": {
            "origin": "https://github.com/acme/repo",
            "ref": f"v{version}",
            "path": "libs/haybale-remote",
            "examples": "examples/haybale-remote/",
        },
        "nodes": {
            FACE_MASK: {"ports": [_port("image", "inlet", _IMAGE), _port("mask", "outlet", _MASK)]},
            BLUR: {"ports": [_port("image", "inlet", _IMAGE), _port("image_out", "outlet", _IMAGE)]},
        },
        "examples": {
            "faces.haywire": {
                "label": "Mask the faces",
                "description": "Finds faces in a camera image.",
                "uses": {FACE_MASK: ["image"]},
            }
        },
        "files": [{"path": "faces.haywire", "size": 2}],
    }


def serve(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, bodies: dict[str, str]) -> list[str]:
    """Answer requests for the URLs in *bodies*; any other fails like an unreachable host.

    Returns the list of the URLs requested, in order.
    """
    requested: list[str] = []

    def urlopen(url: str, *, timeout: float):
        requested.append(url)
        if url not in bodies:
            raise urllib.error.URLError("unreachable")
        return io.BytesIO(bodies[url].encode("utf-8"))

    monkeypatch.setattr(cache, "_urlopen", urlopen)
    monkeypatch.setattr(cache, "_default_cache_dir", lambda: tmp_path / "cache")
    return requested


def serve_index(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str = "1.0.0") -> list[str]:
    """Serve haybale-remote's index of *version* at the row's URL."""
    return serve(monkeypatch, tmp_path, {INDEX_URL: json.dumps(index(version))})
