"""On-disk job store for the GUI. One JSON record + one log file per job."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from como.gui.types import BackendId, JobRecord, JobStatus

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    """Timezone-aware UTC now."""
    return datetime.now(UTC)


class JobStore:
    """Create, update, and list GUI jobs under ``root`` (``.como/gui/jobs``)."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _record_path(self, job_id: str) -> Path:
        return self.root / f"{job_id}.json"

    def log_path(self, job_id: str) -> Path:
        return self.root / f"{job_id}.log"

    def create(
        self,
        *,
        backend: BackendId,
        task: str,
        repo: str | None = None,
        model: str | None = None,
    ) -> JobRecord:
        job = JobRecord(
            id=uuid4().hex[:12],
            backend=backend,
            task=task.strip(),
            repo=(repo or "").strip() or None,
            model=(model or "").strip() or None,
            created_at=utcnow(),
        )
        self.save(job)
        self.log_path(job.id).write_text("", encoding="utf-8")
        return job

    def save(self, job: JobRecord) -> None:
        path = self._record_path(job.id)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(job.model_dump_json(indent=2), encoding="utf-8")
        tmp.replace(path)

    def get(self, job_id: str) -> JobRecord | None:
        path = self._record_path(job_id)
        if not path.is_file():
            return None
        return JobRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def list_jobs(self, limit: int = 50) -> list[JobRecord]:
        records: list[JobRecord] = []
        for path in self.root.glob("*.json"):
            try:
                records.append(
                    JobRecord.model_validate_json(path.read_text(encoding="utf-8"))
                )
            except (OSError, ValueError, json.JSONDecodeError):
                logger.debug("skipping unreadable job record %s", path, exc_info=True)
        records.sort(key=lambda job: job.created_at, reverse=True)
        return records[:limit]

    def append_log(self, job_id: str, text: str) -> None:
        if not text:
            return
        with self.log_path(job_id).open("a", encoding="utf-8") as handle:
            handle.write(text)
            if not text.endswith("\n"):
                handle.write("\n")

    def read_log(self, job_id: str) -> str:
        path = self.log_path(job_id)
        if not path.is_file():
            return ""
        return path.read_text(encoding="utf-8")

    def update(self, job_id: str, **changes: object) -> JobRecord:
        job = self.get(job_id)
        if job is None:
            raise KeyError(job_id)
        updated = job.model_copy(update=changes)
        self.save(updated)
        return updated

    def mark_running(self, job_id: str) -> JobRecord:
        return self.update(job_id, status="running", started_at=utcnow())

    def mark_finished(
        self,
        job_id: str,
        *,
        status: JobStatus,
        answer: str = "",
        error: str | None = None,
        exit_code: int | None = None,
        execution: str | None = None,
        session_id: str | None = None,
        handback: str | None = None,
    ) -> JobRecord:
        changes: dict[str, object] = {
            "status": status,
            "finished_at": utcnow(),
            "answer": answer,
            "error": error,
            "exit_code": exit_code,
        }
        if execution is not None:
            changes["execution"] = execution
        if session_id is not None:
            changes["session_id"] = session_id
        if handback is not None:
            changes["handback"] = handback
        return self.update(job_id, **changes)
