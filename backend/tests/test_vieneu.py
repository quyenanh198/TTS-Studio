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
    monkeypatch.setattr(vieneu_tts, "vieneu_installed", lambda: False)
    monkeypatch.setattr(vieneu_tts, "models_ready", lambda *a, **k: False)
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


def test_voices_includes_vieneu_catalog(monkeypatch):
    from app.services import voices

    monkeypatch.setattr(voices, "edge_voices", lambda force=False: [])
    assert voices.provider_of("vieneu:hai-dang") == "vieneu"
    cat = voices.all_voices()
    vn = [v for v in cat if v["provider"] == "vieneu"]
    assert len(vn) == 25
    assert voices.find_voice("vieneu:hai-dang")["name"] == "Hải Đăng"


def test_tts_engine_vieneu_plain_rate_and_batch(tmp_path: Path, monkeypatch):
    from app.jobs import JobContext
    from app.services import audio, ffmpeg, srt as srtlib, tts_engine

    called = {"batch": [], "silence_sr": [], "effects": [], "concat": 0}

    def fake_batch_preset(texts, voice_id, outs):
        called["batch"].append((list(texts), voice_id))
        for p in outs:
            p.write_bytes(b"wav")
        return outs

    def fake_silence(out, seconds, sr=24000):
        called["silence_sr"].append(sr)
        out.write_bytes(b"sil")
        return out

    def fake_concat(inputs, out, gap_ms=0):
        called["concat"] += 1
        out.write_bytes(b"cat")
        return out

    def fake_effects(src, out, **kw):
        called["effects"].append(kw)
        out.write_bytes(b"fx")
        return out

    monkeypatch.setattr(vieneu_tts, "resolve_backend", lambda *a, **k: "pytorch")
    monkeypatch.setattr(vieneu_tts, "synth_batch_preset", fake_batch_preset)
    monkeypatch.setattr(audio, "make_silence", fake_silence)
    monkeypatch.setattr(audio, "concat", fake_concat)
    monkeypatch.setattr(audio, "apply_effects", fake_effects)
    monkeypatch.setattr(audio, "duration", lambda p: 2.0)
    monkeypatch.setattr(ffmpeg, "probe_duration", lambda p: 1.5)

    ctx = JobContext(id="j1", kind="tts", params={}, _manager=SimpleNamespace(_update=lambda *a, **k: None))
    req = tts_engine.TtsRequest(
        title="Test",
        chapters=[tts_engine.ChapterIn(title="C1", text="Câu một.\n\nCâu hai.")],
        voice="vieneu:hai-dang",
        rate=1.25,
        expressive=True,
        expressive_level=0.7,
    )
    prog = tts_engine.Progress(ctx, 100)
    out = tts_engine.synth_chapter(ctx, req, req.chapters[0], tmp_path, 1, prog)

    assert len(called["batch"]) == 1
    assert called["batch"][0][1] == "vieneu:hai-dang"
    assert len(called["batch"][0][0]) == 2
    assert called["silence_sr"] and all(sr == 48000 for sr in called["silence_sr"])
    assert called["effects"] and called["effects"][0]["rate"] == 1.25
    # first cue started at 0.0 and ended at 1.5 raw -> scaled by 1/1.25 = 1.2
    assert abs(out.cues[0].end - 1.2) < 1e-3
    assert isinstance(out.cues[0], srtlib.Cue)


def test_tts_engine_vieneu_per_cue_and_clone_and_preview(tmp_path: Path, monkeypatch):
    from app.db import db
    from app.jobs import JobContext
    from app.services import audio, ffmpeg, srt as srtlib, tts_engine

    seen = {"clone": 0, "preset": 0, "silence_sr": [], "encoded": []}
    monkeypatch.setattr(vieneu_tts, "resolve_backend", lambda *a, **k: "onnx")
    monkeypatch.setattr(vieneu_tts, "synth_preset", lambda text, vid, out: (seen.__setitem__("preset", seen["preset"] + 1) or out.write_bytes(b"w") or out))
    monkeypatch.setattr(vieneu_tts, "synth_clone", lambda text, prof, out: (seen.__setitem__("clone", seen["clone"] + 1) or out.write_bytes(b"w") or out))
    monkeypatch.setattr(audio, "fit_to_duration", lambda src, out, target: (out.write_bytes(b"f"), 1.0))
    monkeypatch.setattr(audio, "make_silence", lambda out, sec, sr=24000: (seen["silence_sr"].append(sr) or out.write_bytes(b"s") or out))
    monkeypatch.setattr(audio, "concat", lambda inputs, out, gap_ms=0: (out.write_bytes(b"c") or out))
    monkeypatch.setattr(audio, "encode", lambda src, out, bitrate="128k": (seen["encoded"].append(out) or out.write_bytes(b"m") or out))
    monkeypatch.setattr(audio, "duration", lambda p: 3.0)
    monkeypatch.setattr(ffmpeg, "probe_duration", lambda p: 1.0)
    monkeypatch.setattr(db, "get_profile", lambda pid: {"id": pid, "engine": "vieneu", "ref_path": str(tmp_path / "ref.wav"), "gender": "female", "language": "vi"})

    ctx = JobContext(id="j2", kind="tts", params={}, _manager=SimpleNamespace(_update=lambda *a, **k: None))
    ch = tts_engine.ChapterIn(
        title="SRT",
        text="",
        cues=[srtlib.Cue(start=0.5, end=1.5, text="Xin chào", index=1), srtlib.Cue(start=2.0, end=3.0, text="Tạm biệt", index=2)],
    )
    req = tts_engine.TtsRequest(title="S", chapters=[ch], voice="clone:abc123", export_mode="per_cue")
    out = tts_engine.synth_chapter(ctx, req, ch, tmp_path, 1, tts_engine.Progress(ctx, 20))
    assert seen["clone"] == 2
    assert seen["silence_sr"] == [24000, 24000]  # matches fit_to_duration's 24 kHz wav output
    assert len(out.cues) == 2

    prev = tmp_path / "prev.mp3"
    tts_engine.preview("vieneu:hai-dang", "Xin chào", prev)
    assert seen["preset"] == 1 and prev.exists()


def test_api_vieneu_status_voices_synthesize_and_settings(monkeypatch):
    from fastapi.testclient import TestClient

    from app.jobs import jobs
    from app.main import app
    from app.services import voices

    client = TestClient(app)

    r = client.get("/api/clone/vieneu/status")
    assert r.status_code == 200
    body = r.json()
    for key in ("installed", "models_ready", "backend", "recommended_backend", "nvidia", "license", "message"):
        assert key in body

    monkeypatch.setattr(voices, "edge_voices", lambda force=False: [])
    rv = client.get("/api/voices")
    assert rv.status_code == 200
    assert sum(1 for v in rv.json() if v["provider"] == "vieneu") == 25

    monkeypatch.setattr(jobs, "submit", lambda kind, params, fn: {"id": "j-test", "kind": kind, "status": "queued", "params": params})
    rs = client.post("/api/tts/synthesize", json={
        "title": "Test",
        "voice": "vieneu:hai-dang",
        "chapters": [{"title": "C1", "text": "Xin chào."}],
    })
    assert rs.status_code == 200 and rs.json()["kind"] == "tts"

    prev_be = settings.get("vieneu_backend")
    prev_pr = settings.get("vieneu_precision")
    try:
        assert client.put("/api/settings", json={"vieneu_backend": "pytorch", "vieneu_precision": "int8"}).status_code == 200
        assert client.put("/api/settings", json={"vieneu_backend": "invalid"}).status_code == 422
        assert client.put("/api/settings", json={"vieneu_precision": "fp16"}).status_code == 422
    finally:
        settings.update({"vieneu_backend": prev_be, "vieneu_precision": prev_pr})


def test_api_vieneu_profile_create_and_preview(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import db
    from app.jobs import jobs
    from app.main import app
    from app.services import ffmpeg

    client = TestClient(app)
    store: dict[str, dict] = {}

    monkeypatch.setattr(ffmpeg, "is_available", lambda: True)
    monkeypatch.setattr(clone, "create_profile", lambda name, gender, language, dest, notes, base_voice: (
        store.__setitem__("pvn", {
            "id": "pvn", "name": name, "gender": gender, "language": language,
            "ref_path": str(tmp_path / "ref.wav"), "engine": "seedvc",
            "base_voice": base_voice, "notes": notes, "created_at": "2026-12-26T00:00:00",
        }) or store["pvn"]
    ))
    monkeypatch.setattr(db, "update_profile", lambda pid, **kw: store[pid].update(kw))
    monkeypatch.setattr(db, "get_profile", lambda pid: store.get(pid))

    bad = client.post("/api/clone/profiles", data={"name": "Bad", "engine": "bogus"}, files={"file": ("a.wav", b"RIFF", "audio/wav")})
    assert bad.status_code == 422

    ok = client.post("/api/clone/profiles", data={"name": "Giọng VN", "engine": "vieneu", "language": "vi"}, files={"file": ("a.wav", b"RIFF", "audio/wav")})
    assert ok.status_code == 200
    assert ok.json()["engine"] == "vieneu"

    # Not installed -> 409
    monkeypatch.setattr(vieneu_tts, "status", lambda: {"installed": False, "models_ready": False})
    r409 = client.post("/api/clone/profiles/pvn/preview", json={"lang": "en"})
    assert r409.status_code == 409

    # Installed & ready -> submits clone_preview job
    monkeypatch.setattr(vieneu_tts, "status", lambda: {"installed": True, "models_ready": True})
    monkeypatch.setattr(jobs, "submit", lambda kind, params, fn: {"id": "jp", "kind": kind, "status": "queued", "params": params})
    r200 = client.post("/api/clone/profiles/pvn/preview", json={"lang": "en"})
    assert r200.status_code == 200
    assert r200.json()["kind"] == "clone_preview"
    assert r200.json()["params"]["lang"] == "en"


