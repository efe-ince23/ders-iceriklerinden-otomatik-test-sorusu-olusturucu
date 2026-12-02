"""Topic and subtitle management endpoints."""

import re
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import text

from app.db.session import engine

router = APIRouter(prefix="/api/topics", tags=["topics"])


class TopicResponse(BaseModel):
    """Topic information for frontend."""

    id: str
    title: str
    summary: str | None
    order_index: int
    level: int
    question_count: int | None = None


class TopicListResponse(BaseModel):
    """List of topics for a document."""

    document_id: str
    filename: str
    topics: list[TopicResponse]
    total_count: int


@router.get("/document/{document_id}", response_model=TopicListResponse)
async def get_topics_by_document(document_id: str) -> TopicListResponse:
    """Get all topics extracted from a document. Accepts both UUID (id) or file_id."""
    document_uuid: uuid.UUID | None = None
    
    # file_id formatını kontrol et (32 hex karakter)
    is_file_id = bool(document_id and len(document_id) == 32 and re.match(r'^[a-f0-9]+$', document_id))
    
    if is_file_id:
        # file_id ile document id'yi bul
        with engine.begin() as conn:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": document_id},
            )
            row = doc_result.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Belge bulunamadı.",
                )
            document_uuid = row[0]
    else:
        # UUID olarak dene
        try:
            document_uuid = uuid.UUID(document_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz belge kimliği formatı.",
            )
    
    with engine.begin() as conn:
        # Document bilgilerini al
        doc_result = conn.execute(
            text("""
                SELECT id, file_id, filename FROM documents WHERE id = :doc_id
            """),
            {"doc_id": document_uuid},
        )
        doc = doc_result.fetchone()
        
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Belge bulunamadı.",
            )
        
        # Konuları al (hiyerarşik yapıyla)
        topics_result = conn.execute(
            text("""
                SELECT 
                    t.id::text,
                    t.title,
                    t.summary,
                    t.order_index,
                    COALESCE(q.question_count, 0) as question_count
                FROM topics t
                LEFT JOIN (
                    SELECT topic_id, COUNT(*) as question_count
                    FROM questions
                    WHERE topic_id IS NOT NULL
                    GROUP BY topic_id
                ) q ON t.id = q.topic_id
                WHERE t.document_id = :doc_id
                ORDER BY t.order_index
            """),
            {"doc_id": document_uuid},
        )
        
        topics = []
        for row in topics_result.fetchall():
            # Determine level from parent (simplified)
            level = 1
            if row.title.startswith("  ") or row.title.startswith("\t"):
                level = 2
            
            topics.append(TopicResponse(
                id=row[0],
                title=row[1],
                summary=row[2],
                order_index=row[3],
                level=level,
                question_count=row[4],
            ))
        
        return TopicListResponse(
            document_id=str(doc[0]),
            filename=doc[2],
            topics=topics,
            total_count=len(topics),
        )


@router.get("/document/{document_id}/selected")
async def get_selected_topics(
    document_id: str,
    topic_ids: Annotated[str | None, Query(description="Virgülle ayrılmış konu ID'leri")] = None,
) -> TopicListResponse:
    """Get specific topics by IDs for question generation."""
    try:
        document_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz belge kimliği formatı.",
        )
    
    with engine.begin() as conn:
        # Document bilgilerini al
        doc_result = conn.execute(
            text("SELECT id, file_id, filename FROM documents WHERE id = :doc_id"),
            {"doc_id": document_uuid},
        )
        doc = doc_result.fetchone()
        
        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Belge bulunamadı.",
            )
        
        if topic_ids:
            # Belirli konuları filtrele
            topic_id_list = [tid.strip() for tid in topic_ids.split(",") if tid.strip()]
            if not topic_id_list:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="En az bir konu seçmelisiniz.",
                )
            
            # UUID'leri doğrula
            valid_uuids = []
            for tid in topic_id_list:
                try:
                    valid_uuids.append(uuid.UUID(tid))
                except ValueError:
                    continue
            
            topics_result = conn.execute(
                text("""
                    SELECT 
                        t.id::text,
                        t.title,
                        t.summary,
                        t.order_index,
                        COALESCE(q.question_count, 0) as question_count
                    FROM topics t
                    LEFT JOIN (
                        SELECT topic_id, COUNT(*) as question_count
                        FROM questions
                        WHERE topic_id IS NOT NULL
                        GROUP BY topic_id
                    ) q ON t.id = q.topic_id
                    WHERE t.document_id = :doc_id AND t.id = ANY(:topic_ids)
                    ORDER BY t.order_index
                """),
                {"doc_id": document_uuid, "topic_ids": valid_uuids if valid_uuids else []},
            )
        else:
            # Tüm konuları getir
            topics_result = conn.execute(
                text("""
                    SELECT 
                        t.id::text,
                        t.title,
                        t.summary,
                        t.order_index,
                        COALESCE(q.question_count, 0) as question_count
                    FROM topics t
                    LEFT JOIN (
                        SELECT topic_id, COUNT(*) as question_count
                        FROM questions
                        WHERE topic_id IS NOT NULL
                        GROUP BY topic_id
                    ) q ON t.id = q.topic_id
                    WHERE t.document_id = :doc_id
                    ORDER BY t.order_index
                """),
                {"doc_id": document_uuid},
            )
        
        topics = []
        for row in topics_result.fetchall():
            level = 1
            topics.append(TopicResponse(
                id=row[0],
                title=row[1],
                summary=row[2],
                order_index=row[3],
                level=level,
                question_count=row[4],
            ))
        
        return TopicListResponse(
            document_id=str(doc[0]),
            filename=doc[2],
            topics=topics,
            total_count=len(topics),
        )


@router.post("/document/{document_id}/select")
async def select_topics_for_questions(
    document_id: str,
    topic_ids: list[str],
) -> dict:
    """Validate selected topics for question generation. Accepts both UUID and file_id."""
    print(f"DEBUG: document_id={document_id}, topic_ids={topic_ids}")

    # file_id formatını kontrol et (32 hex karakter)
    is_file_id = bool(document_id and len(document_id) == 32 and re.match(r'^[a-f0-9]+$', document_id))

    document_uuid: uuid.UUID | None = None

    if is_file_id:
        # file_id ile document id'yi bul
        with engine.begin() as conn:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": document_id},
            )
            row = doc_result.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Belge bulunamadı.",
                )
            document_uuid = row[0]
    else:
        # UUID olarak dene
        try:
            document_uuid = uuid.UUID(document_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz belge kimliği formatı.",
            )

    if not topic_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="En az bir konu seçmelisiniz.",
        )

    # UUID'leri doğrula
    valid_uuids = []
    for tid in topic_ids:
        try:
            valid_uuids.append(uuid.UUID(tid))
        except ValueError:
            print(f"DEBUG: Invalid UUID: {tid}")
            continue

    print(f"DEBUG: valid_uuids={valid_uuids}, document_uuid={document_uuid}")

    with engine.begin() as conn:
        # Konuların belgeye ait olduğunu doğrula
        result = conn.execute(
            text("""
                SELECT COUNT(*) FROM topics
                WHERE document_id = :doc_id AND id = ANY(:topic_ids)
            """),
            {"doc_id": document_uuid, "topic_ids": valid_uuids},
        )

        count = result.fetchone()[0]
        print(f"DEBUG: count={count}, len(topic_ids)={len(topic_ids)}")

        if count != len(valid_uuids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bazı konular bu belgeye ait değil.",
            )

        # Seçilen konuların toplam soru potansiyelini kontrol et
        topics_result = conn.execute(
            text("""
                SELECT title FROM topics
                WHERE id = ANY(:topic_ids) ORDER BY order_index
            """),
            {"topic_ids": valid_uuids},
        )

        # Karakter sayısı için document'ın extracted_text'ini kullan
        doc_result = conn.execute(
            text("SELECT extracted_text FROM documents WHERE id = :doc_id"),
            {"doc_id": document_uuid},
        )
        doc_row = doc_result.fetchone()
        total_chars = len(doc_row[0] or "") if doc_row else 0

        return {
            "status": "valid",
            "document_id": document_id,
            "selected_count": len(topic_ids),
            "estimated_sufficient": total_chars > 500,
            "message": f"{len(topic_ids)} konu seçildi. Soru oluşturma hazır.",
        }


@router.get("/{topic_id}/content")
async def get_topic_content(topic_id: str) -> dict:
    """Get full content for a specific topic."""
    try:
        topic_uuid = uuid.UUID(topic_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz konu kimliği formatı.",
        )
    
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT 
                    t.title,
                    t.summary,
                    d.extracted_text,
                    d.filename
                FROM topics t
                JOIN documents d ON t.document_id = d.id
                WHERE t.id = :topic_id
            """),
            {"topic_id": topic_uuid},
        )
        
        row = result.fetchone()
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Konu bulunamadı.",
            )
        
        return {
            "topic": row[0],
            "summary": row[1],
            "full_text": row[2],
            "document": row[3],
        }