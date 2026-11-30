# Audio Devices

This machine's audio devices and whether each works now

System default and each added device, with its input and output and whether each works now.

A row shows the device's name, a tag per side (`in`, `out`) and, below, what the sound system
lists for each side now or why it does not work: not plugged in, not added on this machine, or
the device list cannot be read. With ADMIN a device can be added, edited and removed. The
refresh button reads the devices again at once.

Below, *Used by graphs, not added* lists each name a Device In or Device Out uses that is no
device here: a graph from another machine, or one saved before its devices were added, which
names the sound card itself. *Add* adds it under that name, on the device the sound system
lists under it, so the graph needs no change.

## Reference

- Key: `haybale-audio:editor:AudioDevicesEditor` · kind: editor · class: `AudioDevicesEditor`
- default_slot: `action`
- opens: `OpenBehavior.REQUIRED`
- order: `100`
