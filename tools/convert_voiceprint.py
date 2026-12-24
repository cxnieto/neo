"""Takes the weights out of resemblyzer and checks that neo.audio.voiceprint gives the same voiceprints.

    pip install resemblyzer torch
    python tools/convert_voiceprint.py [recordings.wav ...]
"""
import sys
import wave
from pathlib import Path

import librosa
import numpy as np
import torch
from resemblyzer import VoiceEncoder, preprocess_wav

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from neo.audio import voiceprint  # noqa: E402


def read(path: str) -> np.ndarray:
    with wave.open(path) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768


# The weights use the format from before PyTorch 1.6, which newer versions (2.16) refuse by default.
# This file comes with the package, so it is trusted.
load = torch.load
torch.load = lambda *a, **k: load(*a, **k, weights_only=False)
encoder = VoiceEncoder("cpu", verbose=False)
state = {k.removeprefix("lstm.").replace("linear.", "linear_"): v.detach().numpy().astype(np.float32)
         for k, v in encoder.state_dict().items() if not k.startswith("similarity")}
state["mel"] = librosa.filters.mel(sr=16000, n_fft=400, n_mels=40).astype(np.float32)
np.savez_compressed(voiceprint.WEIGHTS, **state)
worst = 1.0
for path in sys.argv[1:]:
    wav = read(path)
    with torch.no_grad():
        original = encoder.embed_utterance(preprocess_wav(wav, 16000))
    mine = voiceprint.embed(wav)
    worst = min(worst, float(original @ mine))
print(f"{voiceprint.WEIGHTS.stat().st_size / 1e6:.1f} MB, worst similarity with the original over "
      f"{len(sys.argv) - 1} recordings: {worst:.6f}")
