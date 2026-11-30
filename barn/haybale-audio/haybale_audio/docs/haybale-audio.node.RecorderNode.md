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

- **Write** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Stop** · `EXEC` — Signal for controlling execution flow between nodes
- **Audio** · `AUDIO` — Block to append
- **Path** · `FILE_PATH` — File to write; its extension picks the format

## Config

- **Status** · `STRING` — Text data

## Outlets

- **Next** · `AUDIO_EXEC` — Signal for sequencing the nodes of an audio flow
- **Frames** · `INT` — Whole number

## Reference

- Key: `haybale-audio:node:RecorderNode` · kind: node · class: `RecorderNode`
- Ports: `write` (`haybale-audio:type:AUDIO_EXEC`), `stop` (`haywire-core:type:EXEC`), `audio` (`haybale-audio:type:AUDIO`), `path` (`haywire-core:type:FILE_PATH`), `status` (`haywire-core:type:STRING`), `next` (`haybale-audio:type:AUDIO_EXEC`), `frames` (`haywire-core:type:INT`)
