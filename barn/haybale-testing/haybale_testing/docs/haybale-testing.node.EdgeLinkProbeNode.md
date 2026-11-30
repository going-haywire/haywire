# Edge Link Probe

Node specifically to test connection behaviors in the UI.

It has a wide variety of inlet and outlet types
to test all the different connection rules.
It does not perform any actual logic in its worker,
it just serves as a testbed for connections.

## Inlets

- **Callback Signal** · `CALLBACK` — Signal for callback execution between nodes
- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Boolean Inlet** · `TEST_BOOL` — True or False
- **Int Inlet** · `TEST_INT` — Whole number
- **Float Inlet** · `TEST_FLOAT` — Decimal number
- **String Input** · `TEST_STRING` — Text data
- **Temperature Inlet** · `TEST_TEMPERATURE` — Temperature in Celsius
- **Pooled BOOL Inlet** · `POOLED` — Multi-source aggregation
- **Pooled INT Inlet** · `POOLED` — Multi-source aggregation
- **Pooled FLOAT Inlet** · `POOLED` — Multi-source aggregation
- **Pooled Temperature Inlet** · `POOLED` — Multi-source aggregation
- **Pooled STRING Inlet** · `POOLED` — Multi-source aggregation
- **Pooled ARRAY[STRING] Inlet** · `POOLED` — Multi-source aggregation

## Outlets

- **Callback Signal** · `CALLBACK` — Signal for callback execution between nodes
- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Boolean Output** · `TEST_BOOL` — True or False
- **Integer Output** · `TEST_INT` — Whole number
- **Float Output** · `TEST_FLOAT` — Decimal number
- **Temperature Output** · `TEST_TEMPERATURE` — Temperature in Celsius
- **Text Output** · `TEST_STRING` — Text data
- **ARRAY[TEST_BOOL]** · `ARRAY` — Homogeneous typed array
- **ARRAY[TEST_INT]** · `ARRAY` — Homogeneous typed array
- **ARRAY[TEST_FLOAT]** · `ARRAY` — Homogeneous typed array
- **ARRAY[TEST_TEMPERATURE]** · `ARRAY` — Homogeneous typed array
- **ARRAY[TEST_STRING]** · `ARRAY` — Homogeneous typed array

## Reference

- Key: `haybale-testing:node:EdgeLinkProbeNode` · kind: node · class: `EdgeLinkProbeNode`
- Ports: `callback_inlet` (`haywire-core:type:CALLBACK`), `execute_inlet` (`haywire-core:type:EXEC`), `bool_inlet` (`haybale-testing:type:TEST_BOOL`), `int_inlet` (`haybale-testing:type:TEST_INT`), `float_inlet` (`haybale-testing:type:TEST_FLOAT`), `string_inlet` (`haybale-testing:type:TEST_STRING`), `temperature_inlet` (`haybale-testing:type:TEST_TEMPERATURE`), `pooled_bool_inlet` (`haybale-core:type:POOLED`), `pooled_int_inlet` (`haybale-core:type:POOLED`), `pooled_float_inlet` (`haybale-core:type:POOLED`), `pooled_temperature_inlet` (`haybale-core:type:POOLED`), `pooled_string_inlet` (`haybale-core:type:POOLED`), `pooled_array_string_inlet` (`haybale-core:type:POOLED`), `callback_outlet` (`haywire-core:type:CALLBACK`), `execute_out` (`haywire-core:type:EXEC`), `bool_outlet` (`haybale-testing:type:TEST_BOOL`), `int_outlet` (`haybale-testing:type:TEST_INT`), `float_outlet` (`haybale-testing:type:TEST_FLOAT`), `temperature_outlet` (`haybale-testing:type:TEST_TEMPERATURE`), `string_outlet` (`haybale-testing:type:TEST_STRING`), `array_bool_outlet` (`haybale-core:type:ARRAY`), `array_int_outlet` (`haybale-core:type:ARRAY`), `array_float_outlet` (`haybale-core:type:ARRAY`), `array_temperature_outlet` (`haybale-core:type:ARRAY`), `array_string_outlet` (`haybale-core:type:ARRAY`)
