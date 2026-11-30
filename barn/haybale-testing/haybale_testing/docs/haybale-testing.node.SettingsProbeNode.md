# Settings Probe

Test the Settings for debugging

Node that exercises all setting() — suppress spurious delete test.

## Outlets

- **Settings** · `TEST_STRING` — Text data

## Settings

- **Example String** (example) · default `'default string'` — An example string setting
- **Example Int** (example) · default `3` — An example integer setting
- **Example Float** (example) · default `5` — A float setting with explicit type_ override
- **Example Bool** (example) · default `False` — An example boolean setting
- **Example Choices** (example) · default `'fast'` — An example choices setting
- **Example Source** (example) · default `''` — A slow list behind a refresh button; it follows Example Choices
- **Example Color** (example) · default `'#00ff00'` — An example color setting
- **Example Vec2i** (example) · default `[4, 8]` — A 2-component integer vector
- **Example Vec3f** (example) · default `[1.0, 2.0, 3.0]` — A 3-component float vector
- **Example Vec4f** (example) · default `[0.0, 0.0, 0.0, 1.0]` — A 4-component float vector (e.g. RGBA or homogeneous coords)
- **Persistent Value** (example) · default `1.0` — Normal stored setting
- **Intensity** (example) · default `None` — Library-wide default intensity used by test nodes
- **Count Mirror** (example) · default `None` — Library-wide integer default used by test nodes
- **Label Mirror** (example) · default `None` — Library-wide string default used by test nodes
- **Enabled** (example) · default `None` — Library-wide boolean default used by test nodes
- **Mode** (example) · default `None` — Library-wide mode choice used by test nodes
- **Tint** (example) · default `None` — Library-wide color default used by test nodes
- **Offset** (example) · default `None` — Library-wide 2D integer offset used by test nodes
- **Position** (example) · default `None` — Library-wide 3D float position used by test nodes
- **Intensity (read-only)** (example) · default `None` — Library-wide default intensity used by test nodes
- **Count (read-only)** (example) · default `None` — Library-wide integer default used by test nodes
- **Label (read-only)** (example) · default `None` — Library-wide string default used by test nodes
- **Enabled (read-only)** (example) · default `None` — Library-wide boolean default used by test nodes
- **Mode (read-only)** (example) · default `None` — Library-wide mode choice used by test nodes
- **Tint (read-only)** (example) · default `None` — Library-wide color default used by test nodes
- **Offset (read-only)** (example) · default `None` — Library-wide 2D integer offset used by test nodes
- **Position (read-only)** (example) · default `None` — Library-wide 3D float position used by test nodes
- **Validated String** (example) · default `'hello'` — Must be non-empty
- **Clamped Positive** (example) · default `1.0` — Must be positive (validator rejects <= 0)
- **Even Integer** (example) · default `4` — Must be an even integer
- **Optional Int** (example) · default `None` — Rests absent. The declared range is the REAL range — no sentinel to admit.
- **Optional Float** (example) · default `None` — A validator constrains the PRESENT domain only; absence is always allowed.
- **Optional Bool** (example) · default `None` — Tri-state without a tri-state: True, False, or nothing.
- **Optional With Default** (example) · default `-1` — Rests at a VALUE and can still be cleared — so Reset and 'Set to none' differ.
- **Optional Restore** (example) · default `None` — Absent by default, but clicking 'none' enters 42 (per-use restore=).
- **Example String List** (example) · default `['One', 'Two', 'Three']`
- **Example Int List** (example) · default `[1, 2, 3]`
- **Example Float List** (example) · default `[0.5, 1.5]`

## Reference

- Key: `haybale-testing:node:SettingsProbeNode` · kind: node · class: `SettingsProbeNode`
- Ports: `settings` (`haybale-testing:type:TEST_STRING`)
- Settings: `example.example_string`, `example.example_int`, `example.example_float`, `example.example_bool`, `example.example_choices`, `example.example_source`, `example.example_color`, `example.example_vec2i`, `example.example_vec3f`, `example.example_vec4f`, `example.persistent_value`, `example.intensity`, `example.count_mirror`, `example.label_mirror`, `example.enabled`, `example.mode`, `example.tint`, `example.offset`, `example.position`, `example.intensity_ro`, `example.count_ro`, `example.label_ro`, `example.enabled_ro`, `example.mode_ro`, `example.tint_ro`, `example.offset_ro`, `example.position_ro`, `example.validated_string`, `example.clamped_positive`, `example.even_int`, `example.optional_int`, `example.optional_float`, `example.optional_bool`, `example.optional_with_default`, `example.optional_restore`, `example.example_string_list`, `example.example_int_list`, `example.example_float_list`
