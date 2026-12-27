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
