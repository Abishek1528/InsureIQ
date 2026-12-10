import json
import logging
import os
import sqlite3
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from ingestion import ingest_policy

logger = logging.getLogger("IngestionJobs")

JOB_DB_PATH = os.getenv(
    "INGESTION_JOBS_DB",
    str(Path(__file__).with_name("ingestion_jobs.sqlite3")),
)
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="policy-ingestion")
_db_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    connection = sqlite3.connect(JOB_DB_PATH, timeout=30)
    connection.row_factory = sqlite3.Row
    return connection


def _initialize_db() -> None:
    Path(JOB_DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    with _connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS ingestion_jobs (
                id TEXT PRIMARY KEY,
                file_name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                metadata TEXT NOT NULL,
                status TEXT NOT NULL,
                pages_processed INTEGER NOT NULL DEFAULT 0,
                total_pages INTEGER NOT NULL DEFAULT 0,
                chunks_embedded INTEGER NOT NULL DEFAULT 0,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )


def _update_job(job_id: str, **fields: Any) -> None:
    fields["updated_at"] = datetime.now(timezone.utc).isoformat()
    assignments = ", ".join(f"{key} = ?" for key in fields)
    with _db_lock, _connect() as connection:
        connection.execute(
            f"UPDATE ingestion_jobs SET {assignments} WHERE id = ?",
            (*fields.values(), job_id),
        )


def _run_job(job_id: str, file_path: str, metadata: Dict[str, Any]) -> None:
    _update_job(job_id, status="running", error=None)

    def update_progress(progress: Dict[str, int]) -> None:
        _update_job(job_id, **progress)

    try:
        ingest_policy(file_path, metadata, progress_callback=update_progress)
        _update_job(job_id, status="completed", error=None)
    except Exception as error:
        logger.exception("Ingestion job %s failed", job_id)
        _update_job(job_id, status="failed", error=str(error))


def _enqueue(job_id: str, file_path: str, metadata: Dict[str, Any]) -> None:
    _executor.submit(_run_job, job_id, file_path, metadata)


def create_ingestion_job(file_path: str, metadata: Dict[str, Any]) -> Dict[str, Any]:
    path = Path(file_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Uploaded file not found: {path}")

    job_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()
    with _db_lock, _connect() as connection:
        connection.execute(
            """
            INSERT INTO ingestion_jobs
                (id, file_name, file_path, metadata, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'queued', ?, ?)
            """,
            (job_id, path.name, str(path), json.dumps(metadata), now, now),
        )
    _enqueue(job_id, str(path), metadata)
    return get_ingestion_job(job_id) or {"id": job_id, "status": "queued"}


def get_ingestion_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _connect() as connection:
        row = connection.execute(
            """
            SELECT id, file_name, status, pages_processed, total_pages,
                   chunks_embedded, error, created_at, updated_at
            FROM ingestion_jobs WHERE id = ?
            """,
            (job_id,),
        ).fetchone()
    return dict(row) if row else None


def _resume_pending_jobs() -> None:
    with _db_lock, _connect() as connection:
        rows = connection.execute(
            """
            SELECT id, file_path, metadata FROM ingestion_jobs
            WHERE status IN ('queued', 'running')
            """
        ).fetchall()
        for row in rows:
            file_path = Path(row["file_path"])
            if not file_path.is_file():
                connection.execute(
                    """
                    UPDATE ingestion_jobs
                    SET status = 'failed', error = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        f"Uploaded file missing during recovery: {file_path}",
                        datetime.now(timezone.utc).isoformat(),
                        row["id"],
                    ),
                )
                continue
            connection.execute(
                """
                UPDATE ingestion_jobs SET status = 'queued', error = NULL, updated_at = ?
                WHERE id = ?
                """,
                (datetime.now(timezone.utc).isoformat(), row["id"]),
            )
            _enqueue(row["id"], str(file_path), json.loads(row["metadata"]))


_initialize_db()
_resume_pending_jobs()
