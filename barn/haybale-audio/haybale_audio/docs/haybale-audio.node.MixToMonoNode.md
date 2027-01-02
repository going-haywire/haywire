# Mix to Mono

Averages all channels of an audio block into one

Outputs one channel that is the average of the input's channels.

Averaging keeps the level of a stereo pair that carries the same signal on both sides.

## Inlets

- **Audio** · `AUDIO` — The block to mix down

## Outlets

- **Mono** · `AUDIO` — One channel, the average of the input's channels

## Reference

- Ports: `audio` (`haybale-audio:type:AUDIO`), `mono` (`haybale-audio:type:AUDIO`)
