# Image Info

Reports the width, height, channel layout and bit depth of an image

Reports the width, height, channel layout and bit depth of an `Image`.

- `Width`, `Height`: size in pixels.
- `Layout`: `gray`, `rgb` or `rgba`.
- `Depth`: bits per channel of the file the image was read from (8, 16 or 32).

## Inlets

- **Image** · `IMAGE` — Image to describe

## Outlets

- **Width** · `INT` — Width in pixels
- **Height** · `INT` — Height in pixels
- **Layout** · `STRING` — Channels: gray, rgb or rgba
- **Depth** · `INT` — Bits per channel of the source file, such as 8 or 16

## Reference

- Key: `haybale-image:node:ImageInfoNode` · kind: node · class: `ImageInfoNode`
- Ports: `image` (`haybale-image:type:IMAGE`), `width` (`haywire-core:type:INT`), `height` (`haywire-core:type:INT`), `layout` (`haywire-core:type:STRING`), `depth` (`haywire-core:type:INT`)
