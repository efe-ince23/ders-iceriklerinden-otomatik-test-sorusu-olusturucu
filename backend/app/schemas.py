"""Pydantic schemas for the Dersmatik API."""

from typing import Literal
from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Health check response model."""

    status: Literal["ok"]
    service: str
    version: str
    database: Literal["connected", "disconnected"] = "disconnected"
    vector_store: Literal["connected", "disconnected", "unknown"] = "unknown"


class FileMetadata(BaseModel):
    """Metadata of an uploaded course material file."""

    file_id: str
    filename: str
    extension: str
    size_bytes: int = Field(ge=1)
    content_type: str | None = None
    uploaded_at: str
    unit_count: int = Field(default=0, ge=0)
    unit_label: str = "bölüm"
    character_count: int = Field(default=0, ge=0)


class FileUploadResponse(BaseModel):
    """Response returned after uploading and validating a course file."""

    status: Literal["uploaded"]
    message: str
    file: FileMetadata


class FileDeleteResponse(BaseModel):
    """Response returned when removing a stored file."""

    status: Literal["deleted", "not_found"]
    file_id: str


class GenerateQuestionsResponse(BaseModel):
    """Response returned after receiving and validating a generation request."""

    status: Literal["connected"]
    message: str
    file: FileMetadata
    count: int = Field(ge=1, le=50)
    level: Literal["Kolay", "Orta", "Zor"]
    questions_ready: bool = False
