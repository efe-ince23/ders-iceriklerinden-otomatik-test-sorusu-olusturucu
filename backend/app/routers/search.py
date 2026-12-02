"""Semantic search endpoints."""

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/search", tags=["search"])


class SearchRequest(BaseModel):
    """Request body for semantic search."""
    file_id: str
    topic_ids: list[str] = Field(default_factory=list)
    query: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)
    score_threshold: float = Field(default=0.25, ge=0.0, le=1.0)


class ChunkResult(BaseModel):
    """A single chunk result."""
    chunk_id: str
    text: str
    score: float
    chunk_index: int
    word_count: int


class SearchResponse(BaseModel):
    """Semantic search response."""
    file_id: str
    topic_titles: list[str]
    chunks: list[ChunkResult]
    total_found: int
    combined_text: str
    source: str  # "qdrant" veya "fallback"


@router.post("/topics", response_model=SearchResponse)
async def search_by_topics(body: SearchRequest) -> SearchResponse:
    """
    Seçilen konulara göre anlamsal arama yap.
    Soru üretimi için alakalı içeriği topla.
    """
    if not body.file_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="file_id gereklidir.",
        )

    try:
        from app.services.semantic_search import search_by_topic_ids, _fallback_full_text_search

        if body.topic_ids:
            result = search_by_topic_ids(
                document_id=body.file_id,
                topic_ids=body.topic_ids,
                top_k_per_topic=body.top_k,
                score_threshold=body.score_threshold,
                max_total_chars=15000,
            )
        else:
            result = _fallback_full_text_search(
                document_id=body.file_id,
                top_k=body.top_k,
                max_total_chars=15000,
            )

        source = "qdrant" if result.total_found > 0 and result.chunks and result.chunks[0].score < 1.0 else "fallback"

        return SearchResponse(
            file_id=body.file_id,
            topic_titles=result.topic_titles,
            chunks=[
                ChunkResult(
                    chunk_id=c.chunk_id,
                    text=c.text[:500],  # Preview only
                    score=c.score,
                    chunk_index=c.chunk_index,
                    word_count=c.word_count,
                )
                for c in result.chunks
            ],
            total_found=result.total_found,
            combined_text=result.combined_text[:500] + "..." if len(result.combined_text) > 500 else result.combined_text,
            source=source,
        )

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Arama sırasında hata oluştu: {str(e)}",
        )


@router.get("/context/{file_id}")
async def get_context(
    file_id: str,
    topic_ids: str | None = None,
    max_chars: int = 12000,
) -> dict:
    """
    Soru üretimi için bağlam metnini getir.
    topic_ids virgülle ayrılmış UUID'ler.
    """
    ids = [t.strip() for t in topic_ids.split(",")] if topic_ids else []

    try:
        from app.services.semantic_search import get_relevant_context
        context = get_relevant_context(
            file_id=file_id,
            topic_ids=ids,
            max_chars=max_chars,
        )

        return {
            "file_id": file_id,
            "topic_count": len(ids),
            "context_length": len(context),
            "has_content": bool(context),
            "preview": context[:300] + "..." if len(context) > 300 else context,
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e),
        )
