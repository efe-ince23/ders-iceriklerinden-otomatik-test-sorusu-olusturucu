"""File upload endpoints for PDF, DOCX, and PPTX course materials."""

from typing import Annotated

from fastapi import APIRouter, File, UploadFile, status

from app.schemas import FileDeleteResponse, FileMetadata, FileUploadResponse
from app.services.file_storage import (
    StoredFileRecord,
    delete_stored_file,
    get_stored_file,
    save_uploaded_file,
)

router = APIRouter(prefix="/api/files", tags=["files"])


def to_file_metadata(record: StoredFileRecord) -> FileMetadata:
    """Convert a stored file record into its API metadata schema."""
    return FileMetadata(
        file_id=record.file_id,
        filename=record.filename,
        extension=record.extension,
        size_bytes=record.size_bytes,
        content_type=record.content_type,
        uploaded_at=record.uploaded_at,
        unit_count=record.unit_count,
        unit_label=record.unit_label,
        character_count=record.character_count,
    )


@router.post("/upload", response_model=FileUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(file: Annotated[UploadFile, File(...)]) -> FileUploadResponse:
    """Upload, validate, and store a PDF, DOCX, or PPTX course material file."""
    record = await save_uploaded_file(file)
    return FileUploadResponse(
        status="uploaded",
        message=f"'{record.filename}' dosyası sunucuya başarıyla yüklendi.",
        file=to_file_metadata(record),
    )


@router.get("/{file_id}", response_model=FileMetadata)
async def get_file_metadata(file_id: str) -> FileMetadata:
    """Retrieve metadata for a previously uploaded file."""
    return to_file_metadata(get_stored_file(file_id))


@router.delete("/{file_id}", response_model=FileDeleteResponse)
async def remove_uploaded_file(file_id: str) -> FileDeleteResponse:
    """Delete a previously uploaded file from temporary storage."""
    deleted = delete_stored_file(file_id)
    return FileDeleteResponse(
        status="deleted" if deleted else "not_found",
        file_id=file_id,
    )
