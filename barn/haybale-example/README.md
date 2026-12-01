# Example

<!-- marketstall:share-url:start -->
*Subscribe URL not yet published — run `haywire share --save`.*
<!-- marketstall:share-url:end -->

Example library for demonstrating multi-library support

## Nodes
### Examples
- **Callback Emit** — Emits a callback to trigger event nodes in other flows
- **Callback Event** — Listens for custom callbacks from other flows
- **Fill Demo** — Edits a solid/linear/radial fill and outputs it as a CSS value.
- **Math Operation** — Applies the chosen operation (add, subtract, multiply, divide) to two float values.
- **Merged Callback Event** — Listens for a specified number of callbacks from other flows
- **Path Demo** — Picks files and folders inside volumes and shows where they are on this machine.
- **Progress Demo** — Simulates slow work and shows its progress on the card: overall, per job, final stage.

## Macros
- **NewMacroGroup** — TestMacroGroup to see how macros work

## Catalogs
- **BroadcastToStudio Compact (ONNX)** — The ONNX conversions of BroadcastToStudio Compact, at full (fp32) and half (fp16) precision. A cartoon restoration model: removes compression artifacts and blur at the same resolution.
- **Compact Pretrain** — This is a collection of pretrained models for Real-ESRGAN's Compact architecture. There are 1x, 2x, and 4x models, as well as 1x and 2x "UltraCompact" and "SuperUltraCompact" models (think of these as the equivalent to ESRGAN "lite" models). By using these are pretrains for your models, you can ensure that your models are able to be interpolated with other Compact models that were trained from these. These pretrains are compatible with most existing compact models.
- **Compact Pretrain** — This is a collection of pretrained models for Real-ESRGAN's Compact architecture. There are 1x, 2x, and 4x models, as well as 1x and 2x "UltraCompact" and "SuperUltraCompact" models (think of these as the equivalent to ESRGAN "lite" models). By using these are pretrains for your models, you can ensure that your models are able to be interpolated with other Compact models that were trained from these. These pretrains are compatible with most existing compact models.
- **Qwen2.5 0.5B Instruct (whole repo)** — Demo of a whole-repo Hugging Face address: the snapshot of Qwen/Qwen2.5-0.5B-Instruct at one commit, limited by include patterns to the config, tokenizer and model.safetensors files (about 1 GB, Xet-stored). Resolves to the snapshot folder. Useful for checking fetch progress and cancel on a large file.

## Types
- **Fill** — Solid colour or gradient background
- **Math Operation** — Simple mathematical operations for one or two float values
- **String Map** — Map with key type string
- **Temperature** — Temperature data types

## Adapters
- **MapsString to Array** — Transform MapsString elements (STRING_MAP[str, X] → ARRAY[Y])

## Widgets
- **FillWidget** — Background fill editor (solid / linear / radial)
- **KnobWidget** — knob widget
- **TemperatureWidget** — Temperature with unit conversion
- **ValidatedNumberWidget** — Number widget with range clamping
