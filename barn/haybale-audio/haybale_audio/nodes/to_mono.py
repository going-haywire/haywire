"""Mix to Mono — averages all channels of a block."""

from __future__ import annotations

from haybale_audio.dsp import channels as ops
from haybale_audio.value import AudioBlock
from haywire.api import BaseNode, ExecutionContext, NodeType, node


@node(
    label="Mix to Mono",
    description="Averages all channels of an audio block into one",
    menu="audio/channels",
    search_tags=["audio", "mono", "mix", "downmix", "average", "stereo"],
    node_type=NodeType.DATA,
)
class MixToMonoNode(BaseNode):
    """Outputs one channel that is the average of the input's channels.

    Averaging keeps the level of a stereo pair that carries the same signal on both sides.
    """

    def init(self) -> None:
        from haybale_audio.types.audio import AUDIO

        self.add(AUDIO.as_inlet("audio", label="Audio", description="The block to mix down"))
        self.add(
            AUDIO.as_outlet(
                "mono", label="Mono", description="One channel, the average of the input's channels"
            )
        )

    def worker(self, context: ExecutionContext, audio: AudioBlock | None) -> None:
        if audio is None:
            raise ValueError("no audio block")
        self.out("mono", ops.to_mono(audio))
