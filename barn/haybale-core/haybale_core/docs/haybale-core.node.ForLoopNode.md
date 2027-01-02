# For Loop

Iterate with start, end, and step control

Standard for-loop iteration node.

Executes loop body from start index to end index with specified step.

Inputs:
    execute: Start loop execution
    start: Starting index (inclusive)
    end: Ending index (exclusive)
    step: Increment per iteration
    break_loop: Control inlet to break out of loop

Outputs:
    loop_body: Execute on each iteration
    index: Current iteration index
    completed: Execute when the loop has run through
    stopped: Execute when Break ended the loop

## Inlets

- **Execute** · `EXEC` — Starts the loop at Start
- **Start** · `INT` — First index, inclusive
- **End** · `INT` — Index the loop stops at, exclusive
- **Step** · `INT` — Added to the index each pass; negative counts down, 0 ends the loop at once
- **Break** · `EXEC` — Ends the loop and fires Stopped

## Outlets

- **Loop Body** · `EXEC` — Fires once per index; the next pass starts when the body's flow returns
- **Index** · `INT` — The current index, written before each Loop Body
- **Completed** · `EXEC` — Fires when the index reaches End
- **Stopped** · `EXEC` — Fires when Break ended the loop before it reached End

## Reference

- Ports: `execute` (`haywire-core:type:EXEC`), `start` (`haywire-core:type:INT`), `end` (`haywire-core:type:INT`), `step` (`haywire-core:type:INT`), `break_loop` (`haywire-core:type:EXEC`), `loop_body` (`haywire-core:type:EXEC`), `index` (`haywire-core:type:INT`), `completed` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`)
