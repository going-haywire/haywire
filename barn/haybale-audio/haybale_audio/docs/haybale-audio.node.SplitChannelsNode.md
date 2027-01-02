# Split Channels

Gives each channel of an audio block its own output

Outputs single channels of the input block.

Output `Channel 0` is the first channel, `Channel 1`
the second, and so on.

Connect the open output at the bottom to something: it becomes the output for the next channel
and a new open output appears below. Removing an output leaves the numbers of the others as they
are. An error names a channel the block does not have.

## Inlets

- **Audio** · `AUDIO` — The block to split into channels

## Outlets

- **Channel 0** · `ADD` — Connect to add an output for channel 0

## Reference

- Ports: `audio` (`haybale-audio:type:AUDIO`), `ch_0` (`haywire-core:type:ADD`)
