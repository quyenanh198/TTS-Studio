"""Tests for Phase 2: Voice & G2P Lab (CP-2.1 .. CP-2.4)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest
from app.main import app
from app.services import lab, vieneu_tts
from fastapi.testclient import TestClient


def _make_sine_wav(path: Path, sr: int = 48_000, duration: float = 0.2, freq: float = 440.0) -> Path:
    n = int(sr * duration)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            val = int(16000 * math.sin(2 * math.pi * freq * i / sr))
            frames += struct.pack("<h", val)
        wf.writeframes(bytes(frames))
    return path


def test_pronunciation_dict_roundtrip_and_validation(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(lab, "LAB_DATA_DIR", tmp_path)
    monkeypatch.setattr(lab, "PRONUNCIATION_DICT_PATH", tmp_path / "pronunciation_dict.json")

    client = TestClient(app)
    r = client.get("/api/lab/pronunciation-dict")
    assert r.status_code == 200
    assert r.json() == {"text_overrides": {}, "phoneme_dict": {}}

    payload = {
        "text_overrides": {"BTC": "ban tổ chức"},
        "phoneme_dict": {"GPU": "dʒˈiː pˈiː jˈuː"},
    }
    r = client.put("/api/lab/pronunciation-dict", json=payload)
    assert r.status_code == 200
    assert r.json() == payload
    assert lab.load_pronunciation_dict() == payload

    # Empty key / value rejected
    r = client.put("/api/lab/pronunciation-dict", json={"text_overrides": {"": "x"}, "phoneme_dict": {}})
    assert r.status_code == 422

    # Key too long rejected
    r = client.put("/api/lab/pronunciation-dict", json={"text_overrides": {"a" * 130: "x"}, "phoneme_dict": {}})
    assert r.status_code == 422


def test_g2p_inspector_with_sea_g2p(tmp_path: Path, monkeypatch):
    pytest.importorskip("sea_g2p")
    monkeypatch.setattr(lab, "LAB_DATA_DIR", tmp_path)
    monkeypatch.setattr(lab, "PRONUNCIATION_DICT_PATH", tmp_path / "pronunciation_dict.json")

    client = TestClient(app)
    r = client.post(
        "/api/lab/g2p",
        json={
            "text": "Xin chào BTC và UBND.",
            "text_overrides": {"BTC": "ban tổ chức"},
            "phoneme_dict": {},
            "math_mode": False,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "ban tổ chức" in body["normalized_text"]
    assert body["phonemes"]
    assert any(t["word"] == "BTC" and t["overridden"] for t in body["tokens"])
    assert any(t["word"] == "UBND" and t["warning"] for t in body["tokens"])
    assert any("UBND" in w for w in body["warnings"])

    # math_mode=True handles equations cleanly
    r_math = client.post("/api/lab/g2p", json={"text": "2 + 2 = 4", "math_mode": True})
    assert r_math.status_code == 200
    assert r_math.json()["phonemes"]


def test_compute_waveform_peaks_and_prune_cache(tmp_path: Path):
    wav = _make_sine_wav(tmp_path / "tone.wav")
    peaks = lab.compute_waveform_peaks(wav, num_bars=64)
    assert len(peaks) == 64
    assert all(0.0 <= p <= 1.0 for p in peaks)
    assert max(peaks) == 1.0

    cache = tmp_path / "cache"
    cache.mkdir()
    for i in range(5):
        f = cache / f"clip_{i}.wav"
        f.write_bytes(b"x")
    removed = lab.prune_lab_cache(max_clips=2, cache_dir=cache)
    assert removed == 3
    assert len(list(cache.glob("*.wav"))) == 2


def test_lab_synth_validation_and_mocked_run(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(lab, "LAB_AUDIO_DIR", tmp_path)
    monkeypatch.setattr(lab, "LAB_DATA_DIR", tmp_path)
    monkeypatch.setattr(lab, "PRONUNCIATION_DICT_PATH", tmp_path / "pronunciation_dict.json")

    client = TestClient(app)

    # Out-of-range parameters -> 422
    r = client.post("/api/lab/synth", json={"text": "hi", "temperature": 2.5})
    assert r.status_code == 422
    r = client.post("/api/lab/synth", json={"text": "hi", "top_k": 0})
    assert r.status_code == 422
    r = client.post("/api/lab/synth", json={"text": "hi", "repetition_penalty": 0.5})
    assert r.status_code == 422

    # Mocked VieNeu synth_lab
    def fake_synth(text: str, out: Path, **kwargs):
        _make_sine_wav(out, sr=48_000, duration=0.1)
        return {
            "path": str(out),
            "sample_rate": 48_000,
            "duration_sec": 0.1,
            "elapsed_ms": 50,
            "rtf": 0.5,
            "backend_used": "onnx",
            "seed_used": kwargs.get("seed") or 123,
        }

    monkeypatch.setattr(vieneu_tts, "synth_lab", fake_synth)
    r = client.post(
        "/api/lab/synth",
        json={
            "text": "Xin chào Lab",
            "voice_id": "vieneu:ngoc-huyen",
            "temperature": 0.6,
            "top_k": 20,
            "top_p": 0.9,
            "repetition_penalty": 1.25,
            "seed": 42,
            "denoise": False,
            "use_ref_codes": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["seed_used"] == 42
    assert body["rtf"] == 0.5
    assert body["backend_used"] == "onnx"
    assert len(body["peaks"]) == 240
    assert body["audio_url"].startswith("/api/system/file?path=")
