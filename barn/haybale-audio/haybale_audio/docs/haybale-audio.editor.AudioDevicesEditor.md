# Audio Devices

`haybale-audio:editor:AudioDevicesEditor` · kind: editor

This machine's audio devices and whether each works now

## Details

- **default_slot**: `action`
- **opens**: `OpenBehavior.REQUIRED`
- **order**: `100`

## Notes

System default and each added device, with its input and output and whether each works now.

A row shows the device's name, a tag per side (`in`, `out`) and, below, what the sound system
lists for each side now, whether a node uses it (`in use`), or why it does not work: not
plugged in, not added on this machine, silent (open, but it delivers or takes no audio), or the
device list cannot be read. With ADMIN a device can be added, edited and removed, with its
output's Device Buffer: the audio the device holds ahead, shared by every Device Out on it. The
refresh button reads the devices again at once.

System default is a device too, always first: its input and output are the devices the sound
system chooses now. It is built in, so it cannot be removed or renamed; editing it changes its
Device Buffer only.

Below, *Used by graphs, not added* lists each name a Device In or Device Out uses that is no
device here: a graph from another machine, or one saved before its devices were added, which
names the sound card itself. *Add* adds it under that name, on the device the sound system
lists under it, so the graph needs no change.
