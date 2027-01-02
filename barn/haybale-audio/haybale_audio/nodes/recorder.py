"""Recorder — writes the audio blocks of a flow to a file."""

from __future__ import annotations

from haybale_audio.emitter import post_setting
from haybale_audio.io.files import BlockWriter
from haybale_audio.value import AudioBlock
from haywire.api import (
    EXEC,
    FILE_PATH,
    INT,
    STRING,
    BaseNode,
    ExecutionContext,
    LabelWidget,
    NodeSettings,
    NodeType,
    PathWidget,
    PortType,
    Promotable,
    StoreStrategy,
    VolumePath,
    bag,
    node,
    resolve_volume_path,
    setting,
)

_EXTENSIONS = [".wav", ".flac", ".ogg", ".mp3"]


class RecorderSettings(NodeSettings):
    """What the recording does now."""

    status = setting[STRING](
        "Idle",
        label="Status",
        category="Recording",
        description=(
            "What the recording does now: Idle, Recording with the seconds written, or Stopped. On "
            "the card by default; promote it to an outlet to read it in the graph."
        ),
        widget=LabelWidget.config(),
        promotable=Promotable.OUTLET | Promotable.CONFIG,
        promote_default=PortType.CONFIG,
        store=StoreStrategy.NEVER,
    )


@node(
    label="Recorder",
    description="Writes audio blocks to a file",
    menu="audio/io",
    search_tags=["audio", "record", "write", "save", "file", "wav", "flac", "ogg"],
    node_type=NodeType.CONTROL,
)
class RecorderNode(BaseNode):
    """Appends each block to a file.

    The first block opens it and fixes its channel count and sample
    rate; a later block that differs is an error. WAV files are written as 32-bit float.

    Inputs:
        write: Append the block on `audio` (wire it to an Audio Event's Block Ready)
        stop: Close the file; the next `write` starts a new recording
        audio: The block to append
        path: File to write; its extension picks the format

    Outputs:
        next: Control flow after a block is written
        frames: Frames written to the current file
    """

    recording = bag(RecorderSettings)

    def init(self) -> None:
        from haybale_audio.types.audio import AUDIO
        from haybale_audio.types.audio_exec import AUDIO_EXEC

        self.add(
            AUDIO_EXEC.as_inlet(
                "write",
                label="Write",
                description="Appends the block on Audio to the file, opening it if closed",
            )
        )
        self.add(
            EXEC.as_inlet(
                "stop", label="Stop", description="Closes the file; the next Write starts a new recording"
            )
        )
        self.add(AUDIO.as_inlet("audio", label="Audio", description="Block to append"))
        self.add(
            FILE_PATH.as_inlet(
                "path",
                label="Path",
                widget=PathWidget.config(properties={"mode": "save", "extensions": _EXTENSIONS}),
                description="File to write; its extension picks the format",
            )
        )
        self.add(AUDIO_EXEC.as_outlet("next", label="Next", description="Fires after each written block"))
        self.add(INT.as_outlet("frames", label="Frames", description="Frames written to the current file"))

    def post_init(self) -> None:
        self.hb_writer: BlockWriter | None = None

    def on_shutdown(self, context: ExecutionContext) -> None:
        self.hb_close()

    def on_teardown(self) -> None:
        self.hb_close()

    def worker(
        self, context: ExecutionContext, audio: AudioBlock | None = None, path: VolumePath | None = None
    ) -> str | None:
        if context.control_pin == "stop":
            self.hb_close()
            post_setting(self, self.recording, "status", "Stopped")
            return None
        if audio is None or path is None:
            raise ValueError("write needs both an audio block and a path")
        if self.hb_writer is None:
            self.hb_writer = BlockWriter(resolve_volume_path(path))
        self.hb_writer.write(audio)
        self.out("frames", self.hb_writer.frames_written)
        post_setting(
            self,
            self.recording,
            "status",
            f"Recording {self.hb_writer.frames_written / audio.sample_rate:.1f} s",
        )
        return "next"

    def hb_close(self) -> None:
        # post_init() may never have run (init() failed during a reset or reload).
        writer = getattr(self, "hb_writer", None)
        if writer is not None:
            writer.close()
            self.hb_writer = None
