# Select Channel

Picks, reorders or repeats the channels of an audio block

Builds a block from the channels named in `Channels`, in that order.

`Channels` is a list of channel numbers from 0 and inclusive ranges: `0` is the first channel,
`1, 0` swaps a stereo pair, `0, 0` makes mono into stereo, `2-3` takes the third and fourth.
An error names a channel the block does not have.

## Inlets

- **Audio** · `AUDIO` — The block to take channels from

## Config

- **Channels** · `STRING` — Channel numbers from 0, like 0, 2-3

## Outlets

- **Selected** · `AUDIO` — The channels named in Channels, in that order

## Reference

- Ports: `audio` (`haybale-audio:type:AUDIO`), `channels` (`haywire-core:type:STRING`), `selected` (`haybale-audio:type:AUDIO`)
