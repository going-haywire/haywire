# Recorder

Writes audio blocks to a file

Appends each block to a file.

The first block opens it and fixes its channel count and sample
rate; a later block that differs is an error. WAV files are written as 32-bit float.

Inputs:
    write: Append the block on `audio` (wire it to an Audio Event's Block Ready)
    stop: Close the file; the next `write` starts a new recording
    audio: The block to append
    path: File to write; its extension picks the format

Outputs:
    next: Control flow after a block is written
    frames: Frames written to the current file

## Inlets

- **Write** · `AUDIO_EXEC` — Appends the block on Audio to the file, opening it if closed
- **Stop** · `EXEC` — Closes the file; the next Write starts a new recording
- **Audio** · `AUDIO` — Block to append
- **Path** · `FILE_PATH` — File to write; its extension picks the format

## Config

- **Status** · `STRING` — What the recording does now: Idle, Recording with the seconds written, or Stopped. On the card by default; promote it to an outlet to read it in the graph.

## Outlets

- **Next** · `AUDIO_EXEC` — Fires after each written block
- **Frames** · `INT` — Frames written to the current file

## Settings

- **Status** (recording) · default `'Idle'` — What the recording does now: Idle, Recording with the seconds written, or Stopped. On the card by default; promote it to an outlet to read it in the graph.

## Reference

- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `path` (`haywire-core:type:FILE_PATH`), `next` (`haybale-audio:type:AUDIO_EXEC`), `frames` (`haywire-core:type:INT`), `recording.status` (`haywire-core:type:STRING`)
- Settings: `recording.status`
