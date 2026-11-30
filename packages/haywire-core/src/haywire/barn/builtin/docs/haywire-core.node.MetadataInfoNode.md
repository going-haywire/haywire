# Metadata Info

Lists the fields an image or bundle carries

Lists what an image, depth map or bundle carries.

- `Text`: one line per field with its key, type and value, followed by what the
  value holds besides fields, such as the size of an image's ICC profile.
- `Count`: how many fields it carries.

## Inlets

- **Carrier** · `CARRIER` — The value to list

## Outlets

- **Text** · `STRING` — What the value carries, one line each
- **Count** · `INT` — How many fields the value carries

## Reference

- Key: `haywire-core:node:MetadataInfoNode` · kind: node · class: `MetadataInfoNode`
- Ports: `carrier` (`haywire-core:type:CARRIER`), `text` (`haywire-core:type:STRING`), `count` (`haywire-core:type:INT`)
