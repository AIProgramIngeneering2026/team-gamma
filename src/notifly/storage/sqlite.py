"""SQLite JobRepository with numbered SQL migrations."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from notifly.domain.job import Job, JobStatus
from notifly.storage.memory import IdempotencyConflictError

# Default location of migration files relative to this package's project root
_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"


class SqliteJobRepository:
    def __init__(self, db_path: str | Path = ":memory:", migrations_dir: Path | None = None):
        self.db_path = str(db_path)
        self.migrations_dir = Path(migrations_dir) if migrations_dir else _MIGRATIONS_DIR
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")

    # ------------------------------------------------------------------
    # Migrations
    # ------------------------------------------------------------------

    def apply_migrations(self) -> list[int]:
        """Apply all pending numbered *.sql migrations. Returns applied versions."""
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        self._conn.commit()

        applied = {
            row[0]
            for row in self._conn.execute("SELECT version FROM schema_migrations").fetchall()
        }

        files = sorted(self.migrations_dir.glob("*.sql"))
        newly: list[int] = []
        for path in files:
            # expect names like 001_init.sql
            version = int(path.name.split("_", 1)[0])
            if version in applied:
                continue
            sql = path.read_text(encoding="utf-8")
            self._conn.executescript(sql)
            self._conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version) VALUES (?)",
                (version,),
            )
            self._conn.commit()
            newly.append(version)
        return newly

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Mapping
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> Job:
        job = Job(
            channel=row["channel"],
            recipient=row["recipient"],
            payload=json.loads(row["payload"]),
            job_id=row["id"],
            metadata=json.loads(row["metadata"] or "{}"),
        )
        job.status = JobStatus(row["status"])
        job.error = row["error"]
        return job

    # ------------------------------------------------------------------
    # JobRepository
    # ------------------------------------------------------------------

    def save(self, job: Job) -> None:
        self._conn.execute(
            """
            INSERT INTO jobs (id, channel, recipient, payload, metadata, status, error, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
                channel=excluded.channel,
                recipient=excluded.recipient,
                payload=excluded.payload,
                metadata=excluded.metadata,
                status=excluded.status,
                error=excluded.error,
                updated_at=datetime('now')
            """,
            (
                job.id,
                job.channel,
                job.recipient,
                json.dumps(job.payload, ensure_ascii=False),
                json.dumps(job.metadata, ensure_ascii=False),
                job.status.value,
                job.error,
            ),
        )
        self._conn.commit()

    def get(self, job_id: str) -> Job | None:
        row = self._conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return self._row_to_job(row) if row else None

    def find_by_idempotency_key(self, key: str) -> tuple[Job, dict[str, Any]] | None:
        row = self._conn.execute(
            "SELECT job_id, request_body FROM idempotency_keys WHERE key = ?",
            (key,),
        ).fetchone()
        if not row:
            return None
        job = self.get(row["job_id"])
        if job is None:
            return None
        return job, json.loads(row["request_body"])

    def save_with_idempotency(
        self,
        job: Job,
        idempotency_key: str,
        request_body: dict[str, Any],
    ) -> Job:
        existing = self.find_by_idempotency_key(idempotency_key)
        if existing is not None:
            prev_job, prev_body = existing
            if prev_body == request_body:
                return prev_job
            raise IdempotencyConflictError(idempotency_key)

        # One transaction: job + idempotency key
        try:
            self._conn.execute("BEGIN")
            self._conn.execute(
                """
                INSERT INTO jobs (id, channel, recipient, payload, metadata, status, error)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job.id,
                    job.channel,
                    job.recipient,
                    json.dumps(job.payload, ensure_ascii=False),
                    json.dumps(job.metadata, ensure_ascii=False),
                    job.status.value,
                    job.error,
                ),
            )
            self._conn.execute(
                """
                INSERT INTO idempotency_keys (key, job_id, request_body)
                VALUES (?, ?, ?)
                """,
                (idempotency_key, job.id, json.dumps(request_body, ensure_ascii=False)),
            )
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise
        return job
