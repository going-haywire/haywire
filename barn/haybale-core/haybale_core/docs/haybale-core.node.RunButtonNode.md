# Run Button

A button on the card that triggers connected Tick Event flows while the graph runs

A button on the card that triggers connected Tick Event flows while the graph runs.

Wire `Begin Play` to `Start`, and the `Listen` outlet of each Tick Event to
`Trigger`. Every press of *Run* then starts each connected Tick Event's flow
once; the Tick Event's *Delta Time* is the time since the previous press.

```text
Begin Play → Start                 Tick Event.Listen → Trigger
                                   Tick Event → For Each File → …
```

The button works from *Start* until *Stop* or until the graph stops. A press
made while the graph is stopped shows as pending and is cleared when the graph
starts again.

Tick Events set to *Pooled* share the presses: the next free one runs each press,
and *Backlog Size* presses wait while all are busy (*When Full* decides the rest).

## Inlets

- **Start** · `EXEC` — Enables the button
- **Stop** · `EXEC` — Disables the button
- **Trigger** · `POOLED` — Tick Event Listen outlets whose flows a press triggers

## Config

- **Run** · `BOOL` — Press to trigger the connected flows once

## Outlets

- **Started** · `EXEC` — Runs after Start
- **Stopped** · `EXEC` — Runs after Stop

## Settings

- **Backlog Size** (backlog) · default `16` — How many events wait while every pooled listener is busy.
- **When Full** (backlog) · default `'Drop oldest'` — Drop oldest makes room by losing the oldest waiting event. Wait holds the emitter up to 5 s for room, then loses the new event.
- **Run** (button) · default `False` — Press to trigger the connected flows once

## Reference

- Key: `haybale-core:node:RunButtonNode` · kind: node · class: `RunButtonNode`
- Ports: `start` (`haywire-core:type:EXEC`), `stop` (`haywire-core:type:EXEC`), `callbacks` (`haybale-core:type:POOLED`), `started` (`haywire-core:type:EXEC`), `stopped` (`haywire-core:type:EXEC`), `button.run` (`haywire-core:type:BOOL`)
- Settings: `backlog.size`, `backlog.full`, `button.run`
