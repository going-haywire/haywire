# volumes

Where the built-in volumes are on this machine.

Set the Examples location in the project's settings to move that project's Examples
volume, or in `~/.haywire/settings.json` to give every project one examples folder.
Empty means the project's `examples` folder; a relative path starts at the project folder.

```python
VolumeSettings().examples_location = "/Users/me/haywire-examples"
```
