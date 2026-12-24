"""Write the generated media of the example folders: generated images and sounds, one per format.

Run from the repository root: ``uv run python dev/scripts/make_example_media.py``. It
overwrites the files it writes and nothing else; the CC0 photos beside them are not
generated (``examples/haybale-image/CREDITS.md``).

- ``examples/haybale-image/assets/``: ``format-<ext>.<ext>`` for every format haybale-image
  reads, each showing its format and layout on the picture.
- ``examples/haybale-audio/assets/``: ``sample.<ext>`` for every format the File Player
  reads, each a short arpeggio of its own chord.
- ``examples/haybale-core/assets/``: a few small text files in two folders, for the file nodes.
"""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
IMAGES = ROOT / "examples" / "haybale-image" / "assets"
AUDIO = ROOT / "examples" / "haybale-audio" / "assets"
FILES = ROOT / "examples" / "haybale-core" / "assets"

WIDTH, HEIGHT = 640, 400
RATE = 44100


def _card(title: str, layout: str, alpha: bool = False, frame: str = "") -> Image.Image:
    """A test card: a colour gradient, colour bars and the format written on it (RGBA)."""
    x = np.linspace(0.0, 1.0, WIDTH)[None, :]
    y = np.linspace(0.0, 1.0, HEIGHT)[:, None]
    rgb = np.stack(
        [np.broadcast_to(x, (HEIGHT, WIDTH)), np.broadcast_to(y, (HEIGHT, WIDTH)), 1.0 - (x + y) / 2],
        axis=-1,
    )
    pixels = (rgb * 255).astype(np.uint8)
    bars = [
        (255, 255, 255),
        (255, 255, 0),
        (0, 255, 255),
        (0, 255, 0),
        (255, 0, 255),
        (255, 0, 0),
        (0, 0, 255),
        (0, 0, 0),
    ]
    bar_w = WIDTH // len(bars)
    for i, colour in enumerate(bars):
        pixels[HEIGHT - 60 :, i * bar_w : (i + 1) * bar_w] = colour
    alpha_channel = np.full((HEIGHT, WIDTH), 255, np.uint8)
    if alpha:
        # The top right corner fades out, so a viewer shows the transparency.
        fade = np.clip((x * WIDTH - WIDTH / 2) / (WIDTH / 2) + (1 - y * HEIGHT / (HEIGHT / 2)), 0, 2) / 2
        alpha_channel = (255 * (1 - fade)).astype(np.uint8)
    image = Image.fromarray(np.dstack([pixels, alpha_channel]), "RGBA")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((40, 90, WIDTH - 40, 260), radius=16, fill=(0, 0, 0, 200))
    draw.text((WIDTH / 2, 150), title, font=ImageFont.load_default(size=88), fill="white", anchor="mm")
    draw.text((WIDTH / 2, 225), layout, font=ImageFont.load_default(size=26), fill="white", anchor="mm")
    if frame:
        draw.text((WIDTH - 20, 20), frame, font=ImageFont.load_default(size=26), fill="black", anchor="ra")
    return image


def _bgr(image: Image.Image, depth: int, alpha: bool = False) -> np.ndarray:
    """The picture as an OpenCV array of *depth* bits (8, 16, or 32 for float)."""
    array = np.asarray(image.convert("RGBA" if alpha else "RGB"))
    array = cv2.cvtColor(array, cv2.COLOR_RGBA2BGRA if alpha else cv2.COLOR_RGB2BGR)
    if depth == 16:
        return array.astype(np.uint16) * 257
    if depth == 32:
        return array.astype(np.float32) / 255.0
    return array


def write_images() -> None:
    IMAGES.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(IMAGES / "format-png.png"), _bgr(_card("PNG", "16-bit RGB"), 16))
    _card("JPEG", "8-bit sRGB").convert("RGB").save(IMAGES / "format-jpg.jpg", quality=90)
    _card("WebP", "lossless, RGBA with transparency", alpha=True).save(
        IMAGES / "format-webp.webp", lossless=True
    )
    cv2.imwrite(
        str(IMAGES / "format-tif.tif"),
        _bgr(_card("TIFF", "32-bit float RGB"), 32),
        [cv2.IMWRITE_TIFF_COMPRESSION, cv2.IMWRITE_TIFF_COMPRESSION_LZW],
    )
    _card("BMP", "8-bit RGB").convert("RGB").save(IMAGES / "format-bmp.bmp")
    frames = [_card("GIF", "animated, 256 colours", frame=f"frame {i}/3").convert("RGB") for i in (1, 2, 3)]
    frames = [f.quantize(colors=256) for f in frames]
    frames[0].save(IMAGES / "format-gif.gif", save_all=True, append_images=frames[1:], duration=600, loop=0)
    _card("TGA", "RGBA with transparency", alpha=True).save(IMAGES / "format-tga.tga", compression="tga_rle")
    _card("AVIF", "8-bit RGB").convert("RGB").save(IMAGES / "format-avif.avif", quality=70)


def _arpeggio(root: float, seconds: float = 6.0) -> np.ndarray:
    """A repeating major arpeggio from *root* Hz, soft attack and release per note (mono float32)."""
    note = 0.25
    t = np.arange(int(RATE * note)) / RATE
    envelope = np.minimum(1.0, t / 0.01) * np.exp(-t * 6)
    notes = [root * ratio for ratio in (1.0, 5 / 4, 3 / 2, 2.0, 3 / 2, 5 / 4)]
    one = np.concatenate([0.4 * envelope * np.sin(2 * np.pi * f * t) for f in notes])
    reps = int(np.ceil(seconds / (note * len(notes))))
    return np.tile(one, reps)[: int(RATE * seconds)].astype(np.float32)


def write_audio() -> None:
    AUDIO.mkdir(parents=True, exist_ok=True)
    for (ext, fmt, subtype), root in zip(
        [
            ("wav", "WAV", "PCM_16"),
            ("flac", "FLAC", "PCM_16"),
            ("ogg", "OGG", "VORBIS"),
            ("aiff", "AIFF", "PCM_16"),
            ("mp3", "MP3", "MPEG_LAYER_III"),
        ],
        (220.0, 246.94, 261.63, 293.66, 329.63),
        strict=True,
    ):
        # A variable-bitrate MP3 (libsndfile's default) reads back garbled in blocks, as the
        # File Player reads it; constant bitrate reads back clean.
        extra = {"bitrate_mode": "CONSTANT", "compression_level": 0.5} if fmt == "MP3" else {}
        sf.write(AUDIO / f"sample.{ext}", _arpeggio(root), RATE, format=fmt, subtype=subtype, **extra)


def write_files() -> None:
    (FILES / "notes").mkdir(parents=True, exist_ok=True)
    (FILES / "readme.txt").write_text(
        "Files the file nodes of haybale-core's examples list and loop over.\n"
    )
    (FILES / "data.csv").write_text("name,value\nalpha,1\nbeta,2\ngamma,3\n")
    (FILES / "settings.json").write_text(json.dumps({"rate": 30, "enabled": True}, indent=2) + "\n")
    (FILES / "notes" / "first.txt").write_text("A file in a subfolder.\n")
    (FILES / "notes" / "second.txt").write_text("Another file in the subfolder.\n")


if __name__ == "__main__":
    write_images()
    write_audio()
    write_files()
