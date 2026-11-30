# Audio devices

This machine's audio devices: their names, and whether each works now

Owns this machine's device list and watches the sound system for devices coming and going.

One per app, shared by every session. From the first time anything reads the devices, a thread
of its own lists them whenever the sound system reports a change (JACK on Linux), and every
``Device watch`` seconds looks for a sound server that started or stopped. Each change is
published as a payload-free ``AudioDevicesChanged`` scheduled onto the event loop; ``health``
reads the last listing, so drawing never lists devices.

## Reference

- Key: `haybale-audio:state:AudioDevicesState` · kind: state · class: `AudioDevicesState`
