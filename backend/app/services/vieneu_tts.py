"""VieNeu-TTS v3 Turbo engine (offline 48 kHz Vietnamese/English TTS + instant voice cloning).

Model: pnnbao-ump/VieNeu-TTS-v3-Turbo (Apache 2.0 — commercial use permitted).
Hardware selection:
- When `vieneu_backend == "auto"` (default): if an NVIDIA GPU with CUDA driver >= 11.8 is
  detected, the installer recommends and installs CUDA PyTorch + `transformers` + `safetensors`
  for batched GPU synthesis; at runtime, `pytorch` is selected once CUDA PyTorch and those deps
  are ready, otherwise it safely falls back to the torch-free ONNX CPU engine.
- Security guardrails: the on-demand installer excludes `gradio` (installing core runtime deps
  explicitly followed by `vieneu>=3.9.0 --no-deps`), `VIENEU_TRUST_REMOTE_CODE` is never enabled
  globally, and cached `.npz` reference files are always loaded with `allow_pickle=False`.
"""

from __future__ import annotations

import logging
import sys
import threading
import wave
from pathlib import Path
from typing import Any, Callable

from ..config import MODELS_DIR, PROFILES_DIR, settings
from . import procs

log = logging.getLogger(__name__)

VIENEU_MODELS_DIR = MODELS_DIR / "vieneu"
REPO = "pnnbao-ump/VieNeu-TTS-v3-Turbo"
CODEC_ONNX_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX"
CODEC_PYTORCH_REPO = "OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano"
SAMPLE_RATE = 48_000
MAX_CHUNK_CHARS = 256
LICENSE_NOTE = (
    "Model VieNeu-TTS v3 Turbo (pnnbao-ump/VieNeu-TTS-v3-Turbo) — "
    "giấy phép Apache 2.0 (dùng thương mại được)."
)

# Runtime dependencies for torch-free CPU/ONNX synthesis + cloning, deliberately omitting `gradio`.
CORE_DEPS: list[str] = [
    "sea-g2p>=0.13.0",
    "onnxruntime>=1.20.0",
    "numpy",
    "soundfile",
    "soxr",
    "kaldi-native-fbank>=1.20",
    "tokenizers>=0.20,<1",
    "huggingface_hub",
    "PyYAML",
    "librosa>=0.11.0",
]
PYTORCH_EXTRA_DEPS: list[str] = ["transformers", "safetensors"]

_ONNX_GRAPH_FILES: list[str] = [
    "vieneu_prefill.onnx",
    "vieneu_decode_step.onnx",
    "vieneu_acoustic_cached.onnx",
    "vieneu_backbone_shared.data",
    "vieneu_v3_heads.npz",
    "config.json",
    "tokenizer.json",
]
_CODEC_ONNX_FILES: list[str] = [
    "moss_audio_tokenizer_decode_full.onnx",
    "moss_audio_tokenizer_decode_shared.data",
    "moss_audio_tokenizer_decode_step.onnx",
    "codec_browser_onnx_meta.json",
    "moss_audio_tokenizer_encode.onnx",
    "moss_audio_tokenizer_encode.data",
]
_PYTORCH_FILES: list[str] = [
    "model.safetensors",
    "config.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
]
_CLONING_FILES: list[str] = ["speaker_encoder.onnx", "denoiser.onnx"]
_CODEC_ONNX_MARKER = VIENEU_MODELS_DIR / ".codec_onnx_ready"
_CODEC_PYTORCH_MARKER = VIENEU_MODELS_DIR / ".codec_pytorch_ready"

# Exact 25 preset voices from VieNeu-TTS v3 Turbo (ASCII-safe IDs for API validation).
PRESET_VOICES: list[dict[str, Any]] = [
    {"id": "vieneu:adam-bua", "name": "Adam bựa", "preset_name": "Adam bựa", "gender": "male", "hot": True, "description": "Nam · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:truc-ly", "name": "Trúc Ly", "preset_name": "Trúc Ly", "gender": "female", "hot": True, "description": "Nữ · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:thien-minh", "name": "Thiện Minh", "preset_name": "Thiện Minh", "gender": "male", "hot": True, "description": "Nam · Bắc · Phong cách kể chuyện"},
    {"id": "vieneu:mai-anh", "name": "Mai Anh", "preset_name": "Mai Anh", "gender": "female", "hot": True, "description": "Nữ · Bắc · Phong cách tin tức"},
    {"id": "vieneu:hai-dang", "name": "Hải Đăng", "preset_name": "Hải Đăng", "gender": "male", "hot": True, "description": "Nam · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:thuy-dung", "name": "Thùy Dung", "preset_name": "Thùy Dung", "gender": "female", "hot": True, "description": "Nữ · Nam · Phong cách tin tức"},
    {"id": "vieneu:thien-tam-duc", "name": "Thiền Tâm Đức", "preset_name": "Thiền Tâm Đức", "gender": "male", "hot": True, "description": "Nam · Bắc · Phong cách kể chuyện"},
    {"id": "vieneu:ngoc-huyen", "name": "Ngọc Huyền", "preset_name": "Ngọc Huyền", "gender": "female", "hot": True, "description": "Nữ · Bắc · Giọng đọc tự nhiên"},
    {"id": "vieneu:quang-son", "name": "Quang Sơn", "preset_name": "Quang Sơn", "gender": "male", "hot": True, "description": "Nam · Trung · Phong cách tự nhiên"},
    {"id": "vieneu:ngoc-tran", "name": "Ngọc Trân", "preset_name": "Ngọc Trân", "gender": "female", "hot": True, "description": "Nữ · Trung · Phong cách tự nhiên"},
    {"id": "vieneu:minh-duc", "name": "Minh Đức", "preset_name": "Minh Đức", "gender": "male", "hot": False, "description": "Nam · Bắc · Phong cách tin tức"},
    {"id": "vieneu:pham-tuyen", "name": "Phạm Tuyên", "preset_name": "Phạm Tuyên", "gender": "male", "hot": False, "description": "Nam · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:thai-son", "name": "Thái Sơn", "preset_name": "Thái Sơn", "gender": "male", "hot": False, "description": "Nam · Nam · Phong cách kể chuyện"},
    {"id": "vieneu:xuan-vinh", "name": "Xuân Vĩnh", "preset_name": "Xuân Vĩnh", "gender": "male", "hot": False, "description": "Nam · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:thanh-binh", "name": "Thanh Bình", "preset_name": "Thanh Bình", "gender": "male", "hot": False, "description": "Nam · Bắc · Phong cách kể chuyện"},
    {"id": "vieneu:ngoc-linh", "name": "Ngọc Linh", "preset_name": "Ngọc Linh", "gender": "female", "hot": False, "description": "Nữ · Bắc · Phong cách kể chuyện"},
    {"id": "vieneu:doan-trang", "name": "Đoan Trang", "preset_name": "Đoan Trang", "gender": "female", "hot": False, "description": "Nữ · Bắc · Phong cách tự nhiên"},
    {"id": "vieneu:thuc-doan", "name": "Thục Đoan", "preset_name": "Thục Đoan", "gender": "female", "hot": False, "description": "Nữ · Nam · Phong cách kể chuyện"},
    {"id": "vieneu:minh-triet", "name": "Minh Triết", "preset_name": "Minh Triết", "gender": "male", "hot": False, "description": "Nam · Nam · Phong cách tin tức"},
    {"id": "vieneu:my-duyen", "name": "Mỹ Duyên", "preset_name": "Mỹ Duyên", "gender": "female", "hot": False, "description": "Nữ · Nam · Phong cách đọc truyện"},
    {"id": "vieneu:quynh-anh", "name": "Quỳnh Anh", "preset_name": "Quỳnh Anh", "gender": "female", "hot": False, "description": "Nữ · Bắc · Phong cách đọc truyện"},
    {"id": "vieneu:duc-tri", "name": "Đức Trí", "preset_name": "Đức Trí", "gender": "male", "hot": False, "description": "Nam · Nam · Phong cách đọc truyện"},
    {"id": "vieneu:kim-thanh", "name": "Kim Thanh", "preset_name": "Kim Thanh", "gender": "female", "hot": False, "description": "Nữ · Nam · Phong cách đọc truyện"},
    {"id": "vieneu:adam", "name": "Adam", "preset_name": "Adam", "gender": "male", "hot": False, "description": "Nam · Nam · Giọng đọc tự nhiên"},
    {"id": "vieneu:quoc-tuan", "name": "Quốc Tuấn", "preset_name": "Quốc Tuấn", "gender": "male", "hot": False, "description": "Nam · Bắc · Phong cách tự nhiên"},
]

_PRESET_BY_ID: dict[str, dict[str, Any]] = {v["id"]: v for v in PRESET_VOICES}

_lock = threading.Lock()
_infer_lock = threading.Lock()
_model: Any = None
_model_key: tuple[str, str] | None = None


# ---- voice catalog -------------------------------------------------------------------------
def preset_voices() -> list[dict[str, Any]]:
    return [
        {
            "id": v["id"],
            "name": v["name"],
            "preset_name": v["preset_name"],
            "provider": "vieneu",
            "locale": "vi-VN",
            "lang": "vi",
            "gender": v["gender"],
            "hot": v["hot"],
            "emoji": "🦜",
            "description": v["description"],
        }
        for v in PRESET_VOICES
    ]


def resolve_preset_name(voice_id: str) -> str:
    item = _PRESET_BY_ID.get(voice_id)
    if not item:
        raise ValueError(f"Giọng VieNeu không tồn tại: {voice_id}")
    return item["preset_name"]


# ---- availability / hardware detection -----------------------------------------------------
def _can_import(mod_name: str) -> bool:
    try:
        __import__(mod_name)
        return True
    except Exception:
        return False


def vieneu_installed() -> bool:
    return _can_import("vieneu")


def onnx_deps_installed() -> bool:
    return all(_can_import(m) for m in ("onnxruntime", "soundfile", "soxr", "kaldi_native_fbank", "sea_g2p", "tokenizers"))


def pytorch_deps_installed() -> bool:
    return all(_can_import(m) for m in ("transformers", "safetensors"))


def nvidia_info() -> dict[str, Any]:
    """Detect NVIDIA GPU via torch.cuda or `nvidia-smi`."""
    from . import clone

    ti = clone.torch_info()
    drv = clone.nvidia_driver_cuda()
    name: str | None = ti.get("device_name") if ti.get("cuda") else None
    if not name and drv is not None:
        try:
            out = procs.run_hidden(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                timeout=5,
            ).stdout.strip().splitlines()
            if out:
                name = out[0].strip() or None
        except Exception:
            name = None
    present = bool(ti.get("cuda")) or drv is not None or bool(name)
    cuda_supported = bool(ti.get("cuda")) or (drv is not None and drv >= 11.8)
    return {
        "present": present,
        "cuda_driver": drv,
        "name": name,
        "cuda_supported": cuda_supported,
    }


def recommended_backend(pref: str | None = None) -> str:
    """Backend the installer should set up given settings + detected hardware."""
    p = (pref or settings.get("vieneu_backend", "auto") or "auto").lower()
    if p == "onnx":
        return "onnx"
    if p == "pytorch":
        return "pytorch"
    return "pytorch" if nvidia_info()["cuda_supported"] else "onnx"


def resolve_backend(pref: str | None = None) -> str:
    """Backend to execute right now (falls back to ONNX in auto mode if CUDA torch isn't ready)."""
    from . import clone

    p = (pref or settings.get("vieneu_backend", "auto") or "auto").lower()
    if p == "onnx":
        return "onnx"
    if p == "pytorch":
        return "pytorch"
    ti = clone.torch_info()
    if ti.get("cuda") and pytorch_deps_installed():
        return "pytorch"
    return "onnx"


def _onnx_subfolder(precision: str | None = None) -> str:
    prec = (precision or settings.get("vieneu_precision", "fp32") or "fp32").lower()
    return "onnx_int8" if prec == "int8" else "onnx_update"


def models_ready(backend: str | None = None, precision: str | None = None) -> bool:
    be = backend or resolve_backend()
    cloning_ok = all((VIENEU_MODELS_DIR / fn).is_file() for fn in _CLONING_FILES)
    if not cloning_ok:
        return False
    if be == "pytorch":
        upd = VIENEU_MODELS_DIR / "update"
        weights_ok = (upd / "model.safetensors").is_file() and (upd / "config.json").is_file()
        return weights_ok and _CODEC_PYTORCH_MARKER.is_file()
    sub = VIENEU_MODELS_DIR / _onnx_subfolder(precision)
    graphs_ok = all((sub / fn).is_file() for fn in _ONNX_GRAPH_FILES)
    return graphs_ok and _CODEC_ONNX_MARKER.is_file()


def status() -> dict[str, Any]:
    from . import clone

    pref = (settings.get("vieneu_backend", "auto") or "auto").lower()
    prec = (settings.get("vieneu_precision", "fp32") or "fp32").lower()
    ti = clone.torch_info()
    nv = nvidia_info()
    rec = recommended_backend(pref)
    active = resolve_backend(pref)
    v_ok = vieneu_installed()
    onnx_ok = v_ok and onnx_deps_installed()
    pt_ok = v_ok and bool(ti.get("installed")) and bool(ti.get("cuda")) and pytorch_deps_installed()
    installed = pt_ok if active == "pytorch" else onnx_ok
    m_ready = models_ready(active, prec)
    dev = "cuda" if active == "pytorch" and ti.get("cuda") else "cpu"

    if installed and m_ready:
        if active == "pytorch":
            msg = f"Sẵn sàng · PyTorch CUDA ({nv.get('name') or ti.get('device_name') or 'GPU'})"
        else:
            extra = ""
            if pref == "auto" and nv["cuda_supported"]:
                extra = " · Phát hiện GPU NVIDIA nhưng PyTorch CUDA chưa sẵn sàng"
            msg = f"Sẵn sàng · ONNX CPU ({prec.upper()}){extra}"
    elif not installed:
        if rec == "pytorch":
            if nv["present"]:
                gpu_label = nv.get("name") or "NVIDIA GPU"
                msg = f"Chưa cài VieNeu-TTS · Phát hiện {gpu_label} → sẽ cài PyTorch CUDA"
            else:
                msg = "Chưa cài PyTorch CUDA / transformers / VieNeu-TTS"
        else:
            msg = "Chưa cài VieNeu-TTS (ONNX CPU, không cần PyTorch)"
    else:
        msg = f"Đã cài gói VieNeu — chưa tải model ({active.upper()})"

    return {
        "installed": installed,
        "models_ready": m_ready,
        "backend": active,
        "recommended_backend": rec,
        "configured_backend": pref,
        "precision": prec,
        "device": dev,
        "nvidia": nv,
        "torch": ti,
        "pytorch_ready": pt_ok,
        "onnx_ready": onnx_ok,
        "license": LICENSE_NOTE,
        "message": msg,
    }


# ---- download / install --------------------------------------------------------------------
def download(
    backend: str | None = None,
    precision: str | None = None,
    progress: Callable[[float, str], None] | None = None,
) -> None:
    from huggingface_hub import hf_hub_download, snapshot_download

    be = backend or recommended_backend()
    prec = (precision or settings.get("vieneu_precision", "fp32") or "fp32").lower()
    VIENEU_MODELS_DIR.mkdir(parents=True, exist_ok=True)

    if progress:
        progress(0.05, "Đang tải encoder & bộ khử nhiễu VieNeu…")
    for fn in _CLONING_FILES:
        hf_hub_download(REPO, fn, local_dir=str(VIENEU_MODELS_DIR))

    if be == "pytorch":
        if progress:
            progress(0.25, "Đang tải model VieNeu-TTS v3 Turbo (PyTorch)…")
        for i, fn in enumerate(_PYTORCH_FILES, 1):
            hf_hub_download(REPO, fn, subfolder="update", local_dir=str(VIENEU_MODELS_DIR))
            if progress:
                progress(0.25 + 0.45 * (i / len(_PYTORCH_FILES)), f"Đang tải {fn}…")
        if progress:
            progress(0.75, "Đang tải codec MOSS-Audio-Tokenizer-Nano…")
        snapshot_download(CODEC_PYTORCH_REPO)
        _CODEC_PYTORCH_MARKER.write_text("ok", encoding="utf-8")
    else:
        sub = _onnx_subfolder(prec)
        if progress:
            progress(0.2, f"Đang tải model VieNeu-TTS v3 Turbo ({sub})…")
        for i, fn in enumerate(_ONNX_GRAPH_FILES, 1):
            hf_hub_download(REPO, fn, subfolder=sub, local_dir=str(VIENEU_MODELS_DIR))
            if progress:
                progress(0.2 + 0.4 * (i / len(_ONNX_GRAPH_FILES)), f"Đang tải {fn}…")
        if progress:
            progress(0.65, "Đang tải codec MOSS ONNX…")
        for i, fn in enumerate(_CODEC_ONNX_FILES, 1):
            hf_hub_download(CODEC_ONNX_REPO, fn)
            if progress:
                progress(0.65 + 0.3 * (i / len(_CODEC_ONNX_FILES)), f"Đang tải {fn}…")
        _CODEC_ONNX_MARKER.write_text("ok", encoding="utf-8")

    if progress:
        progress(1.0, "Model VieNeu-TTS v3 Turbo sẵn sàng")


def install(
    progress: Callable[[float, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    """Install VieNeu-TTS v3 Turbo without `gradio`.

    On NVIDIA machines with `vieneu_backend == "auto"` (or explicit `"pytorch"`), installs
    CUDA PyTorch + `transformers` + `safetensors` first so batched GPU inference works immediately.
    """
    from . import clone

    target = recommended_backend()
    prec = (settings.get("vieneu_precision", "fp32") or "fp32").lower()
    nv = nvidia_info()
    ti = clone.torch_info()

    procs.run_hidden([sys.executable, "-m", "ensurepip", "--upgrade"])

    if target == "pytorch":
        need_torch = not ti.get("installed") or (nv["cuda_supported"] and not ti.get("cuda"))
        if need_torch:
            idx = clone._torch_index()  # noqa: SLF001
            pkgs = ["torch", "torchaudio"]
            if idx.endswith("cu118"):
                pkgs = ["torch==2.7.1", "torchaudio==2.7.1"]
            if progress:
                progress(0.03, f"Phát hiện GPU NVIDIA — đang cài PyTorch ({'CUDA' if 'cu1' in idx else 'CPU'})…")
            clone._pip([*pkgs, "--index-url", idx], progress, 0.03, 0.37, "Cài PyTorch CUDA", should_cancel)  # noqa: SLF001
        if not pytorch_deps_installed():
            clone._pip(PYTORCH_EXTRA_DEPS, progress, 0.40, 0.12, "Cài transformers & safetensors", should_cancel)  # noqa: SLF001

    if progress:
        progress(0.52 if target == "pytorch" else 0.05, "Đang cài phụ thuộc lõi VieNeu (không cài gradio)…")
    clone._pip(CORE_DEPS, progress, 0.52 if target == "pytorch" else 0.05, 0.18 if target == "pytorch" else 0.40,  # noqa: SLF001
               "Cài phụ thuộc VieNeu", should_cancel)
    clone._pip(["--no-deps", "vieneu>=3.9.0"], progress, 0.70 if target == "pytorch" else 0.45,  # noqa: SLF001
               0.05, "Cài SDK vieneu", should_cancel)

    dl_base = 0.75 if target == "pytorch" else 0.50
    download(
        backend=target,
        precision=prec,
        progress=(lambda v, m="": progress(dl_base + (1.0 - dl_base) * v, m)) if progress else None,
    )


# ---- model singleton & synthesis -----------------------------------------------------------
def reset_model() -> None:
    global _model, _model_key
    with _lock:
        _model = None
        _model_key = None


def _get(backend: str | None = None, precision: str | None = None):
    global _model, _model_key
    from . import clone

    be = backend or resolve_backend()
    prec = (precision or settings.get("vieneu_precision", "fp32") or "fp32").lower()
    if be == "pytorch":
        ti = clone.torch_info()
        if not ti.get("installed") or not pytorch_deps_installed():
            raise RuntimeError(
                "Chưa cài PyTorch CUDA / transformers / safetensors cho VieNeu-TTS. "
                "Vào Clone giọng → Cài đặt VieNeu-TTS v3 Turbo hoặc chuyển backend sang ONNX."
            )
    key = (be, prec if be == "onnx" else "pytorch")
    with _lock:
        if _model is None or _model_key != key:
            if not vieneu_installed():
                raise RuntimeError("Chưa cài VieNeu-TTS (vào Clone giọng → Cài đặt VieNeu-TTS v3 Turbo).")
            if not models_ready(be, prec):
                raise RuntimeError(
                    f"Model VieNeu-TTS ({be.upper()}) chưa tải xong. "
                    "Vào Clone giọng → Cài đặt VieNeu-TTS v3 Turbo."
                )
            from vieneu.v3turbo import V3TurboVieNeuTTS  # type: ignore

            if be == "pytorch":
                dev = "cuda" if clone.torch_info().get("cuda") else "cpu"
                log.info("loading VieNeu-TTS v3 Turbo (pytorch, %s)", dev)
                _model = V3TurboVieNeuTTS(
                    backbone_repo=str(VIENEU_MODELS_DIR),
                    model_subfolder="update",
                    moss_tokenizer=CODEC_PYTORCH_REPO,
                    backend="pytorch",
                    device=dev,
                )
            else:
                sub = _onnx_subfolder(prec)
                log.info("loading VieNeu-TTS v3 Turbo (onnx, %s)", sub)
                _model = V3TurboVieNeuTTS(
                    backbone_repo=str(VIENEU_MODELS_DIR),
                    backend="onnx",
                    device="cpu",
                    precision=prec,
                    onnx_dir=str(VIENEU_MODELS_DIR / sub),
                )
            _model_key = key
        return _model


def _write_wav(wav: Any, out: Path, sr: int = SAMPLE_RATE) -> Path:
    import numpy as np

    arr = np.asarray(wav, dtype=np.float32).reshape(-1)
    arr = np.clip(arr, -1.0, 1.0)
    pcm = (arr * 32767.0).astype("<i2")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out


def _ref_cache_path(pid: str) -> Path:
    return PROFILES_DIR / pid / "vieneu_ref.npz"


def prepare_profile_ref(pid: str, ref_wav: Path, denoise: bool = True) -> dict[str, Any]:
    """Encode and cache a clone profile's speaker embedding + reference codes safely."""
    import numpy as np

    stat = ref_wav.stat()
    mtime = float(stat.st_mtime)
    size = int(stat.st_size)
    cache = _ref_cache_path(pid)
    if cache.is_file():
        try:
            with np.load(cache, allow_pickle=False) as z:
                if float(z["ref_mtime"]) == mtime and int(z["ref_size"]) == size:
                    return {
                        "speaker_emb": z["speaker_emb"].copy(),
                        "codes": z["codes"].copy(),
                    }
        except Exception as exc:  # noqa: BLE001
            log.warning("invalid vieneu ref cache for %s, re-encoding: %s", pid, exc)

    with _infer_lock:
        m = _get()
        emb, codes = m.encode_reference(str(ref_wav), denoise=denoise)

    emb_arr = np.asarray(emb, dtype=np.float32)
    codes_arr = np.asarray(codes, dtype=np.int64)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        cache,
        speaker_emb=emb_arr,
        codes=codes_arr,
        ref_mtime=np.asarray(mtime, dtype=np.float64),
        ref_size=np.asarray(size, dtype=np.int64),
    )
    return {"speaker_emb": emb_arr, "codes": codes_arr}


def synth_preset(text: str, voice_id: str, out: Path) -> Path:
    preset_name = resolve_preset_name(voice_id)
    with _infer_lock:
        m = _get()
        wav = m.infer(text, voice=preset_name)
    return _write_wav(wav, out, SAMPLE_RATE)


def synth_clone(text: str, profile: dict[str, Any], out: Path) -> Path:
    voice_dict = prepare_profile_ref(profile["id"], Path(profile["ref_path"]))
    with _infer_lock:
        m = _get()
        wav = m.infer(text, voice=voice_dict)
    return _write_wav(wav, out, SAMPLE_RATE)


def synth_batch_preset(texts: list[str], voice_id: str, outs: list[Path]) -> list[Path]:
    if len(texts) != len(outs):
        raise ValueError("texts và outs phải cùng độ dài")
    preset_name = resolve_preset_name(voice_id)
    with _infer_lock:
        m = _get()
        if getattr(m, "backend", "onnx") == "pytorch" and len(texts) > 1:
            wavs = m.infer_batch(texts, voice=preset_name)
        else:
            wavs = [m.infer(t, voice=preset_name) for t in texts]
    return [_write_wav(w, p, SAMPLE_RATE) for w, p in zip(wavs, outs, strict=True)]


def synth_batch_clone(texts: list[str], profile: dict[str, Any], outs: list[Path]) -> list[Path]:
    if len(texts) != len(outs):
        raise ValueError("texts và outs phải cùng độ dài")
    voice_dict = prepare_profile_ref(profile["id"], Path(profile["ref_path"]))
    with _infer_lock:
        m = _get()
        if getattr(m, "backend", "onnx") == "pytorch" and len(texts) > 1:
            wavs = m.infer_batch(texts, voice=voice_dict)
        else:
            wavs = [m.infer(t, voice=voice_dict) for t in texts]
    return [_write_wav(w, p, SAMPLE_RATE) for w, p in zip(wavs, outs, strict=True)]


def synth_lab(
    text: str,
    out: Path,
    *,
    voice_id: str | None = None,
    profile: dict[str, Any] | None = None,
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
) -> dict[str, Any]:
    """Experimental single-utterance synthesis exposing full VieNeu v3 Turbo sampling controls."""
    import random
    import time

    import numpy as np

    seed_used = int(seed) if seed is not None else random.randint(1, 2_147_483_647)

    if profile is not None:
        if denoise:
            voice_arg: Any = prepare_profile_ref(profile["id"], Path(profile["ref_path"]), denoise=True)
        else:
            # Do not overwrite the default denoised cache when testing denoise=False.
            with _infer_lock:
                m_enc = _get()
                emb, codes = m_enc.encode_reference(str(profile["ref_path"]), denoise=False)
            voice_arg = {
                "speaker_emb": np.asarray(emb, dtype=np.float32),
                "codes": np.asarray(codes, dtype=np.int64),
            }
    else:
        voice_arg = resolve_preset_name(voice_id or "vieneu:ngoc-huyen")

    with _infer_lock:
        m = _get()
        random.seed(seed_used)
        np.random.seed(seed_used % (2**32 - 1))
        torch_mod = sys.modules.get("torch")
        if torch_mod is not None:
            try:
                torch_mod.manual_seed(seed_used)
                if torch_mod.cuda.is_available():
                    torch_mod.cuda.manual_seed_all(seed_used)
            except Exception:  # noqa: BLE001
                pass
        t0 = time.perf_counter()
        wav = m.infer(
            text,
            voice=voice_arg,
            denoise=denoise,
            use_ref_codes=use_ref_codes,
            temperature=temperature,
            top_k=top_k,
            top_p=top_p,
            repetition_penalty=repetition_penalty,
            phoneme_dict=phoneme_dict or None,
            text_overrides=text_overrides or None,
            math_mode=math_mode,
        )
        elapsed_sec = time.perf_counter() - t0
        backend_used = str(getattr(m, "backend", resolve_backend()))

    arr = np.asarray(wav, dtype=np.float32).reshape(-1)
    _write_wav(arr, out, SAMPLE_RATE)
    duration_sec = len(arr) / float(SAMPLE_RATE)
    rtf = round(elapsed_sec / max(duration_sec, 1e-3), 4)
    return {
        "path": str(out),
        "sample_rate": SAMPLE_RATE,
        "duration_sec": round(duration_sec, 3),
        "elapsed_ms": round(elapsed_sec * 1000),
        "rtf": rtf,
        "backend_used": backend_used,
        "seed_used": seed_used,
    }


def custom_voices() -> list[dict[str, Any]]:
    """List merged LoRA custom voices registered under `MODELS_DIR/vieneu_custom/`."""
    from . import lora_trainer

    out: list[dict[str, Any]] = []
    for m in lora_trainer.list_custom_models():
        out.append({
            "id": f"vieneu_custom:{m['id']}",
            "name": m.get("name") or m["id"],
            "provider": "vieneu",
            "locale": "vi-VN",
            "lang": "vi",
            "gender": "unknown",
            "hot": False,
            "emoji": "🧪",
            "description": "LoRA Custom · PyTorch/GPU only",
            "backend_requirement": "pytorch_gpu_only",
        })
    return out


def ensure_custom_backend_supported(voice_id: str) -> None:
    """Raise a clear error when a merged LoRA custom voice is invoked on ONNX CPU."""
    if voice_id.startswith("vieneu_custom:") and resolve_backend() != "pytorch":
        raise RuntimeError(
            "Giọng LoRA custom chỉ hỗ trợ backend PyTorch/GPU "
            "(chưa nạp trực tiếp vào đồ thị ONNX CPU của SDK VieNeu)."
        )


