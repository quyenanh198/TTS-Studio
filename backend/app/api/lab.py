"""Voice & G2P Lab endpoints (Phase 2: CP-2.1, CP-2.2)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..services import lab

router = APIRouter()


class PronunciationDictBody(BaseModel):
    text_overrides: dict[str, str] = Field(default_factory=dict)
    phoneme_dict: dict[str, str] = Field(default_factory=dict)


class G2pBody(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    text_overrides: dict[str, str] = Field(default_factory=dict)
    phoneme_dict: dict[str, str] = Field(default_factory=dict)
    math_mode: bool = False
    use_saved_dict: bool = True


class LabSynthBody(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    voice_id: str | None = Field(default=None, max_length=120)
    profile_id: str | None = Field(default=None, max_length=64)
    temperature: float = Field(default=0.8, ge=0.1, le=1.5)
    top_k: int = Field(default=25, ge=1, le=200)
    top_p: float = Field(default=0.95, ge=0.1, le=1.0)
    repetition_penalty: float = Field(default=1.2, ge=1.0, le=2.0)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)
    denoise: bool = True
    use_ref_codes: bool = True
    math_mode: bool = False
    use_saved_dict: bool = True
    text_overrides: dict[str, str] = Field(default_factory=dict)
    phoneme_dict: dict[str, str] = Field(default_factory=dict)


@router.get("/lab/pronunciation-dict")
def get_pronunciation_dict() -> dict[str, dict[str, str]]:
    return lab.load_pronunciation_dict()


@router.put("/lab/pronunciation-dict")
def put_pronunciation_dict(body: PronunciationDictBody) -> dict[str, dict[str, str]]:
    try:
        return lab.save_pronunciation_dict(body.text_overrides, body.phoneme_dict)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/lab/g2p")
def g2p_inspect(body: G2pBody) -> dict[str, Any]:
    try:
        return lab.inspect_g2p(
            body.text,
            text_overrides=body.text_overrides,
            phoneme_dict=body.phoneme_dict,
            math_mode=body.math_mode,
            use_saved_dict=body.use_saved_dict,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/lab/synth")
async def lab_synth(body: LabSynthBody) -> dict[str, Any]:
    try:
        return await run_in_threadpool(
            lab.synthesize_lab,
            text=body.text,
            voice_id=body.voice_id,
            profile_id=body.profile_id,
            temperature=body.temperature,
            top_k=body.top_k,
            top_p=body.top_p,
            repetition_penalty=body.repetition_penalty,
            seed=body.seed,
            denoise=body.denoise,
            use_ref_codes=body.use_ref_codes,
            text_overrides=body.text_overrides,
            phoneme_dict=body.phoneme_dict,
            math_mode=body.math_mode,
            use_saved_dict=body.use_saved_dict,
        )
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


# ---- Clone Benchmark Studio (Phase 3: CP-3.1 .. CP-3.3) --------------------
class BenchmarkConfigIn(BaseModel):
    label: str = Field(default="", max_length=120)
    engine: str = Field(default="vieneu", pattern=r"^(vieneu|f5vi)$")
    voice_ref_id: str = Field(min_length=1, max_length=120)
    params: dict[str, Any] = Field(default_factory=dict)


class CreateExperimentBody(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    sentences: list[str] = Field(min_length=1, max_length=30)
    configs: list[BenchmarkConfigIn] = Field(min_length=1, max_length=12)
    notes: str = Field(default="", max_length=1000)
    compute_wer: bool = True
    compute_sim: bool = True


class MosBody(BaseModel):
    mos_score: int = Field(ge=1, le=5)


@router.get("/lab/benchmark/defaults")
def benchmark_defaults() -> dict[str, list[str]]:
    from ..services import evaluator

    return {"sentences": list(evaluator.BENCHMARK_VI_DEFAULT)}


@router.get("/lab/experiments")
def list_experiments() -> list[dict[str, Any]]:
    from ..db import db

    return db.list_experiments()


@router.post("/lab/experiments")
def create_experiment(body: CreateExperimentBody) -> dict[str, Any]:
    from ..db import db
    from ..jobs import JobContext, jobs
    from ..services import evaluator

    clean_sentences = [s.strip() for s in body.sentences if s and s.strip()]
    if not clean_sentences:
        raise HTTPException(422, "Cần ít nhất 1 câu test hợp lệ")

    exp_id = evaluator.new_id("exp")
    exp = db.create_experiment(exp_id, body.name.strip(), clean_sentences, body.notes.strip())

    run_specs: list[dict[str, Any]] = []
    for s_idx, sent in enumerate(clean_sentences):
        for cfg in body.configs:
            run_id = evaluator.new_id("run")
            label = cfg.label.strip() or f"{cfg.engine}:{cfg.voice_ref_id}"
            spec = {
                "id": run_id,
                "experiment_id": exp_id,
                "sentence_idx": s_idx,
                "sentence_text": sent,
                "engine": cfg.engine,
                "voice_ref_id": cfg.voice_ref_id,
                "config_label": label,
                "params": cfg.params,
                "status": "queued",
            }
            db.insert_experiment_run(spec)
            run_specs.append(spec)

    def job(ctx: JobContext) -> dict[str, Any]:
        return evaluator.run_benchmark_job(
            ctx,
            exp_id,
            run_specs,
            compute_wer=body.compute_wer,
            compute_sim=body.compute_sim,
        )

    j = jobs.submit(
        "benchmark",
        {"title": f"Benchmark: {exp['name']}", "experiment_id": exp_id, "total": len(run_specs)},
        job,
    )
    return {"experiment": exp, "job": j}


@router.get("/lab/experiments/{exp_id}")
def get_experiment(exp_id: str) -> dict[str, Any]:
    from ..db import db
    from ..services import evaluator

    exp = db.get_experiment(exp_id)
    if not exp:
        raise HTTPException(404, "Không tìm thấy thí nghiệm")
    return evaluator.aggregate_experiment(exp)


@router.patch("/lab/experiments/{exp_id}/runs/{run_id}/mos")
def patch_run_mos(exp_id: str, run_id: str, body: MosBody) -> dict[str, Any]:
    from ..db import db

    ok = db.set_run_mos(exp_id, run_id, body.mos_score)
    if not ok:
        raise HTTPException(404, "Không tìm thấy mẫu đánh giá")
    return {"ok": True, "run_id": run_id, "mos_score": body.mos_score}


@router.delete("/lab/experiments/{exp_id}")
def delete_experiment(exp_id: str) -> dict[str, bool]:
    from ..db import db
    from ..services import evaluator

    try:
        evaluator.remove_experiment_dir(exp_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.delete_experiment(exp_id)
    return {"ok": True}


@router.get("/lab/experiments/{exp_id}/export")
def export_experiment(exp_id: str, format: str = "csv"):
    import csv
    import io
    import json as json_mod

    from fastapi.responses import Response

    from ..db import db
    from ..services import evaluator

    exp = db.get_experiment(exp_id)
    if not exp:
        raise HTTPException(404, "Không tìm thấy thí nghiệm")
    agg = evaluator.aggregate_experiment(exp)

    if format == "json":
        payload = json_mod.dumps(agg, indent=2, ensure_ascii=False)
        return Response(
            content=payload,
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{exp_id}.json"'},
        )
    if format != "csv":
        raise HTTPException(422, "format phải là csv hoặc json")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "run_id", "sentence_idx", "sentence_text", "config_label", "engine", "voice_ref_id",
        "cosine_sim", "wer", "cer", "rtf", "duration_sec", "clipping_ratio", "mos_score", "status", "error",
    ])
    for r in agg["runs"]:
        writer.writerow([
            r["id"], r["sentence_idx"], r["sentence_text"], r.get("config_label", ""),
            r["engine"], r["voice_ref_id"], r.get("cosine_sim"), r.get("wer"), r.get("cer"),
            r.get("rtf"), r.get("duration_sec"), r.get("clipping_ratio"), r.get("mos_score"),
            r.get("status"), r.get("error") or "",
        ])
    # UTF-8 BOM so Microsoft Excel renders Vietnamese diacritics properly.
    csv_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{exp_id}.csv"'},
    )

