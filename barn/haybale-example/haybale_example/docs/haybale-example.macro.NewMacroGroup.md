# NewMacroGroup

TestMacroGroup to see how macros work

## Inlets

- **Execute** · `EXEC` — Runs the inner group's two Performance Testers, then one more
- **Input 5** · `FLOAT` — A number fed to the Performance Testers inside
- **Input 6** · `FLOAT` — A number fed to the Performance Testers inside
- **Input 7** · `FLOAT` — A number fed to the Performance Testers inside
- **Input 8** · `FLOAT` — A number fed to the Performance Testers inside
- **Input 9** · `FLOAT` — A number fed to the Performance Testers inside
- **Input 0** · `FLOAT` — A number fed to the Performance Testers inside
- **Str 0** · `TEST_STRING` — Text passed to the Add Port Test probe inside

## Outlets

- **Trigger** · `EXEC` — Fires when the last Performance Tester triggers
- **Output 0** · `FLOAT` — A number the last Performance Tester passes through
- **Output 1** · `FLOAT` — A number the last Performance Tester passes through
- **Output 2** · `FLOAT` — A number the last Performance Tester passes through
- **Output 3** · `FLOAT` — A number the last Performance Tester passes through
- **Output 4** · `FLOAT` — A number the last Performance Tester passes through
- **Output 9** · `FLOAT` — A number the last Performance Tester passes through

## Reference

- Ports: `in_exec` (`haywire-core:type:EXEC`), `in_float_inlet_5` (`haywire-core:type:FLOAT`), `in_float_inlet_6` (`haywire-core:type:FLOAT`), `in_float_inlet_7` (`haywire-core:type:FLOAT`), `in_float_inlet_8` (`haywire-core:type:FLOAT`), `in_float_inlet_9` (`haywire-core:type:FLOAT`), `in_slot_0` (`haywire-core:type:FLOAT`), `in_slot_3` (`haybale-testing:type:TEST_STRING`), `out_trigger` (`haywire-core:type:EXEC`), `out_float_outlet_0` (`haywire-core:type:FLOAT`), `out_float_outlet_1` (`haywire-core:type:FLOAT`), `out_float_outlet_2` (`haywire-core:type:FLOAT`), `out_float_outlet_3` (`haywire-core:type:FLOAT`), `out_float_outlet_4` (`haywire-core:type:FLOAT`), `out_slot_0` (`haywire-core:type:FLOAT`)
