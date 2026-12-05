# Audio devices

This machine's audio devices: their names, whether each works now, and one open stream per device shared by every node using it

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

A silent Line is revived (``revive``) each time it goes silent or opens silent, and on
request: through JACK the sound system suspends and resumes the device (PipeWire's Pulse
layer); under PortAudio the Line closes, the devices are read again if no other Line is open,
and its users open the device again. Health says ``silent, reviving`` meanwhile, and why a
revive failed. A failed revive is tried again while the device's Line stays open and silent,
after ``REVIVE_RETRY_S``, doubled after each failure up to ``REVIVE_RETRY_MAX_S``; a request
tries it at once.
