"""Dataset Curation & CPU Preprocessing Pipeline (Phase 4: CP-4.1, CP-4.2).

- Strict path safety: regex-validated `dataset_id` and `file_name` + `is_relative_to`.
- Ingests long audio (optional `demucs` + local `faster-whisper` auto-segmentation into 3–15s 48 kHz mono WAV).
- Maintains `manifest.json` and UTF-8 `metadata.csv` (`file_name|text`).
- Prepares `train.parquet` / `val.parquet` (90/10 split) + `stats.json` on CPU and exports a Colab/GPU `.zip` pack.
"""

from __future__ import annotations

import json
import logging
import random
import re
import shutil
import uuid
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..config import DATA_DIR, is_offline_only
from ..jobs import JobContext
from . import asr, evaluator, ffmpeg

log = logging.getLogger(__name__)

DATASETS_DIR = DATA_DIR / "datasets"
DATASETS_DIR.mkdir(parents=True, exist_ok=True)

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")
_CLIP_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}\.wav$")


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def dataset_dir(ds_id: str) -> Path:
    if not _ID_RE.fullmatch(ds_id or ""):
        raise ValueError("Mã dataset không hợp lệ")
    root = DATASETS_DIR.resolve()
    p = (root / ds_id).resolve()
    if not p.is_relative_to(root):
        raise ValueError("Đường dẫn dataset không hợp lệ")
    return p


def clip_path(ds_id: str, file_name: str) -> Path:
    if not _CLIP_NAME_RE.fullmatch(file_name or "") or ".." in file_name or "/" in file_name or "\\" in file_name:
        raise ValueError("Tên clip không hợp lệ")
    wavs = (dataset_dir(ds_id) / "wavs").resolve()
    p = (wavs / file_name).resolve()
    if not p.is_relative_to(wavs):
        raise ValueError("Đường dẫn clip không hợp lệ")
    return p


def _manifest_path(ds_id: str) -> Path:
    return dataset_dir(ds_id) / "manifest.json"


def _load_manifest(ds_id: str) -> dict[str, Any]:
    mp = _manifest_path(ds_id)
    if not mp.is_file():
        raise FileNotFoundError(f"Không tìm thấy dataset: {ds_id}")
    return json.loads(mp.read_text(encoding="utf-8"))


def _save_manifest(ds_id: str, data: dict[str, Any]) -> dict[str, Any]:
    mp = _manifest_path(ds_id)
    mp.parent.mkdir(parents=True, exist_ok=True)
    mp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    return data


def sync_metadata_csv(ds_id: str, manifest: dict[str, Any] | None = None) -> Path:
    """Write `file_name|text` (UTF-8) for all included clips that have non-empty transcripts."""
    m = manifest if manifest is not None else _load_manifest(ds_id)
    lines: list[str] = []
    for c in m.get("clips", []):
        if c.get("included") and (c.get("text") or "").strip():
            txt = c["text"].replace("\r", " ").replace("\n", " ").replace("|", " ").strip()
            lines.append(f"{c['file_name']}|{txt}")
    out = dataset_dir(ds_id) / "metadata.csv"
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out


def create_dataset(name: str, notes: str = "") -> dict[str, Any]:
    clean_name = (name or "").strip()
    if not clean_name:
        raise ValueError("Tên dataset không được để trống")
    ds_id = f"ds_{uuid.uuid4().hex[:10]}"
    d = dataset_dir(ds_id)
    (d / "wavs").mkdir(parents=True, exist_ok=True)
    manifest = {
        "id": ds_id,
        "name": clean_name[:120],
        "notes": (notes or "").strip()[:500],
        "created_at": _utcnow(),
        "clips": [],
        "parquet_ready": False,
        "stats": None,
    }
    _save_manifest(ds_id, manifest)
    sync_metadata_csv(ds_id, manifest)
    return _decorate(manifest)


def _decorate(manifest: dict[str, Any]) -> dict[str, Any]:
    ds_id = manifest["id"]
    d = dataset_dir(ds_id)
    clips_out: list[dict[str, Any]] = []
    total_included_sec = 0.0
    included_count = 0
    for c in manifest.get("clips", []):
        cp = d / "wavs" / c["file_name"]
        item = {
            **c,
            "audio_url": f"/api/system/file?path={quote(str(cp))}" if cp.is_file() else None,
        }
        clips_out.append(item)
        if c.get("included"):
            included_count += 1
            total_included_sec += float(c.get("duration_sec") or 0.0)
    return {
        **manifest,
        "clips": clips_out,
        "clip_count": len(clips_out),
        "included_count": included_count,
        "total_included_sec": round(total_included_sec, 1),
        "total_included_min": round(total_included_sec / 60.0, 2),
        "warning_under_10m": total_included_sec < 600.0,
        "parquet_ready": (d / "train.parquet").is_file(),
    }


def list_datasets() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not DATASETS_DIR.exists():
        return out
    for mp in sorted(DATASETS_DIR.glob("*/manifest.json"), reverse=True):
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            dec = _decorate(data)
            dec.pop("clips", None)  # keep list response compact
            out.append(dec)
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping corrupt dataset manifest %s: %s", mp, exc)
    out.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return out


def get_dataset(ds_id: str) -> dict[str, Any]:
    return _decorate(_load_manifest(ds_id))


def delete_dataset(ds_id: str) -> None:
    d = dataset_dir(ds_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


def _evaluate_clip_quality(wav_path: Path) -> tuple[dict[str, float], bool, str | None]:
    sig = evaluator.analyze_wav_signal(wav_path)
    dur = sig["duration_sec"]
    warn: list[str] = []
    if dur < 2.5:
        warn.append(f"Quá ngắn ({dur:.1f}s)")
    elif dur > 15.5:
        warn.append(f"Quá dài ({dur:.1f}s)")
    if sig["peak_dbfs"] < -45.0:
        warn.append("Âm lượng rất nhỏ / im lặng")
    if sig["clipping_ratio"] > 0.01:
        warn.append(f"Bị clipping ({sig['clipping_ratio'] * 100:.1f}%)")
    return sig, len(warn) == 0, "; ".join(warn) if warn else None


def add_clip_file(ds_id: str, src_path: Path, text: str = "") -> dict[str, Any]:
    """Convert an audio file to mono 48 kHz WAV inside the dataset and record quality metrics."""
    manifest = _load_manifest(ds_id)
    wavs_dir = dataset_dir(ds_id) / "wavs"
    wavs_dir.mkdir(parents=True, exist_ok=True)
    idx = len(manifest.get("clips", [])) + 1
    fname = f"clip_{idx:04d}_{uuid.uuid4().hex[:6]}.wav"
    dest = clip_path(ds_id, fname)

    if ffmpeg.is_available():
        ffmpeg.run(["-y", "-i", str(src_path), "-ac", "1", "-ar", "48000", "-sample_fmt", "s16", str(dest)])
    else:
        shutil.copyfile(src_path, dest)

    sig, ok, warn = _evaluate_clip_quality(dest)
    entry = {
        "file_name": fname,
        "text": (text or "").strip(),
        "duration_sec": sig["duration_sec"],
        "peak_dbfs": sig["peak_dbfs"],
        "clipping_ratio": sig["clipping_ratio"],
        "included": ok and bool((text or "").strip()),
        "warning": warn,
    }
    manifest.setdefault("clips", []).append(entry)
    _save_manifest(ds_id, manifest)
    sync_metadata_csv(ds_id, manifest)
    return _decorate(manifest)


def update_clip(ds_id: str, file_name: str, *, text: str | None = None, included: bool | None = None) -> dict[str, Any]:
    clip_path(ds_id, file_name)  # validate name
    manifest = _load_manifest(ds_id)
    found = False
    for c in manifest.get("clips", []):
        if c["file_name"] == file_name:
            if text is not None:
                c["text"] = text.strip()
            if included is not None:
                c["included"] = bool(included)
            found = True
            break
    if not found:
        raise FileNotFoundError(f"Không tìm thấy clip: {file_name}")
    _save_manifest(ds_id, manifest)
    sync_metadata_csv(ds_id, manifest)
    return _decorate(manifest)


def delete_clip(ds_id: str, file_name: str) -> dict[str, Any]:
    cp = clip_path(ds_id, file_name)
    manifest = _load_manifest(ds_id)
    manifest["clips"] = [c for c in manifest.get("clips", []) if c["file_name"] != file_name]
    cp.unlink(missing_ok=True)
    _save_manifest(ds_id, manifest)
    sync_metadata_csv(ds_id, manifest)
    return _decorate(manifest)


def _merge_segments(
    segments: list[tuple[float, float, str]],
    min_sec: float = 3.0,
    max_sec: float = 15.0,
) -> list[tuple[float, float, str]]:
    merged: list[tuple[float, float, str]] = []
    cur_start: float | None = None
    cur_end = 0.0
    cur_text: list[str] = []

    for st, ed, tx in segments:
        t = (tx or "").strip()
        if not t or ed <= st:
            continue
        if cur_start is None:
            cur_start, cur_end, cur_text = st, ed, [t]
            continue
        if (ed - cur_start) <= max_sec and (cur_end - cur_start) < min_sec or (ed - cur_start) <= max_sec and (st - cur_end) <= 0.6 and (cur_end - cur_start) < (max_sec * 0.7):
            cur_end = ed
            cur_text.append(t)
        else:
            merged.append((cur_start, cur_end, " ".join(cur_text)))
            cur_start, cur_end, cur_text = st, ed, [t]
    if cur_start is not None:
        merged.append((cur_start, cur_end, " ".join(cur_text)))
    return merged


def ingest_audio_to_dataset(
    ctx: JobContext,
    ds_id: str,
    source_path: Path,
    *,
    separate_vocals: bool = False,
    whisper_model: str | None = None,
    min_sec: float = 3.0,
    max_sec: float = 15.0,
) -> dict[str, Any]:
    """Segment a long audio file into 3–15s mono 48 kHz clips and auto-draft `metadata.csv`."""
    if not ffmpeg.is_available():
        raise RuntimeError("Chưa cài FFmpeg (Cài đặt → Tải FFmpeg tự động).")
    d = dataset_dir(ds_id)
    wavs_dir = d / "wavs"
    wavs_dir.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(ds_id)

    work_audio = source_path
    if separate_vocals and asr.demucs_available():
        ctx.progress(0.1, "Đang tách giọng nói bằng Demucs…")
        work_audio = asr.separate_vocals(source_path, d / ".demucs_tmp")

    ctx.progress(0.25, "Đang xác định mốc thời gian câu…")
    segments: list[tuple[float, float, str]] = []
    chosen_model: str | None = None
    if whisper_model and asr.is_downloaded(whisper_model):
        chosen_model = whisper_model
    else:
        for m in asr.MODELS:
            if asr.is_downloaded(m["name"]):
                chosen_model = m["name"]
                break

    if chosen_model:
        try:
            from faster_whisper import WhisperModel  # type: ignore

            mdir = asr.MODELS_DIR / chosen_model
            wm = WhisperModel(
                str(mdir) if mdir.exists() else chosen_model,
                device="cpu",
                compute_type="int8",
                local_files_only=is_offline_only(),
            )
            raw_segs, _ = wm.transcribe(str(work_audio), language="vi", beam_size=2)
            raw_list = [(float(s.start), float(s.end), s.text.strip()) for s in raw_segs]
            segments = _merge_segments(raw_list, min_sec=min_sec, max_sec=max_sec)
        except Exception as exc:  # noqa: BLE001
            log.warning("whisper segmentation failed, falling back to fixed slicing: %s", exc)

    if not segments:
        total_dur = ffmpeg.probe_duration(work_audio)
        chunk = 8.0
        pos = 0.0
        while pos < total_dur:
            end = min(total_dur, pos + chunk)
            if end - pos >= 2.5:
                segments.append((pos, end, ""))
            pos = end

    added = 0
    total = max(len(segments), 1)
    base_idx = len(manifest.get("clips", []))
    for i, (st, ed, tx) in enumerate(segments):
        if ctx.cancelled:
            break
        ctx.progress(0.3 + 0.65 * (i / total), f"Đang cắt clip {i + 1}/{total}…")
        fname = f"clip_{base_idx + i + 1:04d}_{uuid.uuid4().hex[:6]}.wav"
        dest = clip_path(ds_id, fname)
        ffmpeg.run([
            "-y",
            "-ss", f"{st:.3f}",
            "-to", f"{ed:.3f}",
            "-i", str(work_audio),
            "-ac", "1",
            "-ar", "48000",
            "-sample_fmt", "s16",
            str(dest),
        ])
        sig, ok, warn = _evaluate_clip_quality(dest)
        manifest.setdefault("clips", []).append({
            "file_name": fname,
            "text": tx,
            "duration_sec": sig["duration_sec"],
            "peak_dbfs": sig["peak_dbfs"],
            "clipping_ratio": sig["clipping_ratio"],
            "included": ok and bool(tx),
            "warning": warn,
        })
        added += 1

    _save_manifest(ds_id, manifest)
    sync_metadata_csv(ds_id, manifest)
    ctx.progress(1.0, f"Đã tạo {added} clip vào dataset")
    return {"dataset_id": ds_id, "added": added, "used_whisper": bool(chosen_model)}


def prepare_parquet(
    ctx: JobContext | None,
    ds_id: str,
    *,
    val_ratio: float = 0.1,
    seed: int = 42,
) -> dict[str, Any]:
    """Build CPU-preprocessed `train.parquet` & `val.parquet` (90/10 split) + `stats.json`."""
    try:
        import pyarrow as pa  # type: ignore
        import pyarrow.parquet as pq  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Chưa cài pyarrow. Bấm 'Cài phụ thuộc train' để cài on-demand.") from exc

    manifest = _load_manifest(ds_id)
    d = dataset_dir(ds_id)
    sync_metadata_csv(ds_id, manifest)

    try:
        import sea_g2p  # type: ignore

        pipeline = sea_g2p.SEAPipeline(lang="vi")
    except Exception:  # noqa: BLE001
        pipeline = None

    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    clips = [c for c in manifest.get("clips", []) if c.get("included")]
    total = max(len(clips), 1)

    for i, c in enumerate(clips):
        if ctx and ctx.cancelled:
            break
        if ctx:
            ctx.progress(i / total, f"Đang tiền xử lý {i + 1}/{total}: {c['file_name']}")
        text = (c.get("text") or "").strip()
        if not text:
            skipped.append({"file_name": c["file_name"], "reason": "Thiếu transcript"})
            continue
        cp = clip_path(ds_id, c["file_name"])
        if not cp.is_file():
            skipped.append({"file_name": c["file_name"], "reason": "Không tìm thấy file WAV"})
            continue
        norm_text = str(pipeline.normalizer.normalize(text)) if pipeline else text
        phonemes = str(pipeline.run(text)) if pipeline else ""
        emb = evaluator.extract_speaker_embedding(cp)
        emb_list = [float(x) for x in emb.reshape(-1)] if emb is not None else []
        rows.append({
            "file_name": c["file_name"],
            "audio_path": str(cp),
            "text": text,
            "normalized_text": norm_text,
            "phonemes": phonemes,
            "duration_sec": float(c.get("duration_sec") or 0.0),
            "speaker_emb": emb_list,
        })

    if not rows:
        raise ValueError("Không có clip hợp lệ (cần bật chọn & có transcript) để xuất train.parquet")

    rng = random.Random(seed)
    rng.shuffle(rows)
    if len(rows) >= 2:
        val_n = max(1, round(len(rows) * val_ratio))
        val_n = min(val_n, len(rows) - 1)
    else:
        val_n = 0
    val_rows = rows[:val_n]
    train_rows = rows[val_n:]

    schema = pa.schema([
        ("file_name", pa.string()),
        ("audio_path", pa.string()),
        ("text", pa.string()),
        ("normalized_text", pa.string()),
        ("phonemes", pa.string()),
        ("duration_sec", pa.float32()),
        ("speaker_emb", pa.list_(pa.float32())),
    ])
    pq.write_table(pa.Table.from_pylist(train_rows, schema=schema), d / "train.parquet")
    pq.write_table(pa.Table.from_pylist(val_rows, schema=schema), d / "val.parquet")

    total_sec = sum(r["duration_sec"] for r in rows)
    stats = {
        "total_clips": len(clips),
        "valid_clips": len(rows),
        "skipped_clips": len(skipped),
        "train_rows": len(train_rows),
        "val_rows": len(val_rows),
        "total_minutes": round(total_sec / 60.0, 2),
        "has_speaker_emb": any(bool(r["speaker_emb"]) for r in rows),
        "skipped_reasons": skipped[:50],
        "seed": seed,
        "created_at": _utcnow(),
    }
    (d / "stats.json").write_text(json.dumps(stats, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest["parquet_ready"] = True
    manifest["stats"] = stats
    _save_manifest(ds_id, manifest)
    if ctx:
        ctx.progress(1.0, f"Hoàn tất: {len(train_rows)} train / {len(val_rows)} val")
    return stats


def export_parquet_zip(ds_id: str) -> Path:
    """Package `train.parquet`, `val.parquet`, `metadata.csv`, `stats.json` for Colab/GPU training."""
    d = dataset_dir(ds_id)
    if not (d / "train.parquet").is_file():
        raise FileNotFoundError("Chưa tạo train.parquet. Bấm 'Tạo train.parquet (CPU)' trước.")
    zip_path = d / f"{ds_id}_lora_pack.zip"
    readme = (
        "VieNeu-TTS v3 Turbo LoRA Dataset Pack\n"
        "=====================================\n"
        "Files included: train.parquet, val.parquet, metadata.csv, stats.json\n"
        "Usage on GPU machine / Colab / RunPod:\n"
        "  pip install peft accelerate pyarrow transformers safetensors\n"
        "  # Use pnnbao97/VieNeu-TTS finetune/train_lora.py with train.parquet & val.parquet\n"
        "  # Recommended VRAM <= 8 GB: --rank 16 --grad-checkpoint\n"
    )
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in ("train.parquet", "val.parquet", "metadata.csv", "stats.json"):
            fp = d / fname
            if fp.is_file():
                zf.write(fp, arcname=fname)
        zf.writestr("README_COLAB.txt", readme)
    return zip_path
