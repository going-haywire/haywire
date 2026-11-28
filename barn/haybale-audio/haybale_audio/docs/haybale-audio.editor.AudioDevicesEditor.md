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
lists for each side now or why it does not work: not plugged in, not added on this machine, or
the device list cannot be read. With ADMIN a device can be added, edited and removed. The
refresh button reads the devices again at once.
