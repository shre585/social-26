import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
from backend.config import PROJECT_ROOT, settings

_DB_LOCK = threading.Lock()


def get_db_path() -> Path:
    """Resolve SQLite database path inside persistent data directory."""
    raw = (os.getenv("DATABASE_PATH") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p.resolve() if p.is_absolute() else (PROJECT_ROOT / p).resolve()
    return (settings.UPLOAD_DIR / "repurposer.db").resolve()


@contextmanager
def _get_conn() -> Iterator[sqlite3.Connection]:
    db_path = get_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=15.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Initialize SQLite schema (jobs & clips tables) safely."""
    with _DB_LOCK:
        with _get_conn() as conn:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    purpose TEXT DEFAULT 'general',
                    status TEXT NOT NULL,
                    stage TEXT,
                    progress INTEGER DEFAULT 0,
                    message TEXT,
                    ai_provider TEXT,
                    ai_model TEXT,
                    ai_status TEXT,
                    clip_count INTEGER DEFAULT 0,
                    duration REAL DEFAULT 0.0,
                    created_at TEXT,
                    updated_at TEXT,
                    data_json TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS clips (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    clip_id TEXT NOT NULL,
                    topic TEXT,
                    subtopic TEXT,
                    title TEXT,
                    start_sec REAL DEFAULT 0.0,
                    end_sec REAL DEFAULT 0.0,
                    duration REAL DEFAULT 0.0,
                    speed REAL DEFAULT 1.0,
                    score REAL DEFAULT 0.0,
                    preserve_pitch INTEGER DEFAULT 1,
                    UNIQUE(job_id, clip_id),
                    FOREIGN KEY(job_id) REFERENCES jobs(job_id) ON DELETE CASCADE
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_created_at ON jobs(created_at DESC);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_clips_job_id ON clips(job_id);")


def upsert_job(job_id: str, data: Dict[str, Any]) -> None:
    """Insert or update a job and its child clip records inside a single transaction."""
    clips = data.get("clips") or []
    cfg = data.get("pipeline_config") or {}
    meta = data.get("metadata") or {}
    serialized = json.dumps(data, ensure_ascii=False)

    with _DB_LOCK:
        with _get_conn() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, filename, kind, purpose, status, stage, progress,
                    message, ai_provider, ai_model, ai_status, clip_count,
                    duration, created_at, updated_at, data_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    filename=excluded.filename,
                    kind=excluded.kind,
                    purpose=excluded.purpose,
                    status=excluded.status,
                    stage=excluded.stage,
                    progress=excluded.progress,
                    message=excluded.message,
                    ai_provider=excluded.ai_provider,
                    ai_model=excluded.ai_model,
                    ai_status=excluded.ai_status,
                    clip_count=excluded.clip_count,
                    duration=excluded.duration,
                    updated_at=excluded.updated_at,
                    data_json=excluded.data_json;
                """,
                (
                    job_id,
                    str(data.get("filename") or ""),
                    str(data.get("kind") or "video"),
                    str(cfg.get("purpose") or "general"),
                    str(data.get("status") or "pending"),
                    str(data.get("stage") or "uploaded"),
                    int(data.get("progress") or 0),
                    str(data.get("message") or ""),
                    data.get("ai_provider"),
                    data.get("ai_model"),
                    data.get("ai_status"),
                    len(clips),
                    float(meta.get("original_duration") or meta.get("duration") or 0.0),
                    data.get("created_at") or "",
                    data.get("updated_at") or "",
                    serialized,
                ),
            )

            conn.execute("DELETE FROM clips WHERE job_id = ?;", (job_id,))
            for clip in clips:
                conn.execute(
                    """
                    INSERT INTO clips (
                        job_id, clip_id, topic, subtopic, title,
                        start_sec, end_sec, duration, speed, score, preserve_pitch
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        job_id,
                        str(clip.get("id") or ""),
                        str(clip.get("topic") or ""),
                        str(clip.get("subtopic") or ""),
                        str(clip.get("title") or ""),
                        float(clip.get("start") or 0.0),
                        float(clip.get("end") or 0.0),
                        float(clip.get("duration") or 0.0),
                        float(clip.get("speed") or 1.0),
                        float(clip.get("score") or 0.0),
                        1 if clip.get("preserve_pitch", True) else 0,
                    ),
                )


def fetch_job(job_id: str) -> Optional[Dict[str, Any]]:
    """Load full job record from SQLite."""
    with _DB_LOCK:
        with _get_conn() as conn:
            row = conn.execute(
                "SELECT data_json FROM jobs WHERE job_id = ?;",
                (job_id,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["data_json"])


def fetch_all_jobs_summary() -> List[Dict[str, Any]]:
    """Return ordered summary list of all jobs for the Dashboard."""
    with _DB_LOCK:
        with _get_conn() as conn:
            rows = conn.execute(
                """
                SELECT job_id, filename, kind, purpose, status, stage, progress,
                       message, ai_provider, ai_model, clip_count, created_at, updated_at
                FROM jobs
                ORDER BY created_at DESC;
                """
            ).fetchall()
            return [dict(r) for r in rows]


def remove_job(job_id: str) -> None:
    """Delete job and cascaded clip records from SQLite."""
    with _DB_LOCK:
        with _get_conn() as conn:
            conn.execute("DELETE FROM jobs WHERE job_id = ?;", (job_id,))


def get_db_stats() -> Dict[str, Any]:
    """Return SQLite engine stats for health diagnostics."""
    with _DB_LOCK:
        with _get_conn() as conn:
            jobs_count = conn.execute("SELECT COUNT(*) FROM jobs;").fetchone()[0]
            clips_count = conn.execute("SELECT COUNT(*) FROM clips;").fetchone()[0]
            return {
                "engine": "sqlite",
                "path": str(get_db_path().name),
                "jobs_count": int(jobs_count),
                "clips_count": int(clips_count),
            }


init_db()
