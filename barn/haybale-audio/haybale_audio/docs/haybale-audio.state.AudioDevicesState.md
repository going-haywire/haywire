# Audio devices

`haybale-audio:state:AudioDevicesState` · kind: state

This machine's audio devices: their names, whether each works now, and one open stream per device shared by every node using it

## Notes

Owns this machine's device list and watches the sound system for devices coming and going.

One per app, shared by every session. From the first time anything reads the devices, a thread
of its own lists them whenever the sound system reports a change (JACK on Linux), and every
``Device watch`` seconds looks for a sound server that started or stopped. Each change is
published as a payload-free ``AudioDevicesChanged`` scheduled onto the event loop; ``health``
reads the last listing, so drawing never lists devices.

It keeps the open Lines (``lines``), one stream per device and direction, which Device In and
Device Out take: a device with an open Line is ``working``, or ``silent`` once it delivers or
takes no audio. Under PortAudio, which reports no devices coming or going, every check reads
the devices again while no Line is open; it cannot while one is.
