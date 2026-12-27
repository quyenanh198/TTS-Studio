"""Unit tests for VieNeu-TTS v3 Turbo service (no model download needed)."""

from __future__ import annotations

import re
import wave
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.config import settings
from app.services import clone, procs, vieneu_tts


def test_preset_catalog_integrity():
    voices = vieneu_tts.preset_voices()
    assert len(voices) == 25
    ids = [v["id"] for v in voices]
    assert len(set(ids)) == 25
    for v in voices:
        assert re.fullmatch(r"vieneu:[a-z0-9\-]+", v["id"])
        assert re.fullmatch(r"^[A-Za-z0-9_:\-]+$", v["id"])
        assert v["provider"] == "vieneu"
        assert v["lang"] == "vi"
        assert v["locale"] == "vi-VN"
        assert v["gender"] in ("male", "female")
        assert v["description"]
    assert sum(1 for v in voices if v["hot"]) == 10
    assert vieneu_tts.resolve_preset_name("vieneu:hai-dang") == "Hải Đăng"
    with pytest.raises(ValueError):
        vieneu_tts.resolve_preset_name("vieneu:khong-ton-tai")


def test_backend_selection_nvidia_and_overrides(monkeypatch):
    # Case 1: NVIDIA driver >= 11.8 present, CUDA torch NOT installed yet
    monkeypatch.setattr(clone, "nvidia_driver_cuda", lambda: 12.6)
    monkeypatch.setattr(clone, "torch_info", lambda: {"installed": False, "version": None, "cuda": False, "device_name": None, "mps": False})
    monkeypatch.setattr(procs, "run_hidden", lambda *a, **k: SimpleNamespace(stdout="RTX 3060\n"))
    monkeypatch.setattr(vieneu_tts, "pytorch_deps_installed", lambda: False)
    settings.update({"vieneu_backend": "auto"})

    info = vieneu_tts.nvidia_info()
    assert info["present"] is True and info["cuda_supported"] is True and info["cuda_driver"] == 12.6
    assert vieneu_tts.recommended_backend("auto") == "pytorch"
    assert vieneu_tts.resolve_backend("auto") == "onnx"
    st = vieneu_tts.status()
    assert st["recommended_backend"] == "pytorch"
    assert st["backend"] == "onnx"
    assert "RTX 3060" in st["message"]
    assert "PyTorch CUDA" in st["message"]

    # Case 2: NVIDIA driver + CUDA torch + pytorch deps installed
    monkeypatch.setattr(clone, "torch_info", lambda: {"installed": True, "version": "2.8.0+cu128", "cuda": True, "device_name": "RTX 3060", "mps": False})
    monkeypatch.setattr(vieneu_tts, "pytorch_deps_installed", lambda: True)
    assert vieneu_tts.recommended_backend("auto") == "pytorch"
    assert vieneu_tts.resolve_backend("auto") == "pytorch"

    # Case 3: Explicit onnx override beats NVIDIA GPU
    assert vieneu_tts.recommended_backend("onnx") == "onnx"
    assert vieneu_tts.resolve_backend("onnx") == "onnx"

    # Case 4: Explicit pytorch override
    assert vieneu_tts.recommended_backend("pytorch") == "pytorch"
    assert vieneu_tts.resolve_backend("pytorch") == "pytorch"

    # Case 5: No NVIDIA driver -> both auto pick onnx
    monkeypatch.setattr(clone, "nvidia_driver_cuda", lambda: None)
    monkeypatch.setattr(clone, "torch_info", lambda: {"installed": False, "version": None, "cuda": False, "device_name": None, "mps": False})
    monkeypatch.setattr(procs, "run_hidden", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("no nvidia-smi")))
    monkeypatch.setattr(vieneu_tts, "pytorch_deps_installed", lambda: False)
    assert vieneu_tts.nvidia_info()["present"] is False
    assert vieneu_tts.recommended_backend("auto") == "onnx"
    assert vieneu_tts.resolve_backend("auto") == "onnx"


def test_install_skips_gradio_and_picks_pytorch_only_on_nvidia(monkeypatch):
    calls: list[list[str]] = []
    downloaded: list[str] = []

    monkeypatch.setattr(procs, "run_hidden", lambda *a, **k: SimpleNamespace(stdout=""))
    monkeypatch.setattr(clone, "_pip", lambda args, *a, **k: calls.append(list(args)))
    monkeypatch.setattr(clone, "_torch_index", lambda: "https://download.pytorch.org/whl/cu126")
    monkeypatch.setattr(vieneu_tts, "download", lambda backend=None, precision=None, progress=None: downloaded.append(backend))
    settings.update({"vieneu_backend": "auto", "vieneu_precision": "fp32"})

    # NVIDIA machine -> installs CUDA torch + transformers/safetensors + core deps + vieneu --no-deps (NO gradio)
    monkeypatch.setattr(vieneu_tts, "nvidia_info", lambda: {"present": True, "cuda_driver": 12.6, "name": "RTX 3060", "cuda_supported": True})
    monkeypatch.setattr(clone, "torch_info", lambda: {"installed": False, "version": None, "cuda": False, "device_name": None, "mps": False})
    monkeypatch.setattr(vieneu_tts, "pytorch_deps_installed", lambda: False)
    monkeypatch.setattr(vieneu_tts, "vieneu_installed", lambda: False)

    vieneu_tts.install()
    flat = [item for c in calls for item in c]
    assert "gradio" not in " ".join(flat).lower()
    assert "torch" in flat and "transformers" in flat and "safetensors" in flat
    assert "--no-deps" in flat and any(x.startswith("vieneu") for x in flat)
    assert downloaded == ["pytorch"]

    # CPU/macOS machine -> skips torch & transformers, NO gradio
    calls.clear()
    downloaded.clear()
    monkeypatch.setattr(vieneu_tts, "nvidia_info", lambda: {"present": False, "cuda_driver": None, "name": None, "cuda_supported": False})
    vieneu_tts.install()
    flat = [item for c in calls for item in c]
    assert "gradio" not in " ".join(flat).lower()
    assert "torch" not in flat and "transformers" not in flat
    assert "--no-deps" in flat and any(x.startswith("vieneu") for x in flat)
    assert downloaded == ["onnx"]


def test_prepare_profile_ref_caches_npz_without_pickle(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(vieneu_tts, "PROFILES_DIR", tmp_path)
    ref_wav = tmp_path / "p1" / "ref.wav"
    ref_wav.parent.mkdir(parents=True)
    ref_wav.write_bytes(b"RIFFfake")

    encode_calls = {"n": 0}

    class FakeModel:
        backend = "onnx"

        def encode_reference(self, path, denoise=True):
            encode_calls["n"] += 1
            assert denoise is True
            return np.ones((192,), dtype=np.float32) * 0.5, np.arange(32, dtype=np.int64).reshape(2, 16)

    monkeypatch.setattr(vieneu_tts, "_get", lambda *a, **k: FakeModel())

    first = vieneu_tts.prepare_profile_ref("p1", ref_wav)
    second = vieneu_tts.prepare_profile_ref("p1", ref_wav)
    assert encode_calls["n"] == 1
    assert np.allclose(first["speaker_emb"], second["speaker_emb"])
    assert np.array_equal(first["codes"], second["codes"])

    cache_file = tmp_path / "p1" / "vieneu_ref.npz"
    assert cache_file.exists()
    with np.load(cache_file, allow_pickle=False) as z:
        assert "speaker_emb" in z and "codes" in z


def test_synth_preset_clone_and_batch_writes_48k_wav(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(vieneu_tts, "PROFILES_DIR", tmp_path)
    ref_wav = tmp_path / "p2" / "ref.wav"
    ref_wav.parent.mkdir(parents=True)
    ref_wav.write_bytes(b"RIFFfake")

    calls: list[tuple] = []

    class FakeModel:
        def __init__(self, backend: str):
            self.backend = backend

        def encode_reference(self, path, denoise=True):
            return np.zeros((192,), dtype=np.float32), np.zeros((2, 16), dtype=np.int64)

        def infer(self, text, voice=None, **kw):
            calls.append(("infer", text, voice))
            return np.zeros((4800,), dtype=np.float32)

        def infer_batch(self, texts, voice=None, **kw):
            calls.append(("infer_batch", list(texts), voice))
            return [np.zeros((4800,), dtype=np.float32) for _ in texts]

    # ONNX: sequential infer
    monkeypatch.setattr(vieneu_tts, "_get", lambda *a, **k: FakeModel("onnx"))
    out1 = tmp_path / "single.wav"
    vieneu_tts.synth_preset("Xin chào.", "vieneu:hai-dang", out1)
    assert out1.exists()
    with wave.open(str(out1), "rb") as w:
        assert w.getframerate() == 48000 and w.getnchannels() == 1 and w.getnframes() == 4800
    assert calls[-1][0] == "infer" and calls[-1][2] == "Hải Đăng"

    out_clone = tmp_path / "clone.wav"
    vieneu_tts.synth_clone("Chào bạn.", {"id": "p2", "ref_path": str(ref_wav)}, out_clone)
    assert out_clone.exists()
    assert calls[-1][0] == "infer" and isinstance(calls[-1][2], dict)

    outs = [tmp_path / "o1.wav", tmp_path / "o2.wav"]
    vieneu_tts.synth_batch_preset(["Câu 1.", "Câu 2."], "vieneu:truc-ly", outs)
    assert sum(1 for c in calls if c[0] == "infer" and c[2] == "Trúc Ly") == 2

    # PyTorch: uses infer_batch once
    calls.clear()
    monkeypatch.setattr(vieneu_tts, "_get", lambda *a, **k: FakeModel("pytorch"))
    vieneu_tts.synth_batch_preset(["Câu 1.", "Câu 2."], "vieneu:truc-ly", outs)
    assert len(calls) == 1 and calls[0][0] == "infer_batch" and calls[0][2] == "Trúc Ly"


def test_get_pytorch_missing_cuda_or_deps_raises_clear_error(monkeypatch):
    vieneu_tts.reset_model()
    monkeypatch.setattr(clone, "torch_info", lambda: {"installed": False, "version": None, "cuda": False, "device_name": None, "mps": False})
    monkeypatch.setattr(vieneu_tts, "pytorch_deps_installed", lambda: False)
    with pytest.raises(RuntimeError, match="PyTorch"):
        vieneu_tts._get(backend="pytorch")
