"""Format integrity and readability validation for PDF, DOCX, and PPTX files."""

import zipfile
from dataclasses import dataclass
from pathlib import Path

from docx import Document
from pptx import Presentation

from app.services.text_extractor import extract_text

_OFFICE_REQUIRED_ENTRIES = {
    ".docx": "word/document.xml",
    ".pptx": "ppt/presentation.xml",
}


@dataclass(frozen=True, slots=True)
class FileValidationInfo:
    """Summary returned after validating a course material file."""

    unit_count: int
    unit_label: str
    character_count: int
    extracted_text: str = ""


def _raise_invalid(detail: str) -> None:
    from fastapi import HTTPException, status
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _validate_pdf(file_path: Path) -> FileValidationInfo:
    # PDF header kontrolü
    with file_path.open("rb") as handle:
        header = handle.read(1024).lstrip()
    if not header.startswith(b"%PDF-"):
        _raise_invalid("Yüklenen dosya geçerli bir PDF belgesi değil.")

    try:
        extracted = extract_text(file_path, ".pdf")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="PDF dosyası bozuk veya okunamıyor.",
        ) from exc

    return FileValidationInfo(
        unit_count=extracted.unit_count,
        unit_label=extracted.unit_label,
        character_count=extracted.character_count,
        extracted_text=extracted.text,
    )


def _validate_office_zip(file_path: Path, extension: str) -> None:
    label = extension.upper().lstrip(".")
    required_entry = _OFFICE_REQUIRED_ENTRIES[extension]

    try:
        with zipfile.ZipFile(file_path, "r") as archive:
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                _raise_invalid(f"{label} dosyası bozuk (arşiv bütünlüğü doğrulanamadı: {corrupt_member}).")
            names = set(archive.namelist())
    except HTTPException:
        raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Yüklenen dosya geçerli bir {label} belgesi değil.",
        ) from exc

    if required_entry not in names:
        _raise_invalid(f"Yüklenen dosyanın {label} yapısı doğrulanamadı.")


def _validate_docx(file_path: Path) -> FileValidationInfo:
    _validate_office_zip(file_path, ".docx")

    try:
        extracted = extract_text(file_path, ".docx")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="DOCX dosyası bozuk veya okunamıyor.",
        ) from exc

    return FileValidationInfo(
        unit_count=extracted.unit_count,
        unit_label=extracted.unit_label,
        character_count=extracted.character_count,
        extracted_text=extracted.text,
    )


def _validate_pptx(file_path: Path) -> FileValidationInfo:
    _validate_office_zip(file_path, ".pptx")

    try:
        extracted = extract_text(file_path, ".pptx")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail="PPTX dosyası bozuk veya okunamıyor.",
        ) from exc

    return FileValidationInfo(
        unit_count=extracted.unit_count,
        unit_label=extracted.unit_label,
        character_count=extracted.character_count,
        extracted_text=extracted.text,
    )


_VALIDATORS = {
    ".pdf": _validate_pdf,
    ".docx": _validate_docx,
    ".pptx": _validate_pptx,
}


def validate_course_file(file_path: Path, extension: str) -> FileValidationInfo:
    """Validate format integrity and readability for PDF, DOCX, or PPTX."""
    validator = _VALIDATORS.get(extension)
    if validator is None:
        _raise_invalid("Lütfen yalnızca PDF, DOCX veya PPTX biçiminde bir dosya yükleyin.")
    return validator(file_path)
