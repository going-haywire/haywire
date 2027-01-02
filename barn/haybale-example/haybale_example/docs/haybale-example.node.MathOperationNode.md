# Math Operation

Applies the chosen operation (add, subtract, multiply, divide) to two float values.

Applies the chosen operation to Value A and Value B; division by zero gives 0.0.

> **Deprecated:** This node will be moved to the math library

## Inlets

- **Operator** · `MATH_OPERATION` — The operation applied to Value A and Value B
- **Value A** · `FLOAT` — The first operand
- **Value B** · `FLOAT` — The second operand; dividing by 0 gives 0

## Outlets

- **Result** · `FLOAT` — Value A and Value B combined by Operator

## Reference

- Ports: `operator` (`haybale-example:type:MATH_OPERATION`), `value_a` (`haywire-core:type:FLOAT`), `value_b` (`haywire-core:type:FLOAT`), `result` (`haywire-core:type:FLOAT`)
