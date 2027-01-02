# Progress Demo

Simulates slow work and shows its progress on the card: overall, per job, final stage.

Simulates slow work and shows its progress on the card.

Trigger `exec` to run. The Progress bar fills as the jobs pass, the Job bar
fills with the steps of the current job, and the closing "finishing" stage
sweeps the Progress bar because its length is unknown. `done` fires when
the run ends and `processed` gives the number of steps run.

## Inlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Jobs** · `INT` — Whole number
- **Steps per job** · `INT` — Whole number
- **Step (ms)** · `FLOAT` — Decimal number

## Config

- **Progress** · `PROGRESS` — Progress bar: empty while the node is idle, else how far it is and what it is doing
- **Job** · `PROGRESS` — Job bar: empty while the node is idle, else how far it is and what it is doing

## Outlets

- **Execution Signal** · `EXEC` — Signal for controlling execution flow between nodes
- **Processed** · `INT` — Whole number

## Settings

- **Progress** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Progress bar: empty while the node is idle, else how far it is and what it is doing
- **Job** (progress) · default `PROGRESS(active=False, fraction=None, label='')` — Job bar: empty while the node is idle, else how far it is and what it is doing

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `jobs` (`haywire-core:type:INT`), `steps` (`haywire-core:type:INT`), `step_ms` (`haywire-core:type:FLOAT`), `processed` (`haywire-core:type:INT`), `progress.main` (`haywire-core:type:PROGRESS`), `progress.job` (`haywire-core:type:PROGRESS`)
- Settings: `progress.main`, `progress.job`
