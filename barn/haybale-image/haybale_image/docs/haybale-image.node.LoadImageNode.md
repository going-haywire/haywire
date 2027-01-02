# Load Image

Reads an image file from a volume

Reads an image file from a volume into an `Image`.

Gray files stay gray, files with transparency become RGBA and everything else
is RGB. The camera's rotation (EXIF orientation) is applied to the pixels on
load, because OpenCV's reader ignores it.
16-bit and float files are read at full precision; see Image Info's `Depth`.

Fields that Save Image stored in a PNG come back on the image. A field whose type
is not installed here is left out, with a warning on the node naming it.

The Loading bar shows while the file is read and decoded.

The node reports an error naming the file when it is missing or is not an
image, and when `Path` leads to a volume that is not defined on this machine.

```
For Each File → Load Image → Image Info
```

## Inlets

- **Path** · `FILE_PATH` — Image file to read

## Config

- **Loading** · `PROGRESS` — Loading bar: empty while the node is idle, else how far it is and what it is doing

## Outlets

- **Image** · `IMAGE` — The decoded image

## Settings

- **Loading** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Loading bar: empty while the node is idle, else how far it is and what it is doing

## Reference

- Ports: `path` (`haywire-core:type:FILE_PATH`), `image` (`haybale-image:type:IMAGE`), `progress.main` (`haywire-core:type:PROGRESS`)
- Settings: `progress.main`
