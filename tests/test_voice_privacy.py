from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

from neo import config
from neo.audio import tts


@pytest.mark.parametrize("cloud, engine, sent", [(False, "piper", 0), (True, "piper", 1), (False, "edge", 1)])
def test_a_broken_voice_does_not_send_text_out_without_permission(cloud, engine, sent):
    speaker = tts.Speaker.__new__(tts.Speaker)
    speaker._piper, speaker._voice, speaker._piper_failures = None, (Path("no.exe"), Path("no.onnx")), 0
    with (patch.object(config, "CLOUD_ENABLED", cloud), patch.object(config, "TTS_ENGINE", engine),
          patch.object(tts.Speaker, "_edge_pcm", return_value=(np.ones(10, np.float32), 16000)) as edge):
        pcm, _ = speaker._render("algo privado")
    assert edge.call_count == sent and pcm.size == 10 * sent
