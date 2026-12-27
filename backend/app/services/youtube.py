"""YouTube share link parser and bounded audio sample extractor for voice cloning.

Security notes:
- Only `http`/`https` URLs pointing to allowlisted YouTube hosts without credentials or custom
  ports are accepted; the video ID is validated against `^[A-Za-z0-9_-]{11}$` and canonicalized
  to `https://www.youtube.com/watch?v=<id>` before invoking `yt-dlp`.
- `yt-dlp` is installed on demand and always invoked with `--no-playlist`, `--no-exec`, and `--`
  before the canonical URL.
- Cached clip IDs are validated as 12-character lowercase hex strings confined to
  `YOUTUBE_CACHE_DIR`.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse

from ..config import CACHE_DIR
from . import asr, ffmpeg, procs

log = logging.getLogger(__name__)

YOUTUBE_CACHE_DIR = CACHE_DIR / "youtube_samples"
YOUTUBE_CACHE_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
        "music.youtube.com",
    }
)
MIN_DURATION = 3.0
MAX_DURATION = 30.0
MAX_CACHED_CLIPS = 20

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_CLIP_ID_RE = re.compile(r"^[a-f0-9]{12}$")
_HMS_SUFFIX_RE = re.compile(r"^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?$", re.IGNORECASE)


def parse_timestamp(value: str | int | float | None) -> float:
    """Parse seconds, `mm:ss`, `hh:mm:ss`, or YouTube `1h2m3s` format into non-negative seconds."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        secs = float(value)
        if secs < 0:
            raise ValueError("Mốc thời gian không được âm")
        return secs
    s = str(value).strip()
    if not s:
        return 0.0
    if ":" in s:
        parts = s.split(":")
        if len(parts) not in (2, 3):
            raise ValueError(f"Mốc thời gian không hợp lệ: {s}")
        try:
            nums = [float(p) for p in parts]
        except ValueError as exc:
            raise ValueError(f"Mốc thời gian không hợp lệ: {s}") from exc
        if any(n < 0 for n in nums):
            raise ValueError("Mốc thời gian không được âm")
        if len(nums) == 2:
            return nums[0] * 60.0 + nums[1]
        return nums[0] * 3600.0 + nums[1] * 60.0 + nums[2]
    try:
        secs = float(s)
        if secs < 0:
            raise ValueError("Mốc thời gian không được âm")
        return secs
    except ValueError:
        pass
    m = _HMS_SUFFIX_RE.fullmatch(s)
    if not m or not any(m.groups()):
        raise ValueError(f"Mốc thời gian không hợp lệ: {s}")
    h = float(m.group(1) or 0)
    mi = float(m.group(2) or 0)
    sec = float(m.group(3) or 0)
    return h * 3600.0 + mi * 60.0 + sec


def parse_youtube_url(raw_url: str) -> dict[str, Any]:
    """Validate a YouTube share URL and return its canonical watch URL + optional start time."""
    raw = (raw_url or "").strip()
    if not raw:
        raise ValueError("Vui lòng dán link YouTube")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("Chỉ hỗ trợ đường dẫn http/https từ YouTube")
    if parsed.username or parsed.password or parsed.port is not None:
        raise ValueError("Link YouTube không hợp lệ")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ValueError("Chỉ hỗ trợ link từ YouTube (youtube.com, youtu.be, music.youtube.com)")

    qs = parse_qs(parsed.query)
    path_parts = [p for p in parsed.path.split("/") if p]
    vid: str | None = None

    if host == "youtu.be":
        vid = path_parts[0] if path_parts else None
    elif path_parts and path_parts[0] in ("shorts", "live", "embed"):
        vid = path_parts[1] if len(path_parts) >= 2 else None
    elif parsed.path in ("/watch", "/watch/"):
        vals = qs.get("v")
        vid = vals[0] if vals else None

    if not vid or not _VIDEO_ID_RE.fullmatch(vid):
        raise ValueError("Không tìm thấy mã video YouTube hợp lệ trong link")

    t_vals = qs.get("t") or qs.get("start")
    start_sec = 0.0
    if t_vals and t_vals[0]:
        try:
            start_sec = parse_timestamp(t_vals[0])
        except ValueError:
            start_sec = 0.0

    return {
        "video_id": vid,
        "canonical_url": f"https://www.youtube.com/watch?v={vid}",
        "start_sec": start_sec,
    }


def ytdlp_installed() -> bool:
    try:
        import yt_dlp  # type: ignore # noqa: F401

        return True
    except Exception:
        return False


def ytdlp_version() -> str | None:
    try:
        import yt_dlp  # type: ignore

        return getattr(yt_dlp.version, "__version__", None)
    except Exception:
        return None


def status() -> dict[str, Any]:
    inst = ytdlp_installed()
    ver = ytdlp_version() if inst else None
    ff = ffmpeg.is_available()
    dem = asr.demucs_available()
    if not inst:
        msg = "Chưa cài yt-dlp. Bấm 'Cài đặt yt-dlp' (~3 MB) để lấy mẫu từ YouTube."
    elif not ff:
        msg = "Đã cài yt-dlp nhưng thiếu FFmpeg (vào Cài đặt → Tải FFmpeg)."
    else:
        msg = f"Sẵn sàng · yt-dlp {ver or ''}".strip()
    return {
        "installed": inst,
        "version": ver,
        "ffmpeg": ff,
        "demucs": dem,
        "message": msg,
    }


def install(
    progress: Callable[[float, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    from ..config import OFFLINE_ERROR_MSG, is_offline_only
    from . import clone

    if is_offline_only():
        raise RuntimeError(OFFLINE_ERROR_MSG)
    procs.run_hidden([sys.executable, "-m", "ensurepip", "--upgrade"])
    if progress:
        progress(0.05, "Đang cài đặt / cập nhật yt-dlp…")
    clone._pip(["-U", "yt-dlp"], progress, 0.05, 0.9, "Cài đặt yt-dlp", should_cancel)
    if progress:
        progress(1.0, "yt-dlp sẵn sàng")


def get_clip_path(clip_id: str) -> Path:
    if not _CLIP_ID_RE.fullmatch(clip_id or ""):
        raise ValueError("Mã đoạn mẫu YouTube không hợp lệ")
    root = YOUTUBE_CACHE_DIR.resolve()
    p = (root / f"{clip_id}.wav").resolve()
    if not p.is_relative_to(root):
        raise ValueError("Đường dẫn đoạn mẫu không hợp lệ")
    if not p.is_file():
        raise FileNotFoundError("Không tìm thấy đoạn mẫu YouTube — vui lòng lấy lại")
    return p


def _prune_cache() -> None:
    wavs = sorted(
        (p for p in YOUTUBE_CACHE_DIR.glob("*.wav") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in wavs[MAX_CACHED_CLIPS:]:
        old.unlink(missing_ok=True)


def _friendly_ytdlp_error(tail: str) -> str:
    low = tail.lower()
    if "sign in to confirm" in low or "not a bot" in low:
        return "YouTube yêu cầu xác minh (anti-bot). Thử chạy trên mạng gia đình hoặc cập nhật yt-dlp."
    if "video unavailable" in low or "private video" in low:
        return "Video YouTube không khả dụng hoặc đang ở chế độ riêng tư."
    if "age-restricted" in low or "confirm your age" in low:
        return "Video bị giới hạn độ tuổi — không tải được trực tiếp."
    snippet = tail.strip()[-600:]
    return f"Không tải được audio từ YouTube: {snippet}"


def extract_sample(
    url: str,
    start_sec: float = 0.0,
    duration_sec: float = 8.0,
    separate_vocals: bool = False,
    progress: Callable[[float, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    from ..config import OFFLINE_ERROR_MSG, is_offline_only

    if is_offline_only():
        raise RuntimeError(OFFLINE_ERROR_MSG)
    parsed = parse_youtube_url(url)
    start = float(start_sec)
    dur_req = float(duration_sec)
    if start < 0:
        raise ValueError("Mốc bắt đầu không được âm")
    if not (MIN_DURATION <= dur_req <= MAX_DURATION):
        raise ValueError(f"Độ dài mẫu phải từ {int(MIN_DURATION)} đến {int(MAX_DURATION)} giây")
    if not ffmpeg.is_available():
        raise RuntimeError("FFmpeg chưa được cài. Vào Cài đặt → Tải FFmpeg.")
    if not ytdlp_installed():
        raise RuntimeError("Chưa cài yt-dlp. Bấm 'Cài đặt yt-dlp' để tiếp tục.")
    if separate_vocals and not asr.demucs_available():
        raise RuntimeError("Chưa cài demucs. Bỏ chọn 'Tách nhạc nền' hoặc cài thêm demucs.")

    YOUTUBE_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    clip_id = uuid.uuid4().hex[:12]
    work = YOUTUBE_CACHE_DIR / f".work_{clip_id}"
    work.mkdir(parents=True, exist_ok=True)
    out_wav = YOUTUBE_CACHE_DIR / f"{clip_id}.wav"
    end_sec = start + dur_req

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--no-playlist",
        "--no-warnings",
        "--no-exec",
        "--restrict-filenames",
        "--socket-timeout",
        "20",
        "--retries",
        "2",
        "--format",
        "bestaudio/best",
        "--download-sections",
        f"*{start:.2f}-{end_sec:.2f}",
        "--force-keyframes-at-cuts",
        "--write-info-json",
        "--output",
        str(work / "clip.%(ext)s"),
    ]
    ff = ffmpeg.ffmpeg_path()
    if ff:
        cmd += ["--ffmpeg-location", str(Path(ff).parent)]
    cmd += ["--", parsed["canonical_url"]]

    try:
        if progress:
            progress(0.1, f"Đang tải đoạn {start:.0f}s–{end_sec:.0f}s từ YouTube…")

        def on_line(line: str) -> None:
            if progress and "[download]" in line:
                progress(0.35, line.strip()[:90])

        code, tail = procs.run_streaming(cmd, on_line=on_line, should_cancel=should_cancel)
        if code != 0:
            raise RuntimeError(_friendly_ytdlp_error(tail))

        candidates = [
            p
            for p in work.iterdir()
            if p.is_file() and not p.name.endswith(".info.json") and not p.name.endswith(".part")
        ]
        if not candidates:
            raise RuntimeError("yt-dlp không tạo được file audio cho đoạn đã chọn.")
        raw_media = candidates[0]

        title = ""
        info_files = list(work.glob("*.info.json"))
        if info_files:
            try:
                meta = json.loads(info_files[0].read_text(encoding="utf-8"))
                title = str(meta.get("title") or "")[:120]
            except Exception as exc:  # noqa: BLE001
                log.debug("failed reading info.json: %s", exc)

        if progress:
            progress(0.65, "Đang chuẩn hóa audio (mono 48 kHz)…")
        ffmpeg.run(
            [
                "-i",
                str(raw_media),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "48000",
                "-t",
                f"{dur_req:.2f}",
                "-c:a",
                "pcm_s16le",
                str(out_wav),
            ]
        )

        if separate_vocals:
            if progress:
                progress(0.75, "Đang tách giọng nói khỏi nhạc nền (demucs)…")
            vocals_wav = asr.separate_vocals(out_wav, work, progress=progress, should_cancel=should_cancel)
            tmp_clean = work / "clean_vocals.wav"
            ffmpeg.run(["-i", str(vocals_wav), "-vn", "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le", str(tmp_clean)])
            shutil.move(str(tmp_clean), str(out_wav))

        dur = ffmpeg.probe_duration(out_wav)
        if dur < 2.0:
            out_wav.unlink(missing_ok=True)
            raise RuntimeError("Đoạn audio cắt được quá ngắn (< 2 giây) — thử chọn mốc thời gian khác.")

        _prune_cache()
        if progress:
            progress(1.0, f"Đã lấy đoạn mẫu ({dur:.1f}s)")
        return {
            "clip_id": clip_id,
            "path": str(out_wav),
            "duration": round(dur, 2),
            "title": title,
            "video_id": parsed["video_id"],
            "start": round(start, 2),
        }
    finally:
        shutil.rmtree(work, ignore_errors=True)
