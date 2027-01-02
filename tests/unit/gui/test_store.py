"""Unit tests for the GUI job store."""

from __future__ import annotations

from pathlib import Path

from como.gui.store import JobStore


def test_create_list_and_log(tmp_path: Path) -> None:
    store = JobStore(tmp_path)
    job = store.create(backend="self_hosted", task="  say hi  ")
    assert job.task == "say hi"
    store.append_log(job.id, "hello")
    store.mark_running(job.id)
    finished = store.mark_finished(job.id, status="completed", answer="hi", exit_code=0)
    assert finished.status == "completed"
    assert store.read_log(job.id) == "hello\n"
    listed = store.list_jobs()
    assert listed[0].id == job.id
    loaded = store.get(job.id)
    assert loaded is not None
    assert loaded.answer == "hi"
