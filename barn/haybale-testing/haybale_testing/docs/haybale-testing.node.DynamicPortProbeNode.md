# Dynamic Port Probe

Node with dynamically configurable ports for testing the validation pipeline.

Covers push/pop, hot reload and edge survival.

Static ports (always present):
- bool_inlet, bool_outlet

Dynamic ports (controlled by port_count config):
- dynamic_inlet_0..N  (TEST_INT)
- dynamic_outlet_0..N (TEST_INT)

## Inlets

- **Bool Inlet** · `TEST_BOOL` — True or False
- **Port Count** · `TEST_INT` — Whole number
- **Dynamic Inlet 0** · `TEST_INT` — Whole number
- **Dynamic Inlet 1** · `TEST_INT` — Whole number

## Outlets

- **Bool Outlet** · `TEST_BOOL` — True or False
- **Dynamic Outlet 0** · `TEST_INT` — Whole number
- **Dynamic Outlet 1** · `TEST_INT` — Whole number

## Reference

- Key: `haybale-testing:node:DynamicPortProbeNode` · kind: node · class: `DynamicPortProbeNode`
- Ports: `bool_inlet` (`haybale-testing:type:TEST_BOOL`), `bool_outlet` (`haybale-testing:type:TEST_BOOL`), `port_count` (`haybale-testing:type:TEST_INT`), `dynamic_inlet_0` (`haybale-testing:type:TEST_INT`), `dynamic_outlet_0` (`haybale-testing:type:TEST_INT`), `dynamic_inlet_1` (`haybale-testing:type:TEST_INT`), `dynamic_outlet_1` (`haybale-testing:type:TEST_INT`)
