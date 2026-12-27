"""SQLite persistence for job history and voice profiles."""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    progress REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    params TEXT NOT NULL DEFAULT '{}',
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);

CREATE TABLE IF NOT EXISTS voice_profiles (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    gender TEXT NOT NULL DEFAULT 'female',
    language TEXT NOT NULL DEFAULT 'vi',
    ref_path TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT 'seedvc',
    base_voice TEXT,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    sentences_json TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiment_runs (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    sentence_idx INTEGER NOT NULL,
    sentence_text TEXT NOT NULL,
    engine TEXT NOT NULL,
    voice_ref_id TEXT NOT NULL,
    config_label TEXT NOT NULL DEFAULT '',
    params_json TEXT NOT NULL DEFAULT '{}',
    audio_path TEXT,
    cosine_sim REAL,
    wer REAL,
    cer REAL,
    rtf REAL,
    duration_sec REAL,
    clipping_ratio REAL,
    mos_score INTEGER,
    status TEXT NOT NULL DEFAULT 'queued',
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exp_runs_exp ON experiment_runs(experiment_id);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: Path = DB_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._conn:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.executescript(_SCHEMA)

    # ---- jobs -------------------------------------------------------------
    def insert_job(self, job_id: str, kind: str, params: dict[str, Any]) -> None:
        now = utcnow()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO jobs(id,kind,status,progress,message,params,created_at,updated_at)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (job_id, kind, "queued", 0.0, "", json.dumps(params, ensure_ascii=False), now, now),
            )

    def update_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        if "result" in fields and fields["result"] is not None:
            fields["result"] = json.dumps(fields["result"], ensure_ascii=False)
        fields["updated_at"] = utcnow()
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id)
            )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def list_jobs(self, limit: int = 100, kind: str | None = None) -> list[dict[str, Any]]:
        q = "SELECT * FROM jobs"
        args: tuple[Any, ...] = ()
        if kind:
            q += " WHERE kind=?"
            args = (kind,)
        q += " ORDER BY created_at DESC LIMIT ?"
        with self._lock:
            rows = self._conn.execute(q, (*args, limit)).fetchall()
        return [self._row_to_job(r) for r in rows]

    def fail_orphaned_jobs(self, message: str) -> int:
        """Jobs left queued/running by a previous process can never finish — mark them failed."""
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE jobs SET status='error', message=?, updated_at=? WHERE status IN ('queued','running')",
                (message, utcnow()),
            )
            return cur.rowcount

    def delete_job(self, job_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM jobs WHERE id=?", (job_id,))

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["params"] = json.loads(d.get("params") or "{}")
        d["result"] = json.loads(d["result"]) if d.get("result") else None
        return d

    # ---- voice profiles ---------------------------------------------------
    def insert_profile(self, profile: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO voice_profiles(id,name,gender,language,ref_path,engine,base_voice,notes,created_at)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    profile["id"],
                    profile["name"],
                    profile.get("gender", "female"),
                    profile.get("language", "vi"),
                    profile["ref_path"],
                    profile.get("engine", "seedvc"),
                    profile.get("base_voice"),
                    profile.get("notes", ""),
                    utcnow(),
                ),
            )

    def update_profile(self, profile_id: str, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn:
            self._conn.execute(
                f"UPDATE voice_profiles SET {cols} WHERE id=?", (*fields.values(), profile_id)
            )

    def list_profiles(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM voice_profiles ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_profile(self, profile_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM voice_profiles WHERE id=?", (profile_id,)
            ).fetchone()
        return dict(row) if row else None

    def delete_profile(self, profile_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM voice_profiles WHERE id=?", (profile_id,))

    # ---- experiments (Phase 3) --------------------------------------------
    def create_experiment(self, exp_id: str, name: str, sentences: list[str], notes: str = "") -> dict[str, Any]:
        now = utcnow()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO experiments(id,name,sentences_json,notes,created_at) VALUES(?,?,?,?,?)",
                (exp_id, name, json.dumps(sentences, ensure_ascii=False), notes, now),
            )
        return {"id": exp_id, "name": name, "sentences": sentences, "notes": notes, "created_at": now}

    def list_experiments(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT e.*, "
                "  (SELECT COUNT(*) FROM experiment_runs r WHERE r.experiment_id=e.id) AS total_runs, "
                "  (SELECT COUNT(*) FROM experiment_runs r WHERE r.experiment_id=e.id AND r.status='done') AS done_runs "
                "FROM experiments e ORDER BY e.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for row in rows:
            d = dict(row)
            d["sentences"] = json.loads(d.pop("sentences_json") or "[]")
            out.append(d)
        return out

    def get_experiment(self, exp_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM experiments WHERE id=?", (exp_id,)).fetchone()
            if not row:
                return None
            runs = self._conn.execute(
                "SELECT * FROM experiment_runs WHERE experiment_id=? ORDER BY sentence_idx, created_at, id",
                (exp_id,),
            ).fetchall()
        d = dict(row)
        d["sentences"] = json.loads(d.pop("sentences_json") or "[]")
        d["runs"] = [self._row_to_exp_run(r) for r in runs]
        return d

    def delete_experiment(self, exp_id: str) -> None:
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM experiments WHERE id=?", (exp_id,))

    def insert_experiment_run(self, run: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO experiment_runs("
                "id,experiment_id,sentence_idx,sentence_text,engine,voice_ref_id,config_label,params_json,status,created_at"
                ") VALUES(?,?,?,?,?,?,?,?,?,?)",
                (
                    run["id"],
                    run["experiment_id"],
                    int(run["sentence_idx"]),
                    run["sentence_text"],
                    run["engine"],
                    run["voice_ref_id"],
                    run.get("config_label", ""),
                    json.dumps(run.get("params") or {}, ensure_ascii=False),
                    run.get("status", "queued"),
                    utcnow(),
                ),
            )

    def update_experiment_run(self, run_id: str, **fields: Any) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._lock, self._conn:
            self._conn.execute(f"UPDATE experiment_runs SET {cols} WHERE id=?", (*fields.values(), run_id))

    def set_run_mos(self, exp_id: str, run_id: str, mos_score: int) -> bool:
        if not 1 <= int(mos_score) <= 5:
            raise ValueError("Điểm MOS phải từ 1 đến 5")
        with self._lock, self._conn:
            cur = self._conn.execute(
                "UPDATE experiment_runs SET mos_score=? WHERE id=? AND experiment_id=?",
                (int(mos_score), run_id, exp_id),
            )
            return cur.rowcount > 0

    @staticmethod
    def _row_to_exp_run(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["params"] = json.loads(d.pop("params_json") or "{}")
        return d


db = Database()
