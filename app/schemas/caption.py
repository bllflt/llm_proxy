import typing

from pydantic import BaseModel, Field


class CaptionRequest(BaseModel):
    """Request payload for submitting a caption job."""

    character_id: str = Field(..., min_length=1)
    image_file: str = Field(..., min_length=1)
    current_description: str | None = None


class CaptionJobResult(BaseModel):
    """Caption job result structure."""

    state: typing.Literal["Congruent", "Conflict"]
    explanation: str | None = None
    merge: str | None = None
