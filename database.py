import sqlite3
import logging
from datetime import datetime

logger = logging.getLogger(__name__)
DB_FILE = "jobs.db"


def _connect():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist. Safe to call on every run."""
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS seen_jobs (
                job_id      TEXT PRIMARY KEY,
                job_title   TEXT,
                job_url     TEXT,
                score       INTEGER DEFAULT 0,
                emailed     INTEGER DEFAULT 0,
                scraped_at  TEXT
            )
        """)
        conn.commit()
    logger.debug("Database initialised.")


def is_seen(job_id: str) -> bool:
    """Return True if this job has already been processed."""
    with _connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM seen_jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
    return row is not None


def mark_seen(job_id: str, job_title: str, job_url: str,
              score: int, emailed: bool):
    """Insert a job record. Silently ignores duplicates (INSERT OR IGNORE)."""
    with _connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO seen_jobs
               (job_id, job_title, job_url, score, emailed, scraped_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (job_id, job_title, job_url, score,
             1 if emailed else 0, datetime.now().isoformat())
        )
        conn.commit()


def set_emailed(job_id: str):
    """Mark a job as emailed after the fact (e.g. if email was delayed)."""
    with _connect() as conn:
        conn.execute(
            "UPDATE seen_jobs SET emailed = 1 WHERE job_id = ?", (job_id,)
        )
        conn.commit()


def get_stats() -> dict:
    with _connect() as conn:
        total   = conn.execute("SELECT COUNT(*) FROM seen_jobs").fetchone()[0]
        emailed = conn.execute(
            "SELECT COUNT(*) FROM seen_jobs WHERE emailed = 1"
        ).fetchone()[0]
    return {"total_seen": total, "total_emailed": emailed}
