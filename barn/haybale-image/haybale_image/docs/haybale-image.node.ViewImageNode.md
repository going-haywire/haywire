# View Image

Shows an image on the node, as a live stream or as a still picture

Shows `Image` on the node and passes it on to `Image Out`.

- `Mode`: `stream` for images that change many times a second, such as a camera;
  `still` for large images that change rarely, such as a loaded file. A still
  image keeps its transparency. `Mode` shows on the node as a config row, so a
  `still` view of a live source is easy to spot and switch.

Click a still image to enlarge the view: it gets `Enlarge view` times wider and
takes the image's shape, and the image shows `Zoom image` times the view's width
(1 fits it). Drag inside it to move around the image; click again to go back.

The view appears once `Image` is connected.

```text
Load Image → View Image (Mode = still)
```

## Inlets

- **Execute** · `EXEC` — Shows the image
- **Image** · `IMAGE` — Image to show

## Config

- **Mode** · `CHOICES` — stream for images that change often (a camera); still for large, rarely changing ones

## Outlets

- **Next** · `EXEC` — Runs after showing
- **Image Out** · `IMAGE` — The same image, passed on

## Settings

- **Mode** (viewer) · default `'still'` — stream for images that change often (a camera); still for large, rarely changing ones
- **Enlarge view** (viewer) · default `3.0` — How many times wider the view gets when a still image is clicked
- **Zoom image** (viewer) · default `1.0` — How many times the enlarged view's width the image shows; 1 fits it

## Reference

- Key: `haybale-image:node:ViewImageNode` · kind: node · class: `ViewImageNode`
- Ports: `exec` (`haywire-core:type:EXEC`), `image` (`haybale-image:type:IMAGE`), `next` (`haywire-core:type:EXEC`), `image_out` (`haybale-image:type:IMAGE`), `viewer.mode` (`haywire-core:type:CHOICES`)
- Settings: `viewer.mode`, `viewer.enlarge`, `viewer.zoom`
