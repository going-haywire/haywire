# Progress Demo

Simulates slow work and shows its progress on the card: overall, per job, final stage.

Simulates slow work and shows its progress on the card.

Trigger `exec` to run. The Progress bar fills as the jobs pass, the Job bar
fills with the steps of the current job, and the closing "finishing" stage
sweeps the Progress bar because its length is unknown. `done` fires when
the run ends and `processed` gives the number of steps run.

## Inlets

- **Execution Signal** · `EXEC` — Runs the simulated jobs, then the finishing stage
- **Jobs** · `INT` — Number of jobs to run; below 0 counts as 0
- **Steps per job** · `INT` — Steps in each job; below 0 counts as 0
- **Step (ms)** · `FLOAT` — How long each step sleeps, in milliseconds

## Config

- **Progress** · `PROGRESS`
- **Job** · `PROGRESS`

## Outlets

- **Execution Signal** · `EXEC` — Fires when the run ends
- **Processed** · `INT` — Number of steps the run took

## Settings

- **Progress** (progress) · default `PROGRESS(active=False, fraction=None, label='')`
- **Job** (progress) · default `PROGRESS(active=False, fraction=None, label='')`

## Reference

- Ports: `exec` (`haywire-core:type:EXEC`), `done` (`haywire-core:type:EXEC`), `jobs` (`haywire-core:type:INT`), `steps` (`haywire-core:type:INT`), `step_ms` (`haywire-core:type:FLOAT`), `processed` (`haywire-core:type:INT`), `progress.main` (`haywire-core:type:PROGRESS`), `progress.job` (`haywire-core:type:PROGRESS`)
- Settings: `progress.main`, `progress.job`
