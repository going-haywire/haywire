# Mix to Mono

Averages all channels of an audio block into one

Outputs one channel that is the average of the input's channels.

Averaging keeps the level of a stereo pair that carries the same signal on both sides.

## Inlets

- **Audio** · `AUDIO` — A block of audio samples. Never saved with the graph.

## Outlets

- **Mono** · `AUDIO` — A block of audio samples. Never saved with the graph.

## Reference

- Key: `haybale-audio:node:MixToMonoNode` · kind: node · class: `MixToMonoNode`
- Ports: `audio` (`haybale-audio:type:AUDIO`), `mono` (`haybale-audio:type:AUDIO`)
