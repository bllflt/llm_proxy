import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient


@pytest.mark.parametrize(
    ("payload", "job_type", "processor", "active_job_field"),
    [
        (
            {
                "character_id": "character_123",
                "permitted_stories": ["story_123"],
                "current_description": "An existing description.",
            },
            "image",
            "process_image_job",
            "image",
        ),
        (
            {
                "character_id": "character_456",
                "image_file": "tests/fixtures/sample.png",
                "current_description": "An existing description.",
            },
            "caption",
            "process_caption_job",
            "caption",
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
    active_job_field: str,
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
    mock_client.hset.assert_awaited_once_with(
        f"character:{payload['character_id']}:active_jobs",
        active_job_field,
        f"job:{data['id']}",
    )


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


def test_complete_job_removes_its_active_index_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.job import ImageJobData, JobStatus
    from app.services import job_store

    job = ImageJobData(
        job_id="job_123",
        character_id="character_123",
        permitted_stories=[],
        created_by="test_user_123",
        status=JobStatus.processing,
    )
    mock_client = AsyncMock()
    monkeypatch.setattr(job_store, "client", mock_client)
    monkeypatch.setattr(job_store, "get_job", AsyncMock(return_value=job))

    asyncio.run(job_store.complete_job(job.job_id, {}))

    mock_client.eval.assert_awaited_once_with(
        job_store._REMOVE_ACTIVE_JOB_SCRIPT,
        1,
        "character:character_123:active_jobs",
        "image",
        "job:job_123",
    )


def test_get_character_active_jobs_decodes_redis_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import job_store

    mock_client = AsyncMock()
    mock_client.hgetall.return_value = {b"image": b"job:123"}
    monkeypatch.setattr(job_store, "client", mock_client)

    jobs = asyncio.run(job_store.get_character_active_jobs("character_123"))

    assert jobs == {"image": "123"}


def test_get_active_jobs_for_character_returns_pending_and_running_jobs(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.schemas.job import CaptionJobData, ImageJobData, JobStatus

    image_job = ImageJobData(
        job_id="job_image",
        character_id="character_123",
        permitted_stories=[],
        created_by="test_user_123",
        status=JobStatus.processing,
    )
    caption_job = CaptionJobData(
        job_id="job_caption",
        character_id="character_123",
        image_file="tests/fixtures/sample.png",
        created_by="test_user_123",
        status=JobStatus.pending,
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_character_active_jobs",
        AsyncMock(return_value={"image": image_job.job_id, "caption": caption_job.job_id}),
    )
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_job",
        AsyncMock(side_effect=[image_job, caption_job]),
    )

    response = client.get(
        "/api/v1/characters/character_123/active-jobs",
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {"id": "job_image", "type": "image", "status": "running"},
        {"id": "job_caption", "type": "caption", "status": "pending"},
    ]


def test_get_active_jobs_for_character_returns_empty_array(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "app.api.v1.endpoints.jobs.get_character_active_jobs",
        AsyncMock(return_value={}),
    )

    response = client.get(
        "/api/v1/characters/character_123/active-jobs",
        headers=auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == []
