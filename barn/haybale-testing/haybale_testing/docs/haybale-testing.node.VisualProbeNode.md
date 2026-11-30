# Visual Probe

Test-only: a data node with pins on a drawn-only wire.

Data node with `TEST_VISUAL` pins, a `TEST_VISUAL_COUNT` inlet and a float outlet.

The pins are `note_in` and `note_out`, the inlet `count_in` and the outlet `value`.

## Inlets

- **Test Visual** · `TEST_VISUAL` — Test-only: a text value on a drawn-only wire
- **Test Visual Count** · `TEST_VISUAL_COUNT` — Test-only: a number on a drawn-only wire

## Outlets

- **Test Visual** · `TEST_VISUAL` — Test-only: a text value on a drawn-only wire
- **Float** · `FLOAT` — Decimal number

## Reference

- Key: `haybale-testing:node:VisualProbeNode` · kind: node · class: `VisualProbeNode`
- Ports: `note_in` (`haybale-testing:type:TEST_VISUAL`), `count_in` (`haybale-testing:type:TEST_VISUAL_COUNT`), `note_out` (`haybale-testing:type:TEST_VISUAL`), `value` (`haywire-core:type:FLOAT`)
