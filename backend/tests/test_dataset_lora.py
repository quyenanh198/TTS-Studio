"""Tests for Phase 4: Dataset Curation & LoRA Studio (CP-4.1 .. CP-4.4)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest
from app import config
from app.main import app
from app.services import dataset, lora_trainer, vieneu_tts, voices
from fastapi.testclient import TestClient


def _write_sine(path: Path, dur_sec: float = 3.2, sr: int = 48_000) -> Path:
    n = int(dur_sec * sr)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            v = int(12000 * math.sin(2 * math.pi * 300 * i / sr))
            frames += struct.pack("<h", v)
        wf.writeframes(bytes(frames))
    return path


def test_dataset_crud_metadata_and_path_traversal(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dataset, "DATASETS_DIR", tmp_path / "datasets")
    (tmp_path / "datasets").mkdir()

    # Path traversal blocked
    with pytest.raises(ValueError):
        dataset.dataset_dir("../evil")
    with pytest.raises(ValueError):
        dataset.clip_path("ds_valid01", "../escape.wav")
    with pytest.raises(ValueError):
        dataset.clip_path("ds_valid01", "sub/clip.wav")

    ds = dataset.create_dataset("Giọng Test")
    ds_id = ds["id"]
    src_wav = _write_sine(tmp_path / "sample.wav", dur_sec=3.5)

    # Add clip & update text
    dataset.add_clip_file(ds_id, src_wav, text="Xin chào | Việt Nam")
    info = dataset.get_dataset(ds_id)
    assert info["clip_count"] == 1
    fname = info["clips"][0]["file_name"]
    assert info["clips"][0]["included"] is True

    csv_text = (dataset.dataset_dir(ds_id) / "metadata.csv").read_text(encoding="utf-8")
    assert f"{fname}|Xin chào   Việt Nam" in csv_text

    # Toggle excluded -> removed from metadata.csv
    dataset.update_clip(ds_id, fname, included=False)
    assert (dataset.dataset_dir(ds_id) / "metadata.csv").read_text(encoding="utf-8").strip() == ""

    # Delete clip & dataset
    dataset.delete_clip(ds_id, fname)
    assert dataset.get_dataset(ds_id)["clip_count"] == 0
    dataset.delete_dataset(ds_id)
    assert dataset.list_datasets() == []


def test_merge_segments():
    segs = [
        (0.0, 1.5, "Xin chào"),
        (1.6, 3.8, "mình là An."),
        (6.0, 10.0, "Hôm nay trời đẹp."),
    ]
    merged = dataset._merge_segments(segs, min_sec=3.0, max_sec=15.0)
    assert len(merged) == 2
    assert merged[0][2] == "Xin chào mình là An."
    assert merged[1][2] == "Hôm nay trời đẹp."


def test_lora_metric_parser_and_vram_tiers():
    m = lora_trainer.parse_training_line("step=120/500 epoch=1.5 train_loss=1.234 eval_loss=0.987 acc_cb0=0.412 vram_gb=6.8")
    assert m == {
        "step": 120,
        "total_steps": 500,
        "epoch": 1.5,
        "train_loss": 1.234,
        "eval_loss": 0.987,
        "acc_cb0": 0.412,
        "vram_gb": 6.8,
    }
    assert lora_trainer.parse_training_line("plain log line") is None

    cpu = lora_trainer._recommend_for_vram(None, False)
    assert cpu["can_train_local"] is False
    assert cpu["tier"] == "cpu_only"

    low = lora_trainer._recommend_for_vram(8192, True)
    assert low["can_train_local"] is True
    assert low["recommended"]["rank"] == 16
    assert low["recommended"]["grad_checkpoint"] is True

    high = lora_trainer._recommend_for_vram(24576, True)
    assert high["recommended"]["rank"] == 32
    assert high["recommended"]["target_modules"] == "all"


def test_custom_model_registry_and_onnx_guard(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(lora_trainer, "CUSTOM_MODELS_DIR", tmp_path / "custom")
    (tmp_path / "custom").mkdir()

    with pytest.raises(ValueError):
        lora_trainer.custom_model_dir("../bad")

    m = lora_trainer.register_custom_model(
        "voice_alpha",
        "Giọng Alpha LoRA",
        dataset_id="ds_001",
        metrics={"eval_loss": 0.85, "acc_cb0": 0.52},
    )
    assert m["voice_id"] == "vieneu_custom:voice_alpha"
    assert m["backend_requirement"] == "pytorch_gpu_only"
    assert len(lora_trainer.list_custom_models()) == 1
    assert voices.provider_of("vieneu_custom:voice_alpha") == "vieneu"

    # Guard against running merged LoRA model on ONNX CPU
    monkeypatch.setattr(vieneu_tts, "resolve_backend", lambda: "onnx")
    with pytest.raises(RuntimeError, match="PyTorch/GPU"):
        vieneu_tts.ensure_custom_backend_supported("vieneu_custom:voice_alpha")

    lora_trainer.delete_custom_model("voice_alpha")
    assert lora_trainer.list_custom_models() == []


def test_datasets_and_lora_api_offline_guard(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dataset, "DATASETS_DIR", tmp_path / "datasets")
    monkeypatch.setattr(lora_trainer, "CUSTOM_MODELS_DIR", tmp_path / "custom")
    (tmp_path / "datasets").mkdir()
    (tmp_path / "custom").mkdir()

    client = TestClient(app)
    r = client.post("/api/datasets", json={"name": "API Dataset"})
    assert r.status_code == 200
    ds_id = r.json()["id"]
    assert len(client.get("/api/datasets").json()) == 1
    assert client.get(f"/api/datasets/{ds_id}").status_code == 200
    assert client.delete(f"/api/datasets/{ds_id}").status_code == 200

    assert client.get("/api/lora/preflight").status_code == 200
    assert client.get("/api/lora/models").status_code == 200

    # Offline-only blocks LoRA pip install
    orig = config.settings.get("offline_only", False)
    try:
        config.settings.update({"offline_only": True})
        assert client.post("/api/lora/install").status_code == 403
    finally:
        config.settings.update({"offline_only": orig})
