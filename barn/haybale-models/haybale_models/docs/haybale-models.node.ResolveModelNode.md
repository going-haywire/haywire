# Resolve Model

Gives the file of a model on this machine, with its sha256 and size

Gives the file of a model on this machine, with its sha256 and size.

Pick the model on the card: a catalog entry, or a file by its address
(`hf://` or `https://`) or from the Models or Hugging Face cache folder.
Nothing is downloaded here: a model that is not on this machine is an
error until it is fetched in the Models editor.

- `Path`: the file, as a path inside the `Models` or `Hugging Face cache`
  volume. For a model made of several files, or a whole-repo `hf://`
  address, the folder holding them.
- `sha256`: the file's digest, empty when it is not known yet.
- `Size`: the size in bytes, of all files together for a model made of
  several files.

For a catalog entry with several variants, the first one on disk in the
port's preferred order is used.

## Inlets

- **Model** · `MODEL_REF` — Model to look up

## Outlets

- **Path** · `FILE_PATH` — The model's file on this machine
- **sha256** · `STRING` — The file's sha256 checksum
- **Size** · `INT` — The file's size in bytes

## Reference

- Key: `haybale-models:node:ResolveModelNode` · kind: node · class: `ResolveModelNode`
- Ports: `model` (`haybale-models:type:MODEL_REF`), `path` (`haywire-core:type:FILE_PATH`), `sha256` (`haywire-core:type:STRING`), `size` (`haywire-core:type:INT`)
