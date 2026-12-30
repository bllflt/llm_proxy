from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status

from app.dependencies import get_current_user
from app.schemas.caption import CaptionRequest
from app.schemas.image import ImageRequest
from app.schemas.job import (
    ActiveJobResponse,
    ActiveJobStatus,
    JobResponse,
    JobStatus,
    JobStatusResponse,
    JobType,
)
from app.services.caption_service import process_caption_job
from app.services.gen_image_service import process_image_job
from app.services.job_store import create_job, get_character_active_jobs, get_job

router = APIRouter()


@router.post("/jobs", response_model=JobResponse, tags=["jobs"])
async def create_job_endpoint(
    payload: ImageRequest | CaptionRequest,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(get_current_user),
) -> JobResponse:
    if isinstance(payload, ImageRequest):
        job = await create_job(
            type=JobType.IMAGE,
            character_id=payload.character_id,
            permitted_stories=payload.permitted_stories,
            current_description=payload.current_description,
            created_by=user_id,
        )
        background_tasks.add_task(process_image_job, job.job_id)
    else:
        job = await create_job(
            type=JobType.CAPTION,
            character_id=payload.character_id,
            image_file=payload.image_file,
            current_description=payload.current_description,
            created_by=user_id,
        )
        background_tasks.add_task(process_caption_job, job.job_id)

    return JobResponse(id=job.job_id, status=job.status)


@router.get("/jobs/{job_id}", response_model=JobStatusResponse, tags=["jobs"])
async def get_job_status(
    job_id: str,
    user_id: str = Depends(get_current_user),
) -> JobStatusResponse:
    job = await get_job(job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found")
    if job.created_by != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    return JobStatusResponse(
        id=job.job_id,
        character_id=job.character_id,
        status=job.status,
        result=job.result,
        error=job.error,
    )


@router.get(
    "/characters/{character_id}/active-jobs",
    response_model=list[ActiveJobResponse],
    tags=["jobs"],
)
async def get_active_jobs_for_character(
    character_id: str,
    user_id: str = Depends(get_current_user),
) -> list[ActiveJobResponse]:
    """Return the current user's active jobs for a character."""
    indexed_jobs = await get_character_active_jobs(character_id)
    active_jobs = []
    for job_id in indexed_jobs.values():
        job = await get_job(job_id)
        if (
            job is None
            or job.character_id != character_id
            or job.created_by != user_id
            or job.status not in (JobStatus.pending, JobStatus.processing)
        ):
            continue

        status = (
            ActiveJobStatus.running
            if job.status == JobStatus.processing
            else ActiveJobStatus.pending
        )
        active_jobs.append(ActiveJobResponse(id=job.job_id, type=job.type, status=status))

    return active_jobs
