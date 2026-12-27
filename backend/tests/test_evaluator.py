"""Tests for Phase 3: Clone Benchmark Studio & Auto-Eval (CP-3.1 .. CP-3.4)."""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

from app.db import Database
from app.main import app
from app.services import evaluator
from fastapi.testclient import TestClient


def _write_wav(path: Path, samples: list[float], sr: int = 16_000) -> Path:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        pcm = bytearray()
        for s in samples:
            v = max(-1.0, min(1.0, s))
            pcm += struct.pack("<h", int(v * 32767))
        wf.writeframes(bytes(pcm))
    return path


def test_wer_and_cer_normalization():
    assert evaluator.compute_wer_cer("Xin chào, [cười] Việt Nam!", "xin chào việt nam") == (0.0, 0.0)
    wer, cer = evaluator.compute_wer_cer("một hai ba bốn", "một hai năm bốn")
    assert wer == 0.25
    assert 0.0 < cer < 1.0


def test_cosine_similarity_properties():
    assert evaluator.cosine_similarity([1.0, 0.0, 2.0], [2.0, 0.0, 4.0]) == 1.0
    assert evaluator.cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0
    assert evaluator.cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == -1.0


def test_analyze_wav_signal_clean_vs_clipped(tmp_path: Path):
    sr = 16_000
    sine = [0.5 * math.sin(2 * math.pi * 440 * i / sr) for i in range(sr // 10)]
    clean = _write_wav(tmp_path / "clean.wav", sine, sr=sr)
    sig_clean = evaluator.analyze_wav_signal(clean)
    assert sig_clean["clipping_ratio"] == 0.0
    assert abs(sig_clean["duration_sec"] - 0.1) < 0.01

    clipped = _write_wav(tmp_path / "clip.wav", [1.0 if i % 2 == 0 else -1.0 for i in range(1000)], sr=sr)
    sig_clip = evaluator.analyze_wav_signal(clipped)
    assert sig_clip["clipping_ratio"] > 0.5


def test_experiments_sqlite_crud_and_cascade(tmp_path: Path):
    d = Database(tmp_path / "test.sqlite3")
    exp = d.create_experiment("exp_test01", "Demo", ["Câu 1", "Câu 2"], "notes")
    assert exp["id"] == "exp_test01"

    d.insert_experiment_run({
        "id": "run_001",
        "experiment_id": "exp_test01",
        "sentence_idx": 0,
        "sentence_text": "Câu 1",
        "engine": "vieneu",
        "voice_ref_id": "vieneu:ngoc-huyen",
        "config_label": "Ngọc Huyền",
        "params": {"temperature": 0.7},
    })
    d.update_experiment_run("run_001", cosine_sim=0.88, wer=0.05, rtf=0.42, status="done")
    assert d.set_run_mos("exp_test01", "run_001", 5) is True

    fetched = d.get_experiment("exp_test01")
    assert fetched is not None
    assert len(fetched["runs"]) == 1
    assert fetched["runs"][0]["mos_score"] == 5
    assert fetched["runs"][0]["cosine_sim"] == 0.88

    # Cascade delete cleans runs
    d.delete_experiment("exp_test01")
    assert d.get_experiment("exp_test01") is None
    rows = d._conn.execute("SELECT COUNT(*) FROM experiment_runs WHERE experiment_id='exp_test01'").fetchone()
    assert rows[0] == 0


def test_benchmark_api_end_to_end(tmp_path: Path, monkeypatch):
    from app import db as db_mod
    from app.jobs import jobs

    test_db = Database(tmp_path / "api.sqlite3")
    monkeypatch.setattr(db_mod, "db", test_db)
    monkeypatch.setattr(evaluator, "db", test_db)
    monkeypatch.setattr(evaluator, "EXPERIMENTS_DIR", tmp_path / "exps")
    (tmp_path / "exps").mkdir()

    def fake_synth_one(engine, voice_ref_id, text, out_wav: Path, params):
        _write_wav(out_wav, [0.3 * math.sin(2 * math.pi * 220 * i / 16000) for i in range(1600)], sr=16000)
        return 0.4, None

    monkeypatch.setattr(evaluator, "_synth_one", fake_synth_one)
    monkeypatch.setattr(evaluator, "transcribe_for_wer", lambda wav_path: "xin chào việt nam")
    monkeypatch.setattr(jobs, "submit", lambda kind, params, fn: {"id": "j1", "kind": kind, "status": "queued", "params": params})

    client = TestClient(app)
    r_def = client.get("/api/lab/benchmark/defaults")
    assert r_def.status_code == 200
    assert len(r_def.json()["sentences"]) >= 6

    r = client.post(
        "/api/lab/experiments",
        json={
            "name": "So sánh T",
            "sentences": ["Xin chào Việt Nam"],
            "configs": [
                {"label": "T=0.6", "engine": "vieneu", "voice_ref_id": "vieneu:ngoc-huyen", "params": {"temperature": 0.6}},
            ],
            "compute_wer": True,
            "compute_sim": False,
        },
    )
    assert r.status_code == 200
    exp_id = r.json()["experiment"]["id"]
    exp = test_db.get_experiment(exp_id)
    assert exp is not None

    from types import SimpleNamespace

    dummy_ctx = SimpleNamespace(cancelled=False, progress=lambda *a, **kw: None)
    res = evaluator.run_benchmark_job(dummy_ctx, exp_id, exp["runs"], compute_wer=True, compute_sim=False)
    assert res["completed"] == 1
    assert res["failed"] == 0

    run_id = exp["runs"][0]["id"]
    r_mos = client.patch(f"/api/lab/experiments/{exp_id}/runs/{run_id}/mos", json={"mos_score": 4})
    assert r_mos.status_code == 200

    r_get = client.get(f"/api/lab/experiments/{exp_id}")
    assert r_get.status_code == 200
    summary = r_get.json()["summary"][0]
    assert summary["avg_wer"] == 0.0
    assert summary["avg_mos"] == 4.0

    r_csv = client.get(f"/api/lab/experiments/{exp_id}/export?format=csv")
    assert r_csv.status_code == 200
    assert r_csv.content.startswith(b"\xef\xbb\xbf")
    assert "T=0.6" in r_csv.content.decode("utf-8-sig")

    r_json = client.get(f"/api/lab/experiments/{exp_id}/export?format=json")
    assert r_json.status_code == 200
    assert r_json.json()["id"] == exp_id

    r_del = client.delete(f"/api/lab/experiments/{exp_id}")
    assert r_del.status_code == 200
    assert client.get(f"/api/lab/experiments/{exp_id}").status_code == 404
