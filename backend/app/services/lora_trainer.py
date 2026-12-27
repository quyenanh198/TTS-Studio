"""LoRA Fine-tuning Studio & Custom Model Registry (Phase 4: CP-4.3, CP-4.4).

- Hardware preflight & VRAM-aware hyperparameter recommendations.
- On-demand `peft` / `accelerate` / `pyarrow` installer (never installs `gradio`).
- Live metric log parser (`step`, `epoch`, `train_loss`, `eval_loss`, `acc_cb0`, `vram_gb`).
- Isolated subprocess runner (`procs.popen_hidden`) with safe stop/checkpoint retention.
- Local Custom Model Registry under `MODELS_DIR/vieneu_custom/` (PyTorch/GPU only).
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import re
import shutil
import sys
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..config import MODELS_DIR, OFFLINE_ERROR_MSG, is_offline_only
from ..jobs import JobContext
from . import dataset, procs, vieneu_tts

log = logging.getLogger(__name__)

CUSTOM_MODELS_DIR = MODELS_DIR / "vieneu_custom"
CUSTOM_MODELS_DIR.mkdir(parents=True, exist_ok=True)

TRAINING_DEPS: list[str] = ["peft>=0.12.0", "accelerate>=0.34.0", "pyarrow>=16.0.0"]
_MODEL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,48}$")

_STEP_RE = re.compile(r"step[:=\s]+(\d+)(?:\s*/\s*(\d+))?", re.IGNORECASE)
_EPOCH_RE = re.compile(r"epoch[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_TRAIN_LOSS_RE = re.compile(r"(?:train_loss|loss)[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_EVAL_LOSS_RE = re.compile(r"eval_loss[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_ACC_CB0_RE = re.compile(r"acc_cb0[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_VRAM_RE = re.compile(r"vram(?:_gb)?[:=\s]+([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


def _utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _has_pkg(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _recommend_for_vram(vram_mb: int | None, has_cuda: bool) -> dict[str, Any]:
    if not has_cuda:
        return {
            "can_train_local": False,
            "tier": "cpu_only",
            "recommended": {"rank": 16, "grad_checkpoint": True, "target_modules": "backbone", "batch_size": 1, "grad_accum": 8, "epochs": 3},
            "advice": (
                "Máy hiện không có GPU NVIDIA/CUDA — không khuyến nghị train LoRA tại chỗ. "
                "Hãy dùng tab Dataset Builder tạo train.parquet và xuất gói .zip để train trên Colab / RunPod / máy GPU."
            ),
        }
    vram_gb = (vram_mb or 0) / 1024.0
    if vram_gb <= 8.5:
        return {
            "can_train_local": True,
            "tier": "gpu_low",
            "recommended": {"rank": 16, "grad_checkpoint": True, "target_modules": "backbone", "batch_size": 1, "grad_accum": 8, "epochs": 3},
            "advice": "GPU ≤ 8 GB VRAM: bật --grad-checkpoint, dùng rank=16 và target=backbone để tránh OOM.",
        }
    if vram_gb <= 16.5:
        return {
            "can_train_local": True,
            "tier": "gpu_mid",
            "recommended": {"rank": 16, "grad_checkpoint": True, "target_modules": "backbone", "batch_size": 2, "grad_accum": 4, "epochs": 3},
            "advice": "GPU 12–16 GB VRAM (điểm ngọt): chạy mượt LoRA r=16 hoặc r=32 trong ~15–35 phút cho 20 phút dữ liệu.",
        }
    return {
        "can_train_local": True,
        "tier": "gpu_high",
        "recommended": {"rank": 32, "grad_checkpoint": False, "target_modules": "all", "batch_size": 4, "grad_accum": 2, "epochs": 3},
        "advice": "GPU ≥ 24 GB VRAM: đủ chạy r=32 và target=all (backbone + acoustic decoder).",
    }


def preflight() -> dict[str, Any]:
    """Return hardware, installed dependency, and VRAM-tuned recommendation report."""
    from . import clone

    nv = vieneu_tts.nvidia_info()
    ti = clone.torch_info()
    vram_mb: int | None = None
    if ti.get("cuda"):
        try:
            import torch  # type: ignore

            vram_mb = int(torch.cuda.get_device_properties(0).total_memory // (1 << 20))
        except Exception:  # noqa: BLE001
            vram_mb = None
    rec = _recommend_for_vram(vram_mb, bool(ti.get("cuda")))
    deps = {
        "peft": _has_pkg("peft"),
        "accelerate": _has_pkg("accelerate"),
        "pyarrow": _has_pkg("pyarrow"),
        "transformers": _has_pkg("transformers"),
        "torch": bool(ti.get("installed")),
    }
    return {
        "nvidia": nv,
        "torch": ti,
        "vram_mb": vram_mb,
        "deps": deps,
        "deps_ready": all(deps[k] for k in ("peft", "accelerate", "pyarrow")),
        "offline_only": is_offline_only(),
        "finetune_script_configured": bool(os.environ.get("VIENEU_FINETUNE_SCRIPT")),
        **rec,
    }


def install_training_deps(
    progress: Callable[[float, str], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> None:
    """Install `peft`, `accelerate`, and `pyarrow` on-demand (excludes `gradio`)."""
    if is_offline_only():
        raise RuntimeError(OFFLINE_ERROR_MSG)
    from . import clone

    procs.run_hidden([sys.executable, "-m", "ensurepip", "--upgrade"])
    if progress:
        progress(0.1, "Đang cài peft, accelerate, pyarrow (không cài gradio)…")
    clone._pip(TRAINING_DEPS, progress, 0.1, 0.85, "Cài phụ thuộc LoRA", should_cancel)
    if progress:
        progress(1.0, "Phụ thuộc huấn luyện LoRA sẵn sàng")


def parse_training_line(line: str) -> dict[str, Any] | None:
    """Parse structured training metrics from stdout lines emitted by `train_lora.py`."""
    if not line:
        return None
    out: dict[str, Any] = {}
    m_step = _STEP_RE.search(line)
    if m_step:
        out["step"] = int(m_step.group(1))
        if m_step.group(2):
            out["total_steps"] = int(m_step.group(2))
    m_ep = _EPOCH_RE.search(line)
    if m_ep:
        out["epoch"] = float(m_ep.group(1))
    m_ev = _EVAL_LOSS_RE.search(line)
    if m_ev:
        out["eval_loss"] = float(m_ev.group(1))
    # Avoid matching `eval_loss` as `train_loss`
    scrubbed = _EVAL_LOSS_RE.sub("", line)
    m_tl = _TRAIN_LOSS_RE.search(scrubbed)
    if m_tl:
        out["train_loss"] = float(m_tl.group(1))
    m_acc = _ACC_CB0_RE.search(line)
    if m_acc:
        out["acc_cb0"] = float(m_acc.group(1))
    m_vram = _VRAM_RE.search(line)
    if m_vram:
        out["vram_gb"] = float(m_vram.group(1))
    return out or None


def run_lora_training_job(ctx: JobContext, ds_id: str, config: dict[str, Any]) -> dict[str, Any]:
    """Run an isolated LoRA fine-tuning subprocess with live metric streaming."""
    pf = preflight()
    if not pf["can_train_local"]:
        raise RuntimeError(pf["advice"])
    if not pf["deps_ready"]:
        raise RuntimeError("Chưa cài đủ peft / accelerate / pyarrow. Bấm 'Cài phụ thuộc train' trước.")

    d = dataset.dataset_dir(ds_id)
    train_pq = d / "train.parquet"
    if not train_pq.is_file():
        raise FileNotFoundError("Chưa có train.parquet. Hãy chạy bước Tiền xử lý CPU trước.")

    script = os.environ.get("VIENEU_FINETUNE_SCRIPT", "").strip()
    if not script or not Path(script).is_file():
        raise RuntimeError(
            "Chưa cấu hình biến môi trường VIENEU_FINETUNE_SCRIPT trỏ tới script train_lora.py của VieNeu-TTS. "
            "Bạn cũng có thể xuất gói train.parquet (.zip) để chạy trực tiếp trên notebook Colab / RunPod."
        )

    run_id = f"lora_{uuid.uuid4().hex[:8]}"
    run_dir = d / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable,
        script,
        "--train-parquet", str(train_pq),
        "--output-dir", str(run_dir),
        "--rank", str(int(config.get("rank", 16))),
        "--epochs", str(int(config.get("epochs", 3))),
        "--lr", str(float(config.get("learning_rate", 2e-4))),
        "--batch-size", str(int(config.get("batch_size", 1))),
        "--grad-accum", str(int(config.get("grad_accum", 4))),
        "--target", str(config.get("target_modules", "backbone")),
    ]
    if config.get("grad_checkpoint", True):
        cmd.append("--grad-checkpoint")

    proc = procs.popen_hidden(cmd)
    history: list[dict[str, Any]] = []
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            if ctx.cancelled:
                proc.terminate()
                break
            parsed = parse_training_line(line)
            if parsed:
                history.append(parsed)
                total = parsed.get("total_steps") or 1
                step = parsed.get("step") or len(history)
                frac = min(0.99, step / max(total, 1))
                parts = []
                if "train_loss" in parsed:
                    parts.append(f"loss={parsed['train_loss']:.3f}")
                if "eval_loss" in parsed:
                    parts.append(f"eval={parsed['eval_loss']:.3f}")
                if "acc_cb0" in parsed:
                    parts.append(f"acc_cb0={parsed['acc_cb0']:.3f}")
                ctx.progress(frac, f"Step {step} · " + " ".join(parts))
        rc = proc.wait(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()

    (run_dir / "metrics_history.json").write_text(json.dumps(history, indent=2), encoding="utf-8")
    if rc != 0 and not ctx.cancelled:
        raise RuntimeError(f"Quá trình train LoRA dừng với mã lỗi {rc}")
    return {"run_id": run_id, "run_dir": str(run_dir), "metrics": history[-1] if history else {}, "history_len": len(history)}


# ---- Custom Model Registry (CP-4.4) -----------------------------------------
def custom_model_dir(model_id: str) -> Path:
    if not _MODEL_ID_RE.fullmatch(model_id or ""):
        raise ValueError("Mã model custom không hợp lệ")
    root = CUSTOM_MODELS_DIR.resolve()
    p = (root / model_id).resolve()
    if not p.is_relative_to(root):
        raise ValueError("Đường dẫn model custom không hợp lệ")
    return p


def register_custom_model(
    model_id: str,
    name: str,
    *,
    dataset_id: str = "",
    base_model: str = vieneu_tts.REPO,
    metrics: dict[str, Any] | None = None,
    voice_json: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create or update a local custom LoRA model manifest under `MODELS_DIR/vieneu_custom/`."""
    d = custom_model_dir(model_id)
    d.mkdir(parents=True, exist_ok=True)
    if voice_json is not None:
        (d / "voices_v3_turbo.json").write_text(
            json.dumps(voice_json, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    manifest = {
        "id": model_id,
        "voice_id": f"vieneu_custom:{model_id}",
        "name": (name or model_id).strip()[:120],
        "dataset_id": dataset_id,
        "base_model": base_model,
        "backend_requirement": "pytorch_gpu_only",
        "metrics": metrics or {},
        "path": str(d),
        "created_at": _utcnow(),
    }
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def list_custom_models() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not CUSTOM_MODELS_DIR.exists():
        return out
    for mp in sorted(CUSTOM_MODELS_DIR.glob("*/manifest.json")):
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            out.append(data)
        except Exception as exc:  # noqa: BLE001
            log.warning("skipping invalid custom model manifest %s: %s", mp, exc)
    out.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return out


def delete_custom_model(model_id: str) -> None:
    d = custom_model_dir(model_id)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
