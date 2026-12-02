"""Safe upload storage and validation for PDF, DOCX, and PPTX course files."""

import json
import traceback
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import engine, get_db
from app.db.models import Document, Topic
from app.services.file_validator import validate_course_file

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".pptx"}
MAX_FILE_SIZE_BYTES = 20 * 1024 * 1024
READ_CHUNK_SIZE = 1024 * 1024
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"


@dataclass(slots=True)
class StoredFileRecord:
    """Metadata persisted for an uploaded course material file."""

    file_id: str
    filename: str
    extension: str
    size_bytes: int
    content_type: str | None
    uploaded_at: str
    stored_filename: str
    unit_count: int = 0
    unit_label: str = "bölüm"
    character_count: int = 0
    extracted_text: str = ""

    @property
    def file_path(self) -> Path:
        return UPLOAD_DIR / self.stored_filename


def _ensure_upload_dir() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _normalize_file_id(file_id: str) -> str:
    try:
        return uuid.UUID(file_id).hex
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz dosya kimliği.",
        ) from exc


def _validate_filename_and_extension(raw_filename: str | None) -> tuple[str, str]:
    filename = Path(raw_filename or "").name
    if not filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçerli bir dosya adı bulunamadı.",
        )

    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Lütfen yalnızca PDF, DOCX veya PPTX biçiminde bir dosya yükleyin.",
        )
    return filename, extension


async def save_uploaded_file(upload: UploadFile) -> StoredFileRecord:
    """Validate and persist an uploaded PDF, DOCX, or PPTX file."""
    filename, extension = _validate_filename_and_extension(upload.filename)
    _ensure_upload_dir()

    file_id = uuid.uuid4().hex
    stored_filename = f"{file_id}{extension}"
    target_path = UPLOAD_DIR / stored_filename
    meta_path = UPLOAD_DIR / f"{file_id}.json"

    total_size = 0
    try:
        with target_path.open("wb") as out:
            while True:
                chunk = await upload.read(READ_CHUNK_SIZE)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > MAX_FILE_SIZE_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail="Dosya boyutu 20 MB sınırını aşıyor.",
                    )
                out.write(chunk)

        if total_size == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Yüklenen dosya boş görünüyor.",
            )

        validation = validate_course_file(target_path, extension)

        record = StoredFileRecord(
            file_id=file_id,
            filename=filename,
            extension=extension,
            size_bytes=total_size,
            content_type=upload.content_type,
            uploaded_at=datetime.now(timezone.utc).isoformat(),
            stored_filename=stored_filename,
            unit_count=validation.unit_count,
            unit_label=validation.unit_label,
            character_count=validation.character_count,
            extracted_text=validation.extracted_text,
        )
        meta_path.write_text(json.dumps(asdict(record), ensure_ascii=False), encoding="utf-8")
        
        # Veritabanına document kaydı oluştur
        _save_document_to_db(record)
        
        return record
    except Exception:
        for path in (target_path, meta_path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        await upload.close()


def _save_document_to_db(record: StoredFileRecord) -> None:
    """Yüklenen dosyanın bilgilerini PostgreSQL documents tablosuna kaydet."""
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text("""
                    INSERT INTO documents (
                        id, file_id, filename, extension, size_bytes, 
                        storage_path, unit_count, unit_label, character_count,
                        extracted_text, status, created_at
                    ) VALUES (
                        gen_random_uuid(), :file_id, :filename, :extension, :size_bytes,
                        :storage_path, :unit_count, :unit_label, :character_count,
                        :extracted_text, 'uploaded', NOW() AT TIME ZONE 'utc'
                    )
                    ON CONFLICT (file_id) DO NOTHING
                    RETURNING id
                """),
                {
                    "file_id": record.file_id,
                    "filename": record.filename,
                    "extension": record.extension,
                    "size_bytes": record.size_bytes,
                    "storage_path": str(record.file_path),
                    "unit_count": record.unit_count,
                    "unit_label": record.unit_label,
                    "character_count": record.character_count,
                    "extracted_text": record.extracted_text,
                },
            )
            
            # Konuları çıkar ve kaydet
            if record.extracted_text:
                _extract_and_save_topics(record.file_id, record.extracted_text, conn)
                # Embedding'leri oluştur ve kaydet
                try:
                    _create_embeddings(record.file_id, record.extracted_text, conn)
                except Exception as e:
                    print(f"Embedding oluşturma hatası: {e}")
                    pass
                
    except Exception:
        # Veritabanı hatası kritik değil, dosya zaten kaydedildi
        pass


def _extract_and_save_topics(file_id: str, extracted_text: str, conn=None) -> None:
    """Metinden konuları çıkar ve veritabanına kaydet. Gemini AI kullan."""
    try:
        import os
        from app.services.topic_extractor import (
            extract_topics_ai,
            extract_topics_simple,
            generate_topic_summary,
        )

        # Gemini API key'i al
        gemini_api_key = os.getenv("GEMINI_API_KEY")

        # Önce AI ile dene
        topic_result = extract_topics_ai(
            extracted_text,
            api_key=gemini_api_key,
            max_topics=10,
        )

        # AI başarısız olursa veya çok az konu bulursa rule-based'e geç
        if not topic_result.topics or topic_result.topics_found < 3:
            topic_result = extract_topics_simple(extracted_text)

        if not topic_result.topics:
            # Hiç konu bulunamadıysa, genel bir konu oluştur
            from app.services.topic_extractor import Topic
            topic_result.topics = [
                Topic(
                    title="Genel",
                    level=1,
                    summary="Belge içeriği",
                    start_position=0,
                    end_position=len(extracted_text),
                    parent_topic=None,
                )
            ]
            topic_result.topics_found = 1
            topic_result.extraction_method = "fallback_general"

        # Ana document ID'yi bul
        if conn is None:
            conn = engine.begin()
            should_close = True
        else:
            should_close = False

        try:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": file_id}
            )
            doc_row = doc_result.fetchone()
            if not doc_row:
                return

            document_id = doc_row[0]

            # Her konuyu kaydet
            for idx, topic in enumerate(topic_result.topics):
                summary = generate_topic_summary(extracted_text, topic.title)

                conn.execute(
                    text("""
                        INSERT INTO topics (
                            id, document_id, title, summary, order_index, created_at
                        ) VALUES (
                            gen_random_uuid(), :document_id, :title, :summary,
                            :order_index, NOW() AT TIME ZONE 'utc'
                        )
                    """),
                    {
                        "document_id": str(document_id),
                        "title": topic.title[:200],
                        "summary": summary[:500] if summary else None,
                        "order_index": idx,
                    },
                )

            if should_close:
                conn.commit()
        finally:
            if should_close and hasattr(conn, 'close'):
                conn.close()
    except Exception as e:
        print(f"Topic extraction error for {file_id}: {str(e)}")
        traceback.print_exc()


def _create_embeddings(file_id: str, extracted_text: str, conn=None) -> None:
    """Metin chunk'larını oluştur ve embedding'leri kaydet."""
    try:
        from app.services.text_chunker import chunk_document
        from app.services.embedding import EmbeddingService

        # Metni chunk'lara ayır
        chunks = chunk_document(extracted_text, chunk_size=1000, chunk_overlap=200)

        if not chunks:
            return

        # Document ID'yi bul
        if conn is None:
            conn = engine.begin()
            should_close = True
        else:
            should_close = False

        try:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": file_id}
            )
            doc_row = doc_result.fetchone()
            if not doc_row:
                return

            document_id = str(doc_row[0])

            # Text chunk'ları kaydet
            for idx, chunk in enumerate(chunks):
                conn.execute(
                    text("""
                        INSERT INTO document_text_chunks
                        (id, document_id, chunk_id, text, chunk_index, word_count, char_count, created_at)
                        VALUES (gen_random_uuid(), :doc_id, :chunk_id, :text, :idx, :words, :chars, NOW())
                    """),
                    {
                        "doc_id": document_id,
                        "chunk_id": chunk.chunk_id,
                        "text": chunk.text[:5000],  # Limit text size
                        "idx": idx,
                        "words": chunk.word_count,
                        "chars": chunk.char_count,
                    },
                )

            # Embedding service ile vektörleri oluştur
            try:
                service = EmbeddingService()
                service.embed_chunks(chunks, document_id)
            except Exception as e:
                print(f"Embedding service hatası: {e}")
                pass

            if should_close:
                conn.commit()
        finally:
            if should_close and hasattr(conn, 'close'):
                conn.close()

    except Exception as e:
        import traceback
        print(f"Embedding oluşturma hatası: {str(e)}")
        traceback.print_exc()


def get_stored_file(file_id: str) -> StoredFileRecord:
    """Load metadata for a previously uploaded file by its ID."""
    normalized_id = _normalize_file_id(file_id)
    meta_path = UPLOAD_DIR / f"{normalized_id}.json"
    if not meta_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Yüklenen dosya sunucuda bulunamadı. Lütfen dosyayı yeniden yükleyin.",
        )

    data = json.loads(meta_path.read_text(encoding="utf-8"))
    record = StoredFileRecord(**data)
    if not record.file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dosya içeriği sunucuda bulunamadı. Lütfen dosyayı yeniden yükleyin.",
        )
    return record


def delete_stored_file(file_id: str) -> bool:
    """Delete a stored file, its metadata, and database record if present."""
    normalized_id = _normalize_file_id(file_id)
    meta_path = UPLOAD_DIR / f"{normalized_id}.json"
    deleted = False

    if meta_path.is_file():
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
            stored_filename = data.get("stored_filename")
            if isinstance(stored_filename, str):
                (UPLOAD_DIR / stored_filename).unlink(missing_ok=True)
            
            # Veritabanından document kaydını sil
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("DELETE FROM documents WHERE file_id = :file_id"),
                        {"file_id": normalized_id},
                    )
            except Exception:
                pass  # Veritabanı hatası kritik değil
        finally:
            meta_path.unlink(missing_ok=True)
            deleted = True

    return deleted
