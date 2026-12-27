"""Voice & G2P Lab service (Phase 2: CP-2.1, CP-2.2).

Provides:
- Personal pronunciation dictionary persistence (`text_overrides` & `phoneme_dict` IPA).
- `sea-g2p` text normalization & phoneme inspection with token warnings.
- Sampling/seed lab synthesis wrapper over VieNeu-TTS v3 Turbo + waveform peak extraction.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
import wave
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..config import CACHE_DIR, DATA_DIR
from ..db import db
from . import vieneu_tts

log = logging.getLogger(__name__)

LAB_DATA_DIR = DATA_DIR / "lab"
PRONUNCIATION_DICT_PATH = LAB_DATA_DIR / "pronunciation_dict.json"
LAB_AUDIO_DIR = CACHE_DIR / "lab"
MAX_LAB_CLIPS = 100
MAX_DICT_ENTRIES = 500
MAX_KEY_LEN = 120
MAX_VAL_LEN = 200

LAB_DATA_DIR.mkdir(parents=True, exist_ok=True)
LAB_AUDIO_DIR.mkdir(parents=True, exist_ok=True)

_ABBR_RE = re.compile(r"\b[A-ZĐ]{2,}\b")
_WORD_RE = re.compile(r"[^\s,.;:!?()\[\]\"'“”‘’/\\|—–-]+")
_SYMBOL_RE = re.compile(r"[%@#&+=*/^~`]|https?://")


def _clean_mapping(raw: dict[str, str] | None, label: str) -> dict[str, str]:
    if not raw:
        return {}
    if len(raw) > MAX_DICT_ENTRIES:
        raise ValueError(f"{label} vượt quá giới hạn {MAX_DICT_ENTRIES} mục")
    cleaned: dict[str, str] = {}
    for k, v in raw.items():
        ks = str(k).strip()
        vs = str(v).strip()
        if not ks or not vs:
            raise ValueError(f"Mục trong {label} không được để trống khóa hoặc giá trị")
        if len(ks) > MAX_KEY_LEN or len(vs) > MAX_VAL_LEN:
            raise ValueError(f"Mục '{ks[:24]}…' trong {label} vượt quá độ dài cho phép")
        cleaned[ks] = vs
    return cleaned


def load_pronunciation_dict() -> dict[str, dict[str, str]]:
    """Load personal `text_overrides` and `phoneme_dict` from disk."""
    if not PRONUNCIATION_DICT_PATH.is_file():
        return {"text_overrides": {}, "phoneme_dict": {}}
    try:
        data = json.loads(PRONUNCIATION_DICT_PATH.read_text(encoding="utf-8"))
        return {
            "text_overrides": dict(data.get("text_overrides") or {}),
            "phoneme_dict": dict(data.get("phoneme_dict") or {}),
        }
    except Exception as exc:  # noqa: BLE001
        log.warning("failed to read pronunciation dict: %s", exc)
        return {"text_overrides": {}, "phoneme_dict": {}}


def save_pronunciation_dict(
    text_overrides: dict[str, str] | None,
    phoneme_dict: dict[str, str] | None,
) -> dict[str, dict[str, str]]:
    """Validate and persist personal pronunciation dictionary under DATA_DIR/lab/."""
    clean_ov = _clean_mapping(text_overrides, "text_overrides")
    clean_ph = _clean_mapping(phoneme_dict, "phoneme_dict")
    payload = {"text_overrides": clean_ov, "phoneme_dict": clean_ph}
    LAB_DATA_DIR.mkdir(parents=True, exist_ok=True)
    target = PRONUNCIATION_DICT_PATH.resolve()
    if not target.is_relative_to(LAB_DATA_DIR.resolve()):
        raise ValueError("Đường dẫn từ điển không hợp lệ")
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def _merge_dicts(
    inline_ov: dict[str, str] | None,
    inline_ph: dict[str, str] | None,
    use_saved_dict: bool,
) -> tuple[dict[str, str], dict[str, str]]:
    saved = load_pronunciation_dict() if use_saved_dict else {"text_overrides": {}, "phoneme_dict": {}}
    ov = {**saved["text_overrides"], **_clean_mapping(inline_ov, "text_overrides")}
    ph = {**saved["phoneme_dict"], **_clean_mapping(inline_ph, "phoneme_dict")}
    return ov, ph


def inspect_g2p(
    text: str,
    text_overrides: dict[str, str] | None = None,
    phoneme_dict: dict[str, str] | None = None,
    math_mode: bool = False,
    use_saved_dict: bool = True,
) -> dict[str, Any]:
    """Run `sea-g2p` normalization + phonemization and return detailed token inspection."""
    raw_text = (text or "").strip()
    if not raw_text:
        raise ValueError("Văn bản không được để trống")
    if len(raw_text) > 2000:
        raise ValueError("Văn bản G2P tối đa 2000 ký tự")

    try:
        import sea_g2p  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Chưa cài sea-g2p (cài VieNeu-TTS v3 Turbo trước).") from exc

    ov, ph_dict = _merge_dicts(text_overrides, phoneme_dict, use_saved_dict)
    warnings: list[str] = []
    work_text = raw_text

    if math_mode:
        try:
            work_text = sea_g2p.normalize_math_text(work_text)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Chuẩn hóa công thức toán gặp lỗi: {exc}")

    pipeline = sea_g2p.SEAPipeline(lang="vi", overrides=ov or None)
    normalized_text = str(pipeline.normalizer.normalize(work_text))
    phonemes = str(pipeline.run(work_text, math_mode=math_mode))

    ph_lookup = {k.lower(): v for k, v in ph_dict.items()}
    ov_lookup = {k.lower(): v for k, v in ov.items()}

    tokens: list[dict[str, Any]] = []
    seen_abbrs: set[str] = set()
    for match in _WORD_RE.finditer(raw_text):
        word = match.group(0)
        low = word.lower()
        warning: str | None = None
        overridden = False
        if low in ph_lookup:
            ph = ph_lookup[low]
            overridden = True
        else:
            if low in ov_lookup:
                overridden = True
            ph = str(pipeline.run(word, math_mode=math_mode))
            if _ABBR_RE.fullmatch(word) and not overridden:
                warning = "Từ viết tắt chưa có text_overrides"
                seen_abbrs.add(word)
        tokens.append({
            "word": word,
            "phoneme": ph,
            "overridden": overridden,
            "warning": warning,
        })

    if seen_abbrs:
        warnings.append(f"Từ viết tắt chưa khai báo override: {', '.join(sorted(seen_abbrs))}")
    if _SYMBOL_RE.search(raw_text) and not math_mode:
        warnings.append("Phát hiện ký hiệu đặc biệt / URL — cân nhắc bật math_mode hoặc thêm text_overrides.")

    return {
        "original_text": raw_text,
        "normalized_text": normalized_text,
        "phonemes": phonemes,
        "tokens": tokens,
        "warnings": warnings,
    }


def compute_waveform_peaks(wav_path: Path, num_bars: int = 240) -> list[float]:
    """Compute normalized amplitude envelope peaks `[0.0..1.0]` for fast UI waveform drawing."""
    import numpy as np

    if num_bars < 1:
        raise ValueError("num_bars phải >= 1")
    with wave.open(str(wav_path), "rb") as wf:
        sampwidth = wf.getsampwidth()
        nframes = wf.getnframes()
        nch = wf.getnchannels()
        raw = wf.readframes(nframes)
    if nframes == 0 or not raw:
        return [0.0] * num_bars

    if sampwidth == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sampwidth == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0

    if nch > 1:
        arr = arr.reshape(-1, nch).mean(axis=1)

    abs_arr = np.abs(arr)
    chunks = np.array_split(abs_arr, num_bars)
    peaks = [float(c.max()) if len(c) else 0.0 for c in chunks]
    m = max(peaks) if peaks else 0.0
    if m > 1e-6:
        peaks = [round(p / m, 3) for p in peaks]
    else:
        peaks = [0.0 for _ in peaks]
    return peaks


def prune_lab_cache(max_clips: int = MAX_LAB_CLIPS, cache_dir: Path | None = None) -> int:
    """Keep at most `max_clips` newest WAV files in `cache_dir` (FIFO pruning)."""
    target_dir = cache_dir or LAB_AUDIO_DIR
    wavs = sorted(
        (p for p in target_dir.glob("*.wav") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in wavs[max_clips:]:
        old.unlink(missing_ok=True)
        removed += 1
    return removed


def synthesize_lab(
    *,
    text: str,
    voice_id: str | None = None,
    profile_id: str | None = None,
    temperature: float = 0.8,
    top_k: int = 25,
    top_p: float = 0.95,
    repetition_penalty: float = 1.2,
    seed: int | None = None,
    denoise: bool = True,
    use_ref_codes: bool = True,
    text_overrides: dict[str, str] | None = None,
    phoneme_dict: dict[str, str] | None = None,
    math_mode: bool = False,
    use_saved_dict: bool = True,
) -> dict[str, Any]:
    """Run a single experimental VieNeu-TTS v3 Turbo synthesis and return audio metadata + peaks."""
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Văn bản không được để trống")

    ov, ph = _merge_dicts(text_overrides, phoneme_dict, use_saved_dict)

    profile: dict[str, Any] | None = None
    vid = voice_id
    if profile_id:
        prof = db.get_profile(profile_id)
        if not prof:
            raise FileNotFoundError(f"Không tìm thấy voice profile: {profile_id}")
        if prof.get("engine") != "vieneu":
            raise ValueError("Voice Lab hiện chỉ hỗ trợ profile VieNeu-TTS v3 Turbo")
        profile = prof
        vid = None
    elif vid and vid.startswith("clone:"):
        pid = vid[len("clone:"):]
        prof = db.get_profile(pid)
        if not prof:
            raise FileNotFoundError(f"Không tìm thấy voice profile: {pid}")
        if prof.get("engine") != "vieneu":
            raise ValueError("Voice Lab hiện chỉ hỗ trợ profile VieNeu-TTS v3 Turbo")
        profile = prof
        vid = None
    elif not vid:
        vid = "vieneu:ngoc-huyen"

    LAB_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    clip_id = uuid.uuid4().hex[:12]
    out = LAB_AUDIO_DIR / f"lab_{clip_id}.wav"

    res = vieneu_tts.synth_lab(
        clean_text,
        out,
        voice_id=vid,
        profile=profile,
        temperature=temperature,
        top_k=top_k,
        top_p=top_p,
        repetition_penalty=repetition_penalty,
        seed=seed,
        denoise=denoise,
        use_ref_codes=use_ref_codes,
        text_overrides=ov or None,
        phoneme_dict=ph or None,
        math_mode=math_mode,
    )
    peaks = compute_waveform_peaks(out)
    prune_lab_cache()
    res["audio_url"] = f"/api/system/file?path={quote(str(out))}"
    res["peaks"] = peaks
    res["clip_id"] = clip_id
    return res
