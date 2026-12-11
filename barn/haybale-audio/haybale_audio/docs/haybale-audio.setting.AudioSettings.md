# Audio

The audio device manager

How the devices are watched and metered, and how far and how fast the playback buffers grow.

``buffer_growth_ms`` and ``buffer_drain_ms_s`` are defaults: each Device Out follows them until
it sets its own. ``drain_delay_s`` is the library's alone. Every Audio Mixer input follows all
three, from its next start.
