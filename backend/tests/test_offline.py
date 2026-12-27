"""Tests for Phase 1: Offline-first Core (CP-1.1 .. CP-1.3)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from app import config
from app.main import app
from app.services import providers, voices, youtube
from fastapi.testclient import TestClient


@pytest.fixture
def offline_env(monkeypatch):
    """Enable offline_only safely and restore previous setting + env afterwards."""
    orig = config.settings.get("offline_only", False)
    orig_voice = config.settings.get("default_voice", "vi-VN-HoaiMyNeural")
    orig_hf = os.environ.get("HF_HUB_OFFLINE")
    config.settings.update({"offline_only": True})
    try:
        yield
    finally:
        config.settings.update({"offline_only": orig, "default_voice": orig_voice})
        if orig_hf is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = orig_hf


def test_offline_setting_syncs_hf_env(offline_env):
    assert config.is_offline_only() is True
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    config.settings.update({"offline_only": False})
    assert config.is_offline_only() is False
    assert "HF_HUB_OFFLINE" not in os.environ


def test_voices_offline_never_calls_edge(offline_env, monkeypatch):
    async def boom():
        raise AssertionError("network call forbidden in offline_only mode")

    monkeypatch.setattr(voices, "_fetch_edge", boom)
    assert voices.edge_voices(force=True) == []
    vs = voices.all_voices(force=True)
    assert len(vs) == 25
    assert all(v["provider"] == "vieneu" for v in vs)

    client = TestClient(app)
    r = client.get("/api/voices?refresh=true")
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 25
    assert all(v["provider"] == "vieneu" for v in data)


def test_providers_blocked_offline(offline_env, tmp_path: Path):
    with pytest.raises(providers.ProviderError, match="Offline-only"):
        providers.synth_edge("xin chào", "vi-VN-HoaiMyNeural", tmp_path / "a.mp3")
    with pytest.raises(providers.ProviderError, match="Offline-only"):
        providers.synth_tiktok("xin chào", "BV074_streaming", tmp_path / "b.mp3", "dummy")
    with pytest.raises(RuntimeError, match="Offline-only"):
        youtube.install()
    with pytest.raises(RuntimeError, match="Offline-only"):
        youtube.extract_sample("https://youtu.be/dQw4w9WgXcQ")


def test_api_online_endpoints_return_403_offline(offline_env, monkeypatch):
    client = TestClient(app)

    # Preview Edge / TikTok
    for vid in ("vi-VN-HoaiMyNeural", "BV074_streaming"):
        r = client.post("/api/voices/preview", json={"voice": vid, "text": "test"})
        assert r.status_code == 403
        assert "Offline-only" in r.json()["detail"]

    # Synthesize Edge / TikTok
    for vid in ("vi-VN-HoaiMyNeural", "BV074_streaming"):
        r = client.post(
            "/api/tts/synthesize",
            json={"title": "t", "chapters": [{"title": "c1", "text": "Xin chào"}], "voice": vid},
        )
        assert r.status_code == 403
        assert "Offline-only" in r.json()["detail"]

    # Installers & YouTube extract
    for path in (
        "/api/clone/install",
        "/api/clone/f5/install",
        "/api/clone/vieneu/install",
        "/api/clone/youtube/install",
        "/api/transcript/gpu/install",
    ):
        r = client.post(path)
        assert r.status_code == 403, f"{path} returned {r.status_code}"

    r = client.post(
        "/api/clone/youtube/extract",
        json={"url": "https://youtu.be/dQw4w9WgXcQ", "start": 0, "duration": 8},
    )
    assert r.status_code == 403

    # Whisper model download blocked when not downloaded
    from app.services import asr

    monkeypatch.setattr(asr, "is_downloaded", lambda name: False)
    r = client.post("/api/transcript/models/download", json={"name": "tiny"})
    assert r.status_code == 403


def test_put_settings_offline_fallbacks_default_voice(offline_env):
    client = TestClient(app)
    r = client.put(
        "/api/settings",
        json={"offline_only": True, "default_voice": "vi-VN-HoaiMyNeural"},
    )
    assert r.status_code == 200
    assert r.json()["default_voice"] == "vieneu:ngoc-huyen"


def test_seedvc_blocked_offline(offline_env, monkeypatch):
    from app.db import db

    monkeypatch.setattr(
        db,
        "get_profile",
        lambda pid: {"id": pid, "name": "Test SeedVC", "engine": "seedvc", "ref_path": "/tmp/x.wav"},
    )
    client = TestClient(app)
    r = client.post(
        "/api/tts/synthesize",
        json={
            "title": "t",
            "chapters": [{"title": "c1", "text": "Xin chào"}],
            "voice": "clone:abc123",
        },
    )
    assert r.status_code == 403
    assert "Seed-VC" in r.json()["detail"]


def test_system_info_exposes_offline_and_local_models(offline_env):
    client = TestClient(app)
    r = client.get("/api/system")
    assert r.status_code == 200
    body = r.json()
    assert body["offline_only"] is True
    assert "local_models" in body
    for key in ("vieneu", "whisper", "f5", "seedvc", "ffmpeg"):
        assert key in body["local_models"]
        assert {"label", "ready", "size_mb"}.issubset(body["local_models"][key].keys())
