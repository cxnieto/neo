# -*- mode: python ; coding: utf-8 -*-
# Builds dist\NEO. What is heavy or differs per PC (CUDA, Piper, models) is downloaded by neo.setup.
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = [("personality.json", "."), ("neo.ico", "."), ("LICENSE", "."), ("THIRD_PARTY.md", "."),
         ("neo/policy.toml", "neo"), ("neo/data", "neo/data")]
datas += collect_data_files("neo.panel", includes=["*.html", "*.js"])
binaries = []
hiddenimports = collect_submodules("neo", filter=lambda name: name != "neo.selftest")
for package in ("customtkinter", "faster_whisper", "ctranslate2", "onnxruntime", "sounddevice"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
for package in ("intent_router", "durable_agent", "toolgate", "cited_rag", "study_tutor", "class_scribe",
                "llm_relay", "uvicorn"):
    hiddenimports += collect_submodules(package)
    datas += collect_data_files(package)

a = Analysis(
    ["main.py"],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["torch", "resemblyzer", "librosa", "scipy", "matplotlib", "nvidia", "pytest", "neo.selftest"],
)
# The GPU libraries come from neo.setup. Bundled, they would add more than 1 GB for every PC.
a.binaries = [b for b in a.binaries if not b[0].lower().split("\\")[-1].startswith(("cublas", "cudnn", "nvrtc", "nvblas"))]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="NEO", console=False, upx=False, icon=["neo.ico"])
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="NEO")
