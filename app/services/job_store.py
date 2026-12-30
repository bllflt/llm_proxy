import json
from typing import Any, Awaitable, cast
from uuid import uuid4

import redis.asyncio as redis

from app.config import settings
from app.schemas.job import CaptionJobData, ImageJobData, JobDataTypes, JobStatus, JobType
from app.utils import logger

client = redis.Redis.from_url(settings.REDIS_URL)

_REMOVE_ACTIVE_JOB_SCRIPT = """
if redis.call("HGET", KEYS[1], ARGV[1]) == ARGV[2] then
    return redis.call("HDEL", KEYS[1], ARGV[1])
end
return 0
"""


async def _sync_active_job_index(job: JobDataTypes) -> None:
    key = f"character:{job.character_id}:active_jobs"
    field = job.type
    job_key = f"job:{job.job_id}"
    if job.status in (JobStatus.pending, JobStatus.processing):
        await cast(Awaitable[int], client.hset(key, field, job_key))
    else:
        await cast(Awaitable[str], client.eval(_REMOVE_ACTIVE_JOB_SCRIPT, 1, key, field, job_key))


async def create_job(type: JobType, **kwargs: Any) -> JobDataTypes:
    """Create a new caption job in Redis."""
    job_id = str(uuid4())
    if type == JobType.CAPTION:
        job = CaptionJobData(
            type=type,
            job_id=job_id,
            character_id=kwargs["character_id"],
            image_file=kwargs["image_file"],
            current_description=kwargs["current_description"],
            created_by=kwargs["created_by"],
            status=JobStatus.pending,
        )
    elif type == JobType.IMAGE:
        job = ImageJobData(
            type=type,
            job_id=job_id,
            character_id=kwargs["character_id"],
            permitted_stories=kwargs["permitted_stories"],
            current_description=kwargs["current_description"],
            created_by=kwargs["created_by"],
            status=JobStatus.pending,
        )
    else:
        raise ValueError(f"Invalid job type: {type}")

    await client.set(f"job:{job_id}", job.model_dump_json())
    await _sync_active_job_index(job)
    return job


async def get_character_active_jobs(character_id: str) -> dict[str, str]:
    """Retrieve active job IDs indexed for a character."""
    jobs = await cast(Awaitable[dict[Any,Any]], client.hgetall(f"character:{character_id}:active_jobs"))
    return {
        (field.decode("utf-8") if isinstance(field, bytes) else field):
        (job_key.decode("utf-8") if isinstance(job_key, bytes) else job_key).removeprefix("job:")
        for field, job_key in jobs.items()
    }


async def get_job(job_id: str) -> JobDataTypes | None:
    """Retrieve a stored job by ID from Redis."""
    data = await client.get(f"job:{job_id}")
    if data is None:
        return None
    decoded = json.loads(data.decode("utf-8"))
    logger.logger.debug(decoded)
    if decoded["type"] == JobType.CAPTION:
        return CaptionJobData.model_validate_json(data)
    elif decoded["type"] == JobType.IMAGE:
        return ImageJobData.model_validate_json(data)
    else:
        return None


async def update_job_status(job_id: str, status: JobStatus) -> None:
    """Update a job status in Redis."""
    job = await get_job(job_id)
    if job is None:
        return
    job.status = status
    await client.set(f"job:{job_id}", job.model_dump_json())
    await _sync_active_job_index(job)


async def complete_job(job_id: str, result: dict[str, Any]) -> None:
    """Mark a job completed with result data in Redis."""
    job = await get_job(job_id)
    if job is None:
        return
    job.status = JobStatus.completed
    job.result = result
    await client.set(f"job:{job_id}", job.model_dump_json(), ex=60)
    await _sync_active_job_index(job)


async def fail_job(job_id: str, error: str) -> None:
    """Mark a job failed with an error message in Redis."""
    job = await get_job(job_id)
    if job is None:
        return
    job.status = JobStatus.failed
    job.error = error
    await client.set(f"job:{job_id}", job.model_dump_json())
    await _sync_active_job_index(job)
