# haybale-example — component index (v0.6.10)

## node
- `haybale-example:node:CallbackEmitNode` — Callback Emit — Emits a callback to trigger event nodes in other flows  _tags: callback, emit, trigger, event_
- `haybale-example:node:CallbackEventNode` — Callback Event — Listens for custom callbacks from other flows  _tags: callback, listen, event, custom_
- `haybale-example:node:FillDemoNode` — Fill Demo — Edits a solid/linear/radial fill and outputs it as a CSS value.  _tags: fill, gradient, colour, color, css, example_
- `haybale-example:node:MathOperationNode` — Math Operation — Applies the chosen operation (add, subtract, multiply, divide) to two float values.  _tags: math, value, single, basic, operation_  **DEPRECATED**
- `haybale-example:node:MergedCallbackEventNode` — Merged Callback Event — Listens for a specified number of callbacks from other flows  _tags: callback, listen, event, custom_
- `haybale-example:node:PathDemoNode` — Path Demo — Picks files and folders inside volumes and shows where they are on this machine.  _tags: path, file, folder, volume, picker, example_
- `haybale-example:node:ProgressDemoNode` — Progress Demo — Simulates slow work and shows its progress on the card: overall, per job, final stage.  _tags: progress, busy, bar, example_

## macro
- `haybale-example:macro:NewMacroGroup` — NewMacroGroup — TestMacroGroup to see how macros work

## catalog
- `haybale-example:catalog:1x-BroadcastToStudio-Compact-onnx` — BroadcastToStudio Compact (ONNX) — The ONNX conversions of BroadcastToStudio Compact, at full (fp32) and half (fp16) precision. A cartoon restoration model: removes compression artifacts and blur at the same resolution.
- `haybale-example:catalog:2x-Compact-Pretrain` — Compact Pretrain — This is a collection of pretrained models for Real-ESRGAN's Compact architecture. There are 1x, 2x, and 4x models, as well as 1x and 2x "UltraCompact" and "SuperUltraCompact" models (think of these as the equivalent to ESRGAN "lite" models). By using these are pretrains for your models, you can ensure that your models are able to be interpolated with other Compact models that were trained from these. These pretrains are compatible with most existing compact models.
- `haybale-example:catalog:4x-Compact-Pretrain` — Compact Pretrain — This is a collection of pretrained models for Real-ESRGAN's Compact architecture. There are 1x, 2x, and 4x models, as well as 1x and 2x "UltraCompact" and "SuperUltraCompact" models (think of these as the equivalent to ESRGAN "lite" models). By using these are pretrains for your models, you can ensure that your models are able to be interpolated with other Compact models that were trained from these. These pretrains are compatible with most existing compact models.
- `haybale-example:catalog:Qwen2_5-0_5B-Instruct-whole-repo` — Qwen2.5 0.5B Instruct (whole repo) — Demo of a whole-repo Hugging Face address: the snapshot of Qwen/Qwen2.5-0.5B-Instruct at one commit, limited by include patterns to the config, tokenizer and model.safetensors files (about 1 GB, Xet-stored). Resolves to the snapshot folder. Useful for checking fetch progress and cancel on a large file.

## type
- `haybale-example:type:FILL` — Fill — Solid colour or gradient background
- `haybale-example:type:MATH_OPERATION` — Math Operation — Simple mathematical operations for one or two float values
- `haybale-example:type:STRING_MAP` — String Map — Map with key type string
- `haybale-example:type:TEMPERATURE` — Temperature — Temperature data types

## adapter
- `haybale-example:adapter:MapsStringArrayAdapter` — MapsString to Array — Transform MapsString elements (STRING_MAP[str, X] → ARRAY[Y])

## widget
- `haybale-example:widget:FillWidget` — FillWidget — Background fill editor (solid / linear / radial)
- `haybale-example:widget:KnobWidget` — KnobWidget — knob widget
- `haybale-example:widget:TemperatureWidget` — TemperatureWidget — Temperature with unit conversion
- `haybale-example:widget:ValidatedNumberWidget` — ValidatedNumberWidget — Number widget with range clamping
