# Save Image

Writes an image to a file in a volume, in the format its extension names

Writes `Image` to the file at `Path`, in the format its extension names.

Known extensions: `.png`, `.jpg`/`.jpeg`, `.webp`, `.tif`/`.tiff`, `.bmp`, `.gif`,
`.tga`, `.avif`. The file appears complete or not at all; a half-written file is
never left behind.

- `If Exists`: what to do when the file is already there. `overwrite` replaces
  it, `skip` keeps it and writes nothing, `unique-suffix` saves beside it as
  `name_1.png`, `name_2.png`, and so on.
- `Depth`: `source` keeps the image's own bit depth; `8`, `16` and `32` (float)
  ask for that depth. A format that cannot store it gets the deepest it can
  (JPEG is always 8-bit, PNG at most 16-bit). 16-bit and float saves drop the
  image's ICC profile and EXIF block.

`Saved` is the file that now holds the image: the suffixed name for
`unique-suffix`, and the existing file for `skip`.

The quality and compression settings default to the library's *Image* settings;
change them here for this node only. Only the settings of the format `Path` names
are shown.

`Write Fields` (PNG only) stores the image's fields in the file, at any depth, and
Load Image restores them. Numbers, text, vectors and matrices can be stored; images
and models cannot. The check runs before anything is written: if any field cannot
be stored the node reports an error naming each of them, and no file appears. The
fields travel with the file wherever it is shared, so the setting starts off.

The Saving bar shows while the file is encoded and written.

Missing folders of `Path` are created. The volume's own location must already
exist: a volume whose drive is not mounted is reported as an error and nothing is
created. An empty image, an unknown extension and a volume that is not defined on
this machine are reported as errors too.

```text
For Each File → Load Image → … → Save Image (Path = Output Path)
```

## Inlets

- **Execute** · `EXEC` — Saves the image
- **Image** · `IMAGE` — Image to save
- **Path** · `FILE_PATH` — File to write; its extension picks the format

## Config

- **If Exists** · `STRING` — When the file exists: overwrite, skip, or unique-suffix (adds a number)
- **Depth** · `STRING` — Bits per channel: source keeps the image's own, or 8, 16, 32
- **Saving** · `PROGRESS` — Saving bar: empty while the node is idle, else how far it is and what it is doing

## Outlets

- **Next** · `EXEC` — Runs after saving
- **Saved** · `FILE_PATH` — The file written, or the one skipped

## Settings

- **PNG compression** (png) · default `None` — Compression of saved PNG files, from 0 (fastest) to 9 (smallest); never loses detail
- **Write Fields** (png) · default `False` — Store the image's fields in the file, for Load Image to restore. A field whose value cannot be stored is an error, and no file is written
- **JPEG quality** (jpeg) · default `None` — Quality of saved JPEG files, from 0 (smallest) to 100 (best)
- **WebP quality** (webp) · default `None` — Quality of saved WebP files, from 0 (smallest) to 100 (best)
- **WebP lossless** (webp) · default `None` — Save WebP files without losing detail; WebP quality is then ignored
- **TIFF compression** (tiff) · default `None` — Compression of saved TIFF files; none of them loses detail
- **AVIF quality** (avif) · default `None` — Quality of saved AVIF files, from 0 (smallest) to 100 (best)
- **Saving** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Saving bar: empty while the node is idle, else how far it is and what it is doing

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `image` (`haybale-image:type:IMAGE`), `path` (`haywire-core:type:FILE_PATH`), `if_exists` (`haywire-core:type:STRING`), `depth` (`haywire-core:type:STRING`), `next` (`haywire-core:type:EXEC`), `saved` (`haywire-core:type:FILE_PATH`), `progress.main` (`haywire-core:type:PROGRESS`)
- Settings: `png.compression`, `png.write_fields`, `jpeg.quality`, `webp.quality`, `webp.lossless`, `tiff.compression`, `avif.quality`, `progress.main`
