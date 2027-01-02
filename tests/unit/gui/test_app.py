"""Unit tests for the GUI HTTP API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from como.gui.app import create_app
from como.gui.store import JobStore
from como.gui.types import BackendStatus


def test_index_and_status(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "como.gui.app.probe_backends",
        lambda: [
            BackendStatus(
                id="self_hosted",
                label="Self-hosted",
                available=True,
                detail="Gemini",
            )
        ],
    )
    monkeypatch.setattr(
        "como.gui.app.probe_backend",
        lambda backend_id: BackendStatus(
            id=backend_id,
            label="Self-hosted",
            available=True,
            detail="Gemini",
        ),
    )
    monkeypatch.setattr(
        "como.gui.app.phoenix_reachable", lambda url=None, timeout=1.5: True
    )
    monkeypatch.setattr(
        "como.gui.app.provider_ready", lambda: (True, "Gemini · gemini-3.8-flash")
    )
    client = TestClient(create_app(cwd=tmp_path, store=JobStore(tmp_path / "jobs")))
    home = client.get("/")
    assert home.status_code == 200
    assert "harness console" in home.text
    assert 'id="model"' in home.text
    assert "<select" in home.text
    assert "User dialog" in home.text
    assert "Tracing" in home.text
    assert 'id="job-id"' in home.text
    assert 'id="job-status"' in home.text
    skills = client.get("/api/skills")
    assert skills.status_code == 200
    names = {row["name"] for row in skills.json()}
    assert {"commit", "review-diff"} <= names
    agents = client.get("/api/agents")
    assert agents.status_code == 200
    assert {row["name"] for row in agents.json()} == {
        "build",
        "code-reviewer",
        "explore",
        "plan",
    }
    assert all(row["description"] for row in skills.json())
    tools = client.get("/api/tools")
    assert tools.status_code == 200
    tool_names = {row["name"] for row in tools.json()}
    assert "read" in tool_names
    assert "bash" in tool_names
    assert all(row["description"] for row in tools.json())
    assert 'id="catalog-tools"' in home.text
    assert 'id="catalog"' in home.text
    assert 'id="catalog-personas"' in home.text
    assert 'id="catalog-demo"' in home.text
    assert 'id="slash-menu"' in home.text
    assert 'id="task-summary"' in home.text
    assert 'id="repo"' not in home.text
    assert 'id="rail-resizer"' in home.text
    assert "tab-provider" not in home.text
    status = client.get("/api/status")
    assert status.status_code == 200
    payload = status.json()
    assert payload["backends"][0]["id"] == "self_hosted"
    assert payload["providers"][0]["id"] == "gemini"
    assert payload["providers"][0]["selected"] is True


def test_create_job_rejects_unavailable_backend(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "como.gui.app.probe_backend",
        lambda backend_id: BackendStatus(
            id=backend_id,
            label="Cloud Run",
            available=False,
            detail="gcloud auth expired — run gcloud auth login",
        ),
    )
    client = TestClient(create_app(cwd=tmp_path, store=JobStore(tmp_path / "jobs")))
    response = client.post("/api/jobs", json={"backend": "cloud_run", "task": "hello"})
    assert response.status_code == 409
    assert "gcloud auth login" in response.json()["detail"]


def test_create_job_starts_runner(tmp_path: Path, monkeypatch) -> None:
    started: list[str] = []

    async def fake_run(store: JobStore, job_id: str, *, cwd: Path) -> None:
        started.append(job_id)
        store.mark_finished(job_id, status="completed", answer="done", exit_code=0)

    monkeypatch.setattr("como.gui.app.run_job", fake_run)
    monkeypatch.setattr(
        "como.gui.app.probe_backend",
        lambda backend_id: BackendStatus(
            id=backend_id,
            label="Self-hosted",
            available=True,
            detail="Gemini",
        ),
    )
    store = JobStore(tmp_path / "jobs")
    client = TestClient(create_app(cwd=tmp_path, store=store))
    response = client.post(
        "/api/jobs", json={"backend": "self_hosted", "task": "hello"}
    )
    assert response.status_code == 200
    job_id = response.json()["id"]
    finished = client.get(f"/api/jobs/{job_id}")
    assert started == [job_id]
    assert finished.json()["status"] == "completed"
    listed = client.get("/api/jobs")
    assert listed.json()[0]["id"] == job_id


def test_create_job_rejects_other_providers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(
        "como.gui.app.probe_backend",
        lambda backend_id: BackendStatus(
            id=backend_id,
            label="Self-hosted",
            available=True,
            detail="Gemini",
        ),
    )
    client = TestClient(create_app(cwd=tmp_path, store=JobStore(tmp_path / "jobs")))
    response = client.post(
        "/api/jobs",
        json={"backend": "self_hosted", "task": "hello", "provider": "openrouter"},
    )
    assert response.status_code == 400
    assert "Gemini only" in response.json()["detail"]
