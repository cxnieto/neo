# Third-party code and models

**In this repository**

- `neo/data/voiceprint.npz` and the method in `neo/audio/voiceprint.py` come from
  [Resemblyzer](https://github.com/resemble-ai/Resemblyzer) 0.1.4 (Resemble AI), Apache License 2.0
  (<https://www.apache.org/licenses/LICENSE-2.0>). Changes: rewritten with NumPy instead of PyTorch, and the
  weights converted by `tools/convert_voiceprint.py`, which also checks that both give the same voiceprints.

**Downloaded to your PC by `neo.setup`, never redistributed here**

- [Piper](https://github.com/rhasspy/piper) and the voice
  [es_MX-ald-medium](https://huggingface.co/rhasspy/piper-voices).
- Whisper models for [faster-whisper](https://github.com/SYSTRAN/faster-whisper).
- [multilingual-e5-small](https://huggingface.co/Xenova/multilingual-e5-small) (ONNX).
- NVIDIA cuBLAS, cuDNN and NVRTC, from their official PyPI packages.
- The language model, through [Ollama](https://ollama.com).
