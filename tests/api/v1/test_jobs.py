import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("payload", "job_type", "processor"),
    [
        (
            {
                "character_id": "character_123",
                "permitted_stories": ["story_123"],
                "current_description": "An existing description.",
            },
            "image",
            "process_image_job",
        ),
        (
            {
                "character_id": "character_456",
                "image_file": "tests/fixtures/sample.png",
                "current_description": "An existing description.",
            },
            "caption",
            "process_caption_job",
        ),
    ],
)
def test_create_job_returns_pending_and_dispatches_correct_processor(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    payload: dict[str, object],
    job_type: str,
    processor: str,
) -> None:
    processed_job_ids: list[str] = []

    async def record_processed_job(job_id: str) -> None:
        processed_job_ids.append(job_id)

    monkeypatch.setattr(f"app.api.v1.endpoints.jobs.{processor}", record_processed_job)
    mock_client = AsyncMock()
    monkeypatch.setattr("app.services.job_store.client", mock_client)

    response = client.post("/api/v1/jobs", json=payload, headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "pending"
    assert "id" in data
    assert "job_id" not in data
    assert processed_job_ids == [data["id"]]
    saved_job = json.loads(mock_client.set.call_args.args[1])
    assert saved_job["type"] == job_type


def test_get_job_status(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.job import CaptionJobData, JobStatus

    job = CaptionJobData(
        job_id="job_123",
        character_id="character_123",
        image_file="tests/fixtures/sample.png",
        created_by="test_user_123",
        status=JobStatus.completed,
        result={"state": "Conflict"},
    )
    monkeypatch.setattr("app.api.v1.endpoints.jobs.get_job", AsyncMock(return_value=job))

    response = client.get("/api/v1/jobs/job_123", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == {
        "id": "job_123",
        "character_id": "character_123",
        "status": "completed",
        "result": {"state": "Conflict"},
        "error": None,
    }


def test_job_endpoints_require_auth(client: TestClient) -> None:
    response = client.post(
        "/api/v1/jobs",
        json={"character_id": "character_123", "image_file": "foo.png"},
    )
    assert response.status_code == 401

    response = client.get("/api/v1/jobs/job_123")
    assert response.status_code == 401
