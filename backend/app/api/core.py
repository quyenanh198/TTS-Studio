"""Core endpoints: system info, settings, jobs, websocket progress."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import errlog
from ..config import DATA_DIR, settings
from ..jobs import JobContext, jobs
from ..services import ffmpeg, procs

router = APIRouter()
_TIKTOK_MASK = "••••••••"


def _is_within(p: Path, root: Path) -> bool:
    try:
        return p.resolve().is_relative_to(root.resolve())
    except (OSError, ValueError):
        return False


# ---- system -----------------------------------------------------------------
def gpu_info() -> dict[str, Any]:
    info: dict[str, Any] = {"cuda": False, "name": None, "vram_mb": None, "torch": None}
    try:
        import torch  # type: ignore

        info["torch"] = torch.__version__
        if torch.cuda.is_available():
            info["cuda"] = True
            info["name"] = torch.cuda.get_device_name(0)
            info["vram_mb"] = int(torch.cuda.get_device_properties(0).total_memory // (1 << 20))
            return info
    except Exception:
        pass
    # nvidia-smi fallback (torch missing / cpu build)
    try:
        out = procs.run_hidden(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], timeout=5,
        ).stdout.strip().splitlines()
        if out:
            name, mem = [s.strip() for s in out[0].split(",")[:2]]
            info.update({"name": name, "vram_mb": int(float(mem)), "cuda": info["cuda"]})
    except Exception:
        pass
    return info


def _module_available(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


def _dir_size_mb(p: Path) -> float:
    if not p.exists():
        return 0.0
    total = 0
    for f in p.rglob("*"):
        try:
            if f.is_file():
                total += f.stat().st_size
        except OSError:
            pass
    return round(total / (1024 * 1024), 1)


def local_models_inventory() -> dict[str, dict[str, Any]]:
    from ..config import MODELS_DIR
    from ..services import asr, clone, f5, vieneu_tts

    vieneu_dir = MODELS_DIR / "vieneu"
    f5_dir = MODELS_DIR / "f5vi"
    whisper_dir = MODELS_DIR / "whisper"
    seedvc_ready = bool(clone.status().get("models_ready"))
    whisper_ready = any(asr.is_downloaded(m["name"]) for m in asr.MODELS)
    ff = ffmpeg.ffmpeg_path()
    ff_mb = round(Path(ff).stat().st_size / (1024 * 1024), 1) if ff and Path(ff).is_file() else 0.0
    return {
        "vieneu": {"label": "VieNeu-TTS v3 Turbo", "ready": vieneu_tts.models_ready(), "size_mb": _dir_size_mb(vieneu_dir)},
        "whisper": {"label": "Faster-Whisper (ASR)", "ready": whisper_ready, "size_mb": _dir_size_mb(whisper_dir)},
        "f5": {"label": "F5-TTS Việt", "ready": bool(f5.status().get("models_ready")), "size_mb": _dir_size_mb(f5_dir)},
        "seedvc": {"label": "Seed-VC", "ready": seedvc_ready, "size_mb": _dir_size_mb(MODELS_DIR / "seedvc")},
        "ffmpeg": {"label": "FFmpeg", "ready": ffmpeg.is_available(), "size_mb": ff_mb},
    }


@router.get("/system")
def system_info() -> dict[str, Any]:
    from ..config import is_offline_only

    return {
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "data_dir": str(DATA_DIR),
        "ffmpeg": ffmpeg.ffmpeg_path(),
        "ffprobe": ffmpeg.ffprobe_path(),
        "gpu": gpu_info(),
        "offline_only": is_offline_only(),
        "local_models": local_models_inventory(),
        "modules": {
            "faster_whisper": _module_available("faster_whisper"),
            "torch": _module_available("torch"),
            "seed_vc": _module_available("seed_vc"),
            "onnxruntime": _module_available("onnxruntime"),
            "vieneu": _module_available("vieneu"),
            "yt_dlp": _module_available("yt_dlp"),
        },
        "logs_dir": str(DATA_DIR / "logs"),
        "session_log": str(errlog.session_log_path()) if errlog.session_log_path() else None,
    }


class ClientError(BaseModel):
    message: str
    stack: str = ""
    source: str = ""
    url: str = ""


@router.post("/system/client-error")
def client_error(body: ClientError) -> dict[str, bool]:
    """UI-side errors (toasts, window.onerror, unhandled promise rejections) → session error log."""
    errlog.log_client_error(body.message[:4000], body.stack[:8000], body.source[:100], body.url[:500])
    return {"ok": True}


@router.post("/system/ffmpeg/install")
def install_ffmpeg() -> dict[str, Any]:
    from ..config import OFFLINE_ERROR_MSG, is_offline_only

    if ffmpeg.is_available():
        return {"already": True, "path": ffmpeg.ffmpeg_path()}
    if is_offline_only():
        raise HTTPException(403, OFFLINE_ERROR_MSG)

    def job(ctx: JobContext) -> dict[str, Any]:
        path = ffmpeg.download(progress=ctx.progress, should_cancel=lambda: ctx.cancelled)
        return {"path": path}

    return jobs.submit("ffmpeg_install", {}, job)


class OpenPath(BaseModel):
    path: str


@router.post("/system/open")
def open_path(body: OpenPath) -> dict[str, bool]:
    p = Path(body.path)
    if not p.exists():
        raise HTTPException(404, "Không tìm thấy đường dẫn")
    if sys.platform == "win32":
        if p.is_file():
            subprocess.Popen(["explorer", "/select,", str(p)])
        else:
            os.startfile(str(p))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(p)])
    else:
        subprocess.Popen(["xdg-open", str(p)])
    return {"ok": True}


@router.get("/system/file")
def serve_file(path: str):
    """Serve a local file (audio preview / download) — restricted to data/output dirs."""
    p = Path(path).resolve()
    allowed = [DATA_DIR.resolve(), settings.output_dir.resolve()]
    if not any(_is_within(p, a) for a in allowed):
        raise HTTPException(403, "Không được phép")
    if not p.is_file():
        raise HTTPException(404, "Không tìm thấy file")
    return FileResponse(str(p), filename=p.name)


# ---- settings -----------------------------------------------------------------
def _public_settings() -> dict[str, Any]:
    s = settings.all()
    s["tiktok_session_id"] = _TIKTOK_MASK if s.get("tiktok_session_id") else ""
    return s


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return _public_settings()


@router.put("/settings")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    from ..services import voices

    body = dict(body)
    if body.get("tiktok_session_id") == _TIKTOK_MASK:
        body.pop("tiktok_session_id")  # unchanged masked value → keep stored secret
    if "output_dir" in body:
        raw = str(body["output_dir"] or "").strip()
        p = Path(raw)
        if not raw or not p.is_absolute():
            raise HTTPException(422, "Thư mục xuất phải là đường dẫn tuyệt đối")
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise HTTPException(422, f"Không tạo được thư mục: {exc}") from exc
        body["output_dir"] = str(p.resolve())
    will_be_offline = bool(body.get("offline_only", settings.get("offline_only", False)))
    if will_be_offline:
        cur_default = str(body.get("default_voice", settings.get("default_voice", "")))
        if voices.provider_of(cur_default) in ("edge", "tiktok"):
            body["default_voice"] = "vieneu:ngoc-huyen"
    try:
        settings.update(body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _public_settings()


# ---- jobs -----------------------------------------------------------------------
@router.get("/jobs")
def list_jobs(limit: int = 100, kind: str | None = None) -> list[dict[str, Any]]:
    return jobs.list(limit=limit, kind=kind)


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job không tồn tại")
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, bool]:
    return {"ok": jobs.cancel(job_id)}


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str) -> dict[str, bool]:
    jobs.delete(job_id)
    return {"ok": True}


@router.websocket("/ws/jobs")
async def ws_jobs(ws: WebSocket) -> None:
    await ws.accept()
    q = jobs.subscribe()
    try:
        while True:
            try:
                job = await asyncio.wait_for(q.get(), timeout=20)
                await ws.send_json({"type": "job", "job": job})
            except asyncio.TimeoutError:
                await ws.send_json({"type": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        jobs.unsubscribe(q)
