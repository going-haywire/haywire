# Choices

A string constrained to a set of options (options live per-use in widget_config)

String selected from a per-setting/per-port option list.

The TYPE carries only 'renders as a select'; the options are supplied by
each setting/port via widget_config={"options": [...] | {value: label} |
callable}.

## Reference

- Key: `haywire-core:type:CHOICES` · kind: type · class: `CHOICES`
- wire_type: `haywire-core:wire:DataWire`
- default: `{'value': ''}`
- widget_key: `haywire-core:widget:MenuWidget`
- color: `#ffd54f`
