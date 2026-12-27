"""Dataset Curation & LoRA Studio endpoints (Phase 4: CP-4.1 .. CP-4.4)."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..config import CACHE_DIR, OFFLINE_ERROR_MSG, is_offline_only
from ..jobs import JobContext, jobs
from ..services import dataset, evaluator, lora_trainer
from ..services.text import safe_filename

router = APIRouter()
INGEST_UPLOAD_DIR = CACHE_DIR / "dataset_uploads"
INGEST_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


class CreateDatasetBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    notes: str = Field(default="", max_length=500)


class UpdateClipBody(BaseModel):
    text: str | None = None
    included: bool | None = None


class PrepareParquetBody(BaseModel):
    val_ratio: float = Field(default=0.1, ge=0.0, le=0.4)
    seed: int = Field(default=42, ge=0, le=2_147_483_647)


class LoraTrainBody(BaseModel):
    dataset_id: str = Field(min_length=3, max_length=48)
    rank: int = Field(default=16, ge=4, le=128)
    epochs: int = Field(default=3, ge=1, le=30)
    learning_rate: float = Field(default=2e-4, ge=1e-6, le=1e-2)
    batch_size: int = Field(default=1, ge=1, le=16)
    grad_accum: int = Field(default=4, ge=1, le=32)
    grad_checkpoint: bool = True
    target_modules: str = Field(default="backbone", pattern=r"^(backbone|all)$")


class BenchmarkVsZeroshotBody(BaseModel):
    profile_id: str = Field(min_length=1, max_length=64)
    compute_wer: bool = True
    compute_sim: bool = True


# ---- Datasets ----------------------------------------------------------------
@router.get("/datasets")
def list_datasets() -> list[dict[str, Any]]:
    return dataset.list_datasets()


@router.post("/datasets")
def create_dataset(body: CreateDatasetBody) -> dict[str, Any]:
    try:
        return dataset.create_dataset(body.name, body.notes)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/datasets/{ds_id}")
def get_dataset(ds_id: str) -> dict[str, Any]:
    try:
        return dataset.get_dataset(ds_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/datasets/{ds_id}")
def delete_dataset(ds_id: str) -> dict[str, bool]:
    try:
        dataset.delete_dataset(ds_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


@router.post("/datasets/{ds_id}/ingest")
async def ingest_dataset(
    ds_id: str,
    file: UploadFile = File(...),
    separate_vocals: bool = Form(False),
    min_sec: float = Form(3.0),
    max_sec: float = Form(15.0),
) -> dict[str, Any]:
    try:
        dataset.get_dataset(ds_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    name = Path(file.filename or "audio.wav").name
    ext = Path(name).suffix.lower() or ".wav"
    dest = INGEST_UPLOAD_DIR / f"{int(time.time())}_{safe_filename(Path(name).stem)}{ext}"
    with open(dest, "wb") as f:
        shutil.copyfileobj(file.file, f)

    def job(ctx: JobContext) -> dict[str, Any]:
        return dataset.ingest_audio_to_dataset(
            ctx,
            ds_id,
            dest,
            separate_vocals=separate_vocals,
            min_sec=max(1.5, min(min_sec, 10.0)),
            max_sec=max(5.0, min(max_sec, 20.0)),
        )

    return jobs.submit("dataset_ingest", {"title": f"Cắt clip: {name}", "dataset_id": ds_id}, job)


@router.patch("/datasets/{ds_id}/clips/{file_name}")
def patch_clip(ds_id: str, file_name: str, body: UpdateClipBody) -> dict[str, Any]:
    try:
        return dataset.update_clip(ds_id, file_name, text=body.text, included=body.included)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.delete("/datasets/{ds_id}/clips/{file_name}")
def remove_clip(ds_id: str, file_name: str) -> dict[str, Any]:
    try:
        return dataset.delete_clip(ds_id, file_name)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/datasets/{ds_id}/prepare")
def prepare_dataset_parquet(ds_id: str, body: PrepareParquetBody) -> dict[str, Any]:
    try:
        dataset.get_dataset(ds_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    def job(ctx: JobContext) -> dict[str, Any]:
        return dataset.prepare_parquet(ctx, ds_id, val_ratio=body.val_ratio, seed=body.seed)

    return jobs.submit("dataset_prepare", {"title": f"Tiền xử lý Parquet: {ds_id}", "dataset_id": ds_id}, job)


@router.get("/datasets/{ds_id}/export-zip")
def export_dataset_zip(ds_id: str):
    try:
        zp = dataset.export_parquet_zip(ds_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return FileResponse(str(zp), filename=zp.name, media_type="application/zip")


# ---- LoRA Trainer & Custom Model Registry ------------------------------------
@router.get("/lora/preflight")
def lora_preflight() -> dict[str, Any]:
    return lora_trainer.preflight()


@router.post("/lora/install")
def lora_install() -> dict[str, Any]:
    if is_offline_only():
        raise HTTPException(403, OFFLINE_ERROR_MSG)
    active = [j for j in jobs.list(kind="lora_install", limit=5) if j["status"] in ("queued", "running")]
    if active:
        return active[0]

    def job(ctx: JobContext) -> dict[str, Any]:
        lora_trainer.install_training_deps(ctx.progress, should_cancel=lambda: ctx.cancelled)
        return lora_trainer.preflight()

    return jobs.submit("lora_install", {"title": "Cài peft + accelerate + pyarrow"}, job)


@router.post("/lora/train")
def lora_train(body: LoraTrainBody) -> dict[str, Any]:
    pf = lora_trainer.preflight()
    if not pf["can_train_local"]:
        raise HTTPException(400, pf["advice"])

    def job(ctx: JobContext) -> dict[str, Any]:
        return lora_trainer.run_lora_training_job(ctx, body.dataset_id, body.model_dump())

    return jobs.submit("lora_train", {"title": f"Train LoRA: {body.dataset_id}", **body.model_dump()}, job)


@router.get("/lora/models")
def list_lora_models() -> list[dict[str, Any]]:
    return lora_trainer.list_custom_models()


@router.delete("/lora/models/{model_id}")
def delete_lora_model(model_id: str) -> dict[str, bool]:
    try:
        lora_trainer.delete_custom_model(model_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


@router.post("/lora/models/{model_id}/benchmark")
def benchmark_lora_vs_zeroshot(model_id: str, body: BenchmarkVsZeroshotBody) -> dict[str, Any]:
    """1-click Benchmark comparing a Zero-shot clone profile vs a merged LoRA custom model."""
    from ..db import db

    models = {m["id"]: m for m in lora_trainer.list_custom_models()}
    if model_id not in models:
        raise HTTPException(404, "Không tìm thấy model LoRA custom")
    prof = db.get_profile(body.profile_id)
    if not prof:
        raise HTTPException(404, "Không tìm thấy voice profile gốc để so sánh")

    exp_id = evaluator.new_id("exp")
    sentences = list(evaluator.BENCHMARK_VI_DEFAULT[:4])
    exp = db.create_experiment(
        exp_id,
        f"Zero-shot vs LoRA: {models[model_id]['name']}",
        sentences,
        f"So sánh profile {prof['name']} với model custom {model_id}",
    )
    configs = [
        {"label": f"Zero-shot ({prof['name']})", "engine": "vieneu", "voice_ref_id": f"clone:{prof['id']}", "params": {"temperature": 0.8}},
        {"label": f"LoRA ({models[model_id]['name']})", "engine": "vieneu", "voice_ref_id": f"vieneu_custom:{model_id}", "params": {"temperature": 0.8}},
    ]
    run_specs: list[dict[str, Any]] = []
    for s_idx, sent in enumerate(sentences):
        for cfg in configs:
            spec = {
                "id": evaluator.new_id("run"),
                "experiment_id": exp_id,
                "sentence_idx": s_idx,
                "sentence_text": sent,
                "engine": cfg["engine"],
                "voice_ref_id": cfg["voice_ref_id"],
                "config_label": cfg["label"],
                "params": cfg["params"],
                "status": "queued",
            }
            db.insert_experiment_run(spec)
            run_specs.append(spec)

    def job(ctx: JobContext) -> dict[str, Any]:
        return evaluator.run_benchmark_job(ctx, exp_id, run_specs, compute_wer=body.compute_wer, compute_sim=body.compute_sim)

    j = jobs.submit("benchmark", {"title": f"So sánh Zero-shot vs LoRA ({model_id})", "experiment_id": exp_id}, job)
    return {"experiment": exp, "job": j}
