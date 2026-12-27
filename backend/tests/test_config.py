"""Unit tests for the config Settings validator (asr_device/vc_device whitelist)."""

import pytest

from app.config import Settings


def test_device_whitelist_accepts_mps(tmp_path):
    """asr_device/vc_device validator (Settings.update) accepts 'mps' (Apple GPU) alongside auto/cuda/cpu."""
    s = Settings(path=tmp_path / "settings.json")
    for key in ("asr_device", "vc_device"):
        result = s.update({key: "mps"})
        assert result[key] == "mps"


def test_device_whitelist_rejects_unknown(tmp_path):
    s = Settings(path=tmp_path / "settings.json")
    with pytest.raises(ValueError):
        s.update({"vc_device": "rocm"})


def test_vieneu_settings_defaults_and_validation(tmp_path):
    s = Settings(path=tmp_path / "settings.json")
    assert s.get("vieneu_backend") == "auto"
    assert s.get("vieneu_precision") == "fp32"
    for val in ("auto", "onnx", "pytorch"):
        assert s.update({"vieneu_backend": val})["vieneu_backend"] == val
    for val in ("fp32", "int8"):
        assert s.update({"vieneu_precision": val})["vieneu_precision"] == val
    with pytest.raises(ValueError):
        s.update({"vieneu_backend": "metal"})
    with pytest.raises(ValueError):
        s.update({"vieneu_precision": "fp16"})

