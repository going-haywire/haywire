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

- **Execute** · `EXEC` — Signal for controlling execution flow between nodes
- **Start** · `INT` — Whole number
- **End** · `INT` — Whole number
- **Step** · `INT` — Whole number
- **Break** · `EXEC` — Signal for controlling execution flow between nodes

## Outlets

- **Loop Body** · `EXEC` — Signal for controlling execution flow between nodes
- **Index** · `INT` — Whole number
- **Completed** · `EXEC` — Signal the loop completed
- **Stopped** · `EXEC` — Signal if the loop was interruted and was never completed

## Reference

- Key: `haybale-core:node:ForLoopNode` · kind: node · class: `ForLoopNode`
- Ports: `execute` (`haywire-core:type:EXEC`), `start` (`haywire-core:type:INT`), `end` (`haywire-core:type:INT`), `step` (`haywire-core:type:INT`), `break_loop` (`haywire-core:type:EXEC`), `loop_body` (`haywire-core:type:EXEC`), `index` (`haywire-core:type:INT`), `completed` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`)
