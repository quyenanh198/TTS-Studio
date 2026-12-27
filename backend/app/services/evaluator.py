"""Auto-Eval Local Metrics & Clone Benchmark Runner (Phase 3: CP-3.1, CP-3.2).

100% offline evaluation using:
- Signal stats: duration, peak dBFS, clipping ratio, leading/trailing silence.
- Speaker Cosine Similarity (192-d) via VieNeu's local speaker_encoder.onnx.
- WER / CER via locally downloaded faster-whisper (never downloads online).
- Batch matrix runner persisted to SQLite (`experiments` / `experiment_runs`).
"""

from __future__ import annotations

import logging
import math
import re
import shutil
import time
import unicodedata
import uuid
import wave
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..config import DATA_DIR
from ..db import db
from ..jobs import JobContext
from . import asr, f5, vieneu_tts

log = logging.getLogger(__name__)

EXPERIMENTS_DIR = DATA_DIR / "experiments"
EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)

BENCHMARK_VI_DEFAULT: list[str] = [
    "Xin chào, hôm nay thời tiết thật dễ chịu.",
    "Trong nghiên cứu tổng hợp giọng nói, độ tự nhiên của ngữ điệu và tốc độ ngắt nghỉ quyết định trải nghiệm người nghe.",
    "Anh Nguyễn Minh Hoàng sẽ đại diện thành phố Đà Nẵng tham dự hội nghị.",
    "Ngày 15 tháng 8 năm 2026, tổng kinh phí dự kiến đạt 250 triệu đồng.",
    "Hệ thống TTS local dùng GPU để chạy model ONNX nhanh hơn gấp nhiều lần.",
    "Thật không thể tin được [cười], kết quả lần này vượt ngoài mong đợi!",
]

_TAG_RE = re.compile(r"\[[^\]]+\]")
_NON_WORD_RE = re.compile(r"[^\w\s]", re.UNICODE)
_WS_RE = re.compile(r"\s+")
_EXP_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


def normalize_for_wer(text: str) -> str:
    """Lowercase, strip inline tags like `[cười]`, remove punctuation, collapse spaces."""
    s = unicodedata.normalize("NFC", text or "")
    s = _TAG_RE.sub(" ", s)
    s = s.lower()
    s = _NON_WORD_RE.sub(" ", s)
    s = _WS_RE.sub(" ", s).strip()
    return s


def _levenshtein(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    n, m = len(seq_a), len(seq_b)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        ai = seq_a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == seq_b[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[m]


def compute_wer_cer(reference: str, hypothesis: str) -> tuple[float, float]:
    """Return `(wer, cer)` rounded to 4 decimals after Vietnamese text normalization."""
    ref_n = normalize_for_wer(reference)
    hyp_n = normalize_for_wer(hypothesis)
    ref_words = ref_n.split() if ref_n else []
    hyp_words = hyp_n.split() if hyp_n else []
    wer = _levenshtein(ref_words, hyp_words) / max(len(ref_words), 1)
    ref_chars = ref_n.replace(" ", "")
    hyp_chars = hyp_n.replace(" ", "")
    cer = _levenshtein(ref_chars, hyp_chars) / max(len(ref_chars), 1)
    return round(wer, 4), round(cer, 4)


def cosine_similarity(vec_a: Any, vec_b: Any) -> float:
    """L2-normalized cosine similarity clamped to `[-1.0, 1.0]`."""
    import numpy as np

    a = np.asarray(vec_a, dtype=np.float32).reshape(-1)
    b = np.asarray(vec_b, dtype=np.float32).reshape(-1)
    if a.size == 0 or b.size == 0 or a.size != b.size:
        raise ValueError("Hai vector embedding phải khác rỗng và cùng số chiều")
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na < 1e-12 or nb < 1e-12:
        return 0.0
    sim = float(np.dot(a, b) / (na * nb))
    return round(max(-1.0, min(1.0, sim)), 4)


def analyze_wav_signal(wav_path: Path) -> dict[str, float]:
    """Compute basic audio quality metrics directly from a PCM WAV file."""
    import numpy as np

    with wave.open(str(wav_path), "rb") as wf:
        sr = wf.getframerate() or 1
        sw = wf.getsampwidth()
        nch = wf.getnchannels() or 1
        nframes = wf.getnframes()
        raw = wf.readframes(nframes)

    if nframes == 0 or not raw:
        return {
            "duration_sec": 0.0,
            "peak_dbfs": -96.0,
            "clipping_ratio": 0.0,
            "leading_silence_ms": 0.0,
            "trailing_silence_ms": 0.0,
        }

    if sw == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0

    if nch > 1:
        arr = arr.reshape(-1, nch).mean(axis=1)

    abs_arr = np.abs(arr)
    peak = float(abs_arr.max())
    peak_dbfs = round(20.0 * math.log10(peak), 2) if peak > 1e-5 else -96.0
    clipping_ratio = round(float(np.mean(abs_arr >= 0.995)), 5)
    duration_sec = round(len(arr) / float(sr), 3)

    active = np.nonzero(abs_arr >= 0.01)[0]
    if active.size == 0:
        lead_ms = duration_sec * 1000.0
        trail_ms = 0.0
    else:
        lead_ms = round(float(active[0]) / float(sr) * 1000.0, 1)
        trail_ms = round(float(len(arr) - 1 - active[-1]) / float(sr) * 1000.0, 1)

    return {
        "duration_sec": duration_sec,
        "peak_dbfs": peak_dbfs,
        "clipping_ratio": clipping_ratio,
        "leading_silence_ms": lead_ms,
        "trailing_silence_ms": trail_ms,
    }


def extract_speaker_embedding(wav_path: Path) -> Any | None:
    """Extract 192-d speaker embedding via VieNeu's local encoder; returns None if unavailable."""
    try:
        with vieneu_tts._infer_lock:
            m = vieneu_tts._get()
            if hasattr(m, "_enroll_reference"):
                emb, _ = m._enroll_reference(str(wav_path), denoise=False, use_ref_codes=False)
            else:
                emb, _ = m.encode_reference(str(wav_path), denoise=False)
        return emb
    except Exception as exc:  # noqa: BLE001
        log.warning("speaker embedding extraction unavailable: %s", exc)
        return None


def transcribe_for_wer(wav_path: Path, model_name: str | None = None) -> str | None:
    """Transcribe locally with an already-downloaded Whisper model; never triggers download."""
    chosen: str | None = None
    if model_name and asr.is_downloaded(model_name):
        chosen = model_name
    else:
        for m in asr.MODELS:
            if asr.is_downloaded(m["name"]):
                chosen = m["name"]
                break
    if not chosen:
        return None
    try:
        from faster_whisper import WhisperModel  # type: ignore

        model_dir = asr.MODELS_DIR / chosen
        src = str(model_dir) if model_dir.exists() else chosen
        wm = WhisperModel(src, device="cpu", compute_type="int8", local_files_only=True)
        segments, _ = wm.transcribe(str(wav_path), language="vi", beam_size=1)
        return " ".join(s.text.strip() for s in segments).strip()
    except Exception as exc:  # noqa: BLE001
        log.warning("local Whisper WER skipped: %s", exc)
        return None


def experiment_dir(exp_id: str) -> Path:
    if not _EXP_ID_RE.fullmatch(exp_id or ""):
        raise ValueError("Mã thí nghiệm không hợp lệ")
    root = EXPERIMENTS_DIR.resolve()
    p = (root / exp_id).resolve()
    if not p.is_relative_to(root):
        raise ValueError("Đường dẫn thí nghiệm không hợp lệ")
    return p


def remove_experiment_dir(exp_id: str) -> None:
    p = experiment_dir(exp_id)
    if p.exists():
        shutil.rmtree(p, ignore_errors=True)


def aggregate_experiment(exp: dict[str, Any]) -> dict[str, Any]:
    """Attach `audio_url` on runs and compute per-config average metrics summary."""
    runs = exp.get("runs", [])
    by_cfg: dict[str, dict[str, Any]] = {}
    for r in runs:
        ap = r.get("audio_path")
        r["audio_url"] = f"/api/system/file?path={quote(str(ap))}" if ap and Path(ap).is_file() else None
        key = f"{r['engine']}|{r['voice_ref_id']}|{r.get('config_label') or ''}"
        bucket = by_cfg.setdefault(
            key,
            {
                "key": key,
                "config_label": r.get("config_label") or r["voice_ref_id"],
                "engine": r["engine"],
                "voice_ref_id": r["voice_ref_id"],
                "params": r.get("params", {}),
                "sims": [],
                "wers": [],
                "cers": [],
                "rtfs": [],
                "mos": [],
                "ok_count": 0,
                "error_count": 0,
                "total_count": 0,
            },
        )
        bucket["total_count"] += 1
        if r.get("status") == "done":
            bucket["ok_count"] += 1
        elif r.get("status") == "error":
            bucket["error_count"] += 1
        if r.get("cosine_sim") is not None:
            bucket["sims"].append(float(r["cosine_sim"]))
        if r.get("wer") is not None:
            bucket["wers"].append(float(r["wer"]))
        if r.get("cer") is not None:
            bucket["cers"].append(float(r["cer"]))
        if r.get("rtf") is not None:
            bucket["rtfs"].append(float(r["rtf"]))
        if r.get("mos_score") is not None:
            bucket["mos"].append(float(r["mos_score"]))

    def _avg(vals: list[float]) -> float | None:
        return round(sum(vals) / len(vals), 4) if vals else None

    summary = [
        {
            "key": b["key"],
            "config_label": b["config_label"],
            "engine": b["engine"],
            "voice_ref_id": b["voice_ref_id"],
            "params": b["params"],
            "avg_cosine_sim": _avg(b["sims"]),
            "avg_wer": _avg(b["wers"]),
            "avg_cer": _avg(b["cers"]),
            "avg_rtf": _avg(b["rtfs"]),
            "avg_mos": _avg(b["mos"]),
            "ok_count": b["ok_count"],
            "error_count": b["error_count"],
            "total_count": b["total_count"],
        }
        for b in by_cfg.values()
    ]
    return {**exp, "summary": summary}


def _synth_one(
    engine: str,
    voice_ref_id: str,
    text: str,
    out_wav: Path,
    params: dict[str, Any],
) -> tuple[float, Path | None]:
    """Synthesize one benchmark item. Returns `(rtf, ref_audio_path_or_None)`."""
    if engine == "vieneu":
        if voice_ref_id.startswith("clone:"):
            pid = voice_ref_id[len("clone:"):]
            prof = db.get_profile(pid)
            if not prof:
                raise FileNotFoundError(f"Không tìm thấy profile {pid}")
            res = vieneu_tts.synth_lab(
                text,
                out_wav,
                profile=prof,
                temperature=float(params.get("temperature", 0.8)),
                top_k=int(params.get("top_k", 25)),
                top_p=float(params.get("top_p", 0.95)),
                repetition_penalty=float(params.get("repetition_penalty", 1.2)),
                seed=params.get("seed"),
                denoise=bool(params.get("denoise", True)),
                use_ref_codes=bool(params.get("use_ref_codes", True)),
                math_mode=bool(params.get("math_mode", False)),
            )
            return float(res["rtf"]), Path(prof["ref_path"])
        res = vieneu_tts.synth_lab(
            text,
            out_wav,
            voice_id=voice_ref_id,
            temperature=float(params.get("temperature", 0.8)),
            top_k=int(params.get("top_k", 25)),
            top_p=float(params.get("top_p", 0.95)),
            repetition_penalty=float(params.get("repetition_penalty", 1.2)),
            seed=params.get("seed"),
            math_mode=bool(params.get("math_mode", False)),
        )
        return float(res["rtf"]), None

    if engine == "f5vi":
        pid = voice_ref_id.removeprefix("clone:")
        prof = db.get_profile(pid)
        if not prof:
            raise FileNotFoundError(f"Không tìm thấy profile F5 {pid}")
        t0 = time.perf_counter()
        f5.synth(text, prof, out_wav)
        elapsed = time.perf_counter() - t0
        sig = analyze_wav_signal(out_wav)
        rtf = round(elapsed / max(sig["duration_sec"], 1e-3), 4)
        return rtf, Path(prof["ref_path"])

    raise ValueError(f"Engine benchmark chưa hỗ trợ: {engine}")


def run_benchmark_job(
    ctx: JobContext,
    experiment_id: str,
    run_specs: list[dict[str, Any]],
    compute_wer: bool = True,
    compute_sim: bool = True,
) -> dict[str, Any]:
    """Execute all queued runs for an experiment and write metrics into SQLite incrementally."""
    out_dir = experiment_dir(experiment_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = len(run_specs)
    ok_count = 0
    err_count = 0
    ref_emb_cache: dict[str, Any] = {}

    for idx, spec in enumerate(run_specs):
        if ctx.cancelled:
            break
        run_id = spec["id"]
        engine = spec["engine"]
        voice_ref_id = spec["voice_ref_id"]
        text = spec["sentence_text"]
        params = spec.get("params") or {}
        ctx.progress(idx / max(total, 1), f"Đang chạy {idx + 1}/{total}: {spec.get('config_label') or voice_ref_id}")
        db.update_experiment_run(run_id, status="running")

        out_wav = out_dir / f"{run_id}.wav"
        try:
            rtf, ref_path = _synth_one(engine, voice_ref_id, text, out_wav, params)
            sig = analyze_wav_signal(out_wav)

            sim: float | None = None
            if compute_sim and ref_path and ref_path.is_file():
                key = str(ref_path)
                if key not in ref_emb_cache:
                    ref_emb_cache[key] = extract_speaker_embedding(ref_path)
                ref_emb = ref_emb_cache[key]
                gen_emb = extract_speaker_embedding(out_wav) if ref_emb is not None else None
                if ref_emb is not None and gen_emb is not None:
                    sim = cosine_similarity(ref_emb, gen_emb)

            wer: float | None = None
            cer: float | None = None
            if compute_wer:
                hyp = transcribe_for_wer(out_wav)
                if hyp is not None:
                    wer, cer = compute_wer_cer(text, hyp)

            db.update_experiment_run(
                run_id,
                audio_path=str(out_wav),
                cosine_sim=sim,
                wer=wer,
                cer=cer,
                rtf=rtf,
                duration_sec=sig["duration_sec"],
                clipping_ratio=sig["clipping_ratio"],
                status="done",
                error=None,
            )
            ok_count += 1
        except Exception as exc:  # noqa: BLE001
            log.warning("benchmark run %s failed: %s", run_id, exc)
            db.update_experiment_run(run_id, status="error", error=str(exc))
            err_count += 1

    ctx.progress(1.0, f"Hoàn tất {ok_count}/{total} mẫu ({err_count} lỗi)")
    return {"experiment_id": experiment_id, "completed": ok_count, "failed": err_count, "total": total}


def new_id(prefix: str = "exp") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"
