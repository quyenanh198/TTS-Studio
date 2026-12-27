"""Unit and API tests for YouTube share link voice sample extraction."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from app.services import asr, ffmpeg, procs, youtube


def test_parse_timestamp_formats():
    assert youtube.parse_timestamp(None) == 0.0
    assert youtube.parse_timestamp("") == 0.0
    assert youtube.parse_timestamp(45) == 45.0
    assert youtube.parse_timestamp("45.5") == 45.5
    assert youtube.parse_timestamp("1:30") == 90.0
    assert youtube.parse_timestamp("1:02:03") == 3723.0
    assert youtube.parse_timestamp("45s") == 45.0
    assert youtube.parse_timestamp("1m30s") == 90.0
    assert youtube.parse_timestamp("1h2m3s") == 3723.0
    with pytest.raises(ValueError):
        youtube.parse_timestamp("-5")
    with pytest.raises(ValueError):
        youtube.parse_timestamp("abc")
    with pytest.raises(ValueError):
        youtube.parse_timestamp("1:2:3:4")


def test_parse_youtube_url_valid_share_formats():
    r1 = youtube.parse_youtube_url("https://youtu.be/dQw4w9WgXcQ?si=abc123&t=45")
    assert r1 == {
        "video_id": "dQw4w9WgXcQ",
        "canonical_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "start_sec": 45.0,
    }
    r2 = youtube.parse_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=1m30s")
    assert r2["video_id"] == "dQw4w9WgXcQ" and r2["start_sec"] == 90.0
    r3 = youtube.parse_youtube_url("https://www.youtube.com/shorts/dQw4w9WgXcQ?feature=share")
    assert r3["video_id"] == "dQw4w9WgXcQ" and r3["start_sec"] == 0.0
    r4 = youtube.parse_youtube_url("https://m.youtube.com/live/dQw4w9WgXcQ?t=12")
    assert r4["video_id"] == "dQw4w9WgXcQ" and r4["start_sec"] == 12.0
    r5 = youtube.parse_youtube_url("https://music.youtube.com/watch?v=dQw4w9WgXcQ&start=30")
    assert r5["video_id"] == "dQw4w9WgXcQ" and r5["start_sec"] == 30.0
    r6 = youtube.parse_youtube_url("https://www.youtube.com/embed/dQw4w9WgXcQ")
    assert r6["video_id"] == "dQw4w9WgXcQ" and r6["start_sec"] == 0.0


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "not a url",
        "file:///etc/passwd",
        "ftp://youtube.com/watch?v=dQw4w9WgXcQ",
        "http://127.0.0.1:8000/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
        "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ",
        "https://www.youtube.com/watch?v=short",
        "https://youtu.be/bad!id!12345",
        "https://www.youtube.com/playlist?list=PL1234567890",
    ],
)
def test_parse_youtube_url_rejects_ssrf_and_invalid(bad_url: str):
    with pytest.raises(ValueError):
        youtube.parse_youtube_url(bad_url)


def test_get_clip_path_validation(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(youtube, "YOUTUBE_CACHE_DIR", tmp_path)
    good = tmp_path / "abcdef012345.wav"
    good.write_bytes(b"RIFF")
    assert youtube.get_clip_path("abcdef012345") == good.resolve()
    with pytest.raises(ValueError):
        youtube.get_clip_path("../secret")
    with pytest.raises(ValueError):
        youtube.get_clip_path("NOTHEX123456")
    with pytest.raises(FileNotFoundError):
        youtube.get_clip_path("111111111111")


@pytest.mark.skipif(not ffmpeg.is_available(), reason="ffmpeg not installed")
def test_extract_sample_runs_safe_ytdlp_and_produces_48k_wav(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(youtube, "YOUTUBE_CACHE_DIR", tmp_path)
    monkeypatch.setattr(youtube, "ytdlp_installed", lambda: True)
    captured: list[list[str]] = []

    def fake_streaming(cmd, on_line=None, should_cancel=None):
        captured.append(list(cmd))
        out_idx = cmd.index("--output") + 1
        out_tpl = Path(cmd[out_idx])
        work_dir = out_tpl.parent
        raw_wav = work_dir / "clip.wav"
        ffmpeg.run(["-f", "lavfi", "-i", "sine=frequency=220:duration=4.5", "-ac", "1", "-ar", "44100", str(raw_wav)])
        (work_dir / "clip.info.json").write_text(json.dumps({"title": "Demo Video"}), encoding="utf-8")
        return 0, ""

    monkeypatch.setattr(procs, "run_streaming", fake_streaming)
    monkeypatch.setattr(asr, "demucs_available", lambda: False)

    res = youtube.extract_sample(
        "https://youtu.be/dQw4w9WgXcQ?t=10",
        start_sec=10.0,
        duration_sec=4.0,
        separate_vocals=False,
    )
    assert len(captured) == 1
    cmd = captured[0]
    assert "--no-playlist" in cmd
    assert "--no-exec" in cmd
    assert "--download-sections" in cmd
    assert cmd[-2] == "--"
    assert cmd[-1] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    out_path = Path(res["path"])
    assert out_path.is_file()
    assert res["title"] == "Demo Video"
    assert res["video_id"] == "dQw4w9WgXcQ"
    assert 3.5 <= res["duration"] <= 4.2
    with wave.open(str(out_path), "rb") as w:
        assert w.getframerate() == 48000 and w.getnchannels() == 1
    # Work temp dir should be cleaned up
    assert not any(p.name.startswith(".work_") for p in tmp_path.iterdir())


def test_api_youtube_status_extract_and_profile(tmp_path: Path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.db import db
    from app.jobs import jobs
    from app.main import app
    from app.services import clone

    client = TestClient(app)

    rs = client.get("/api/clone/youtube/status")
    assert rs.status_code == 200
    for k in ("installed", "version", "ffmpeg", "demucs", "message"):
        assert k in rs.json()

    rsys = client.get("/api/system")
    assert rsys.status_code == 200
    assert "yt_dlp" in rsys.json()["modules"]

    # Reject non-YouTube URL & invalid duration
    assert client.post("/api/clone/youtube/extract", json={"url": "https://example.com/a"}).status_code == 422
    assert (
        client.post(
            "/api/clone/youtube/extract",
            json={"url": "https://youtu.be/dQw4w9WgXcQ", "duration": 99},
        ).status_code
        == 422
    )

    # Not installed -> 409
    monkeypatch.setattr(ffmpeg, "is_available", lambda: True)
    monkeypatch.setattr(youtube, "ytdlp_installed", lambda: False)
    assert (
        client.post(
            "/api/clone/youtube/extract",
            json={"url": "https://youtu.be/dQw4w9WgXcQ?t=45", "duration": 8},
        ).status_code
        == 409
    )

    # Installed -> submits youtube_extract job with start auto-filled from ?t=45
    monkeypatch.setattr(youtube, "ytdlp_installed", lambda: True)
    submitted: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        jobs,
        "submit",
        lambda kind, params, fn: (
            submitted.append((kind, params))
            or {"id": "jyt", "kind": kind, "status": "queued", "params": params}
        ),
    )
    rext = client.post(
        "/api/clone/youtube/extract",
        json={"url": "https://youtu.be/dQw4w9WgXcQ?t=45", "duration": 8},
    )
    assert rext.status_code == 200
    assert submitted[-1][0] == "youtube_extract"
    assert submitted[-1][1]["start"] == 45.0
    assert submitted[-1][1]["duration"] == 8.0

    # Profile creation validation & youtube_clip_id path
    monkeypatch.setattr(youtube, "YOUTUBE_CACHE_DIR", tmp_path)
    clip = tmp_path / "abcdef012345.wav"
    clip.write_bytes(b"RIFFfake")
    store: dict[str, dict] = {}
    monkeypatch.setattr(
        clone,
        "create_profile",
        lambda name, gender, language, dest, notes, base_voice: (
            store.__setitem__(
                "pyt",
                {
                    "id": "pyt",
                    "name": name,
                    "gender": gender,
                    "language": language,
                    "ref_path": str(tmp_path / "ref.wav"),
                    "engine": "seedvc",
                    "base_voice": base_voice,
                    "notes": notes,
                    "created_at": "2026-12-26T00:00:00",
                },
            )
            or store["pyt"]
        ),
    )
    monkeypatch.setattr(db, "update_profile", lambda pid, **kw: store[pid].update(kw))
    monkeypatch.setattr(db, "get_profile", lambda pid: store.get(pid))

    # Missing both file and youtube_clip_id -> 422
    assert client.post("/api/clone/profiles", data={"name": "NoSrc", "engine": "vieneu"}).status_code == 422
    # Bad clip ID -> 422
    assert (
        client.post(
            "/api/clone/profiles",
            data={"name": "Bad", "engine": "vieneu", "youtube_clip_id": "../x"},
        ).status_code
        == 422
    )
    # Valid clip ID -> 200 with engine="vieneu"
    ok = client.post(
        "/api/clone/profiles",
        data={"name": "YT Voice", "engine": "vieneu", "language": "vi", "youtube_clip_id": "abcdef012345"},
    )
    assert ok.status_code == 200
    assert ok.json()["engine"] == "vieneu"

