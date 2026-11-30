# Depth Buffer

A depth buffer, one value per pixel in millimetres.

A depth buffer: one value per pixel, in millimetres.

It is not an image, so it does not connect to image inlets. Use a node to turn it
into something viewable. The value is never saved with the graph.

## Reference

- Key: `haybale-image:type:DEPTH_BUFFER` · kind: type · class: `DEPTH_BUFFER`
- wire_type: `haywire-core:wire:DataWire`
- default: `{'value': {}}`
- color: `#00838f`
