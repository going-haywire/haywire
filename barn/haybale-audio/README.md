# Audio

<!-- marketstall:share-url:start -->
*Subscribe URL not yet published — run `uv run --frozen haywire share --bump patch`.*
<!-- marketstall:share-url:end -->

Audio blocks, events and routing shared by speech and streaming libraries

## Nodes
### Audio
- **Audio Clock** — Emits a silent audio block at a steady rate
- **Audio Event** — Triggered for each audio block a connected audio emitter delivers
- **Audio Mixer** — Sums several audio sources into one block per clock tick
- **Clip Event** — Triggered for each audio clip a connected clip emitter delivers
- **Clip Player** — Plays an audio clip as audio blocks, in real time
- **Clip Queue** — Holds audio clips until a flow takes them, one at a time
- **Clip Segmenter** — Cuts a live audio flow into clips at the pauses, such as one clip per sentence
- **Collect Clip** — Gathers the audio blocks of a flow into one clip, sent on Stop
- **Device In** — Records a sound device's input as audio blocks
- **Device Out** — Plays audio blocks on a sound device
- **File Player** — Plays an audio file as audio blocks, in real time
- **Merge Channels** — Stacks audio blocks into one block with all their channels
- **Mix to Mono** — Averages all channels of an audio block into one
- **Reblock** — Re-cuts audio blocks to a fixed size and delivers them to Audio Event nodes
- **Recorder** — Writes audio blocks to a file
- **Resample** — Converts audio blocks to another sample rate and delivers them to Audio Event nodes
- **Select Channel** — Picks, reorders or repeats the channels of an audio block
- **Split Channels** — Gives each channel of an audio block its own output

## Types
- **Audio** — A block of audio samples. Never saved with the graph.
- **Audio Callback** — Subscription for emitters that deliver audio blocks
- **Audio Clip** — A whole audio clip, such as one utterance, as one block. Never saved with the graph.
- **Audio Execution Signal** — Signal for sequencing the nodes of an audio flow
- **Clip Callback** — Subscription for emitters that deliver whole audio clips

## Settings
- **Audio** — The audio device manager

## Farmhands
- **Audio status** — The Device In and Device Out nodes' counters, and each audio device's health.

## States
- **Audio devices** — This machine's audio devices: their names, whether each works now, and one open stream per device shared by every node using it

## Panels
- **Audio** — How the sound devices are watched, kept open and metered, how Device Out's latency follows the load, and how much the audio nodes say.

## Editors
- **Audio Devices** — This machine's audio devices, whether each works now, and their levels
