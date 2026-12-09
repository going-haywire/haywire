# Audio Devices

This machine's audio devices, whether each works now, and their levels

System default and each added device, with its input and output and whether each works now.

A row shows the device's name, a tag per side (`in`, `out`) and, below, what the sound system
lists for each side now, whether a node uses it (`in use`), or why it does not work: not
plugged in, not added on this machine, silent (open, but it delivers or takes no audio), or the
device list cannot be read. With ADMIN a device can be added, edited and removed, with its
output's Minimum latency: the least delay heard from every Device Out on it, the device's own
latency included, which holds raise. The refresh button reads the devices again at once.

The chevron folds a row out to monitor its device, side by side: one meter per channel with a
clip mark, the sample rate and channels, then the period, latency and dropouts, and for an
input the audio it missed (`missed 120 ms`: input the device skipped while the program was
busy). How many numbers show is Audio's ``Diagnostics`` setting: *Warnings* (the default)
shows the period, latency and dropouts only within 10 s of a dropout or missed input, *Quiet*
never, *Verbose* always. *Listen*
(OPERATE) opens an input no graph uses, so its meters show; *Test tone* (OPERATE) plays a
short, quiet tone on an output. Folded in, the row shows one bar: its loudest channel, held for
two seconds, green, amber after a clip or a dropout, red while the device does not work. The
``Meters`` setting turns the meters and the bar off; the numbers and the buttons stay.

A silent side is revived by itself, again at longer intervals while it stays silent, and its
fold-out offers *Revive* (OPERATE) to try at once: on Linux the sound server suspends and
resumes the device (PipeWire's Pulse layer, ``pactl``), on macOS and Windows its stream is
opened again. Its line says ``silent, reviving`` meanwhile, and why a revive failed.

System default is a device too, always first: its input and output are the devices the sound
system chooses now. It is built in, so it cannot be removed or renamed; editing it changes its
Minimum latency only.

Below, *Used by graphs, not added* lists each name a Device In or Device Out uses that is no
device here: a graph from another machine, or one saved before its devices were added, which
names the sound card itself. *Add* adds it under that name, on the device the sound system
lists under it, so the graph needs no change.

## Reference

- default_slot: `action`
- opens: `OpenBehavior.REQUIRED`
- order: `100`
