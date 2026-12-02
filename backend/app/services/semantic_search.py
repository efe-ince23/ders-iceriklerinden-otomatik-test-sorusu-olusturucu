"""Semantic search service using Qdrant and sentence-transformers."""

from dataclasses import dataclass
from typing import Optional

from sqlalchemy import text

from app.db.session import engine


@dataclass(frozen=True, slots=True)
class SemanticChunk:
    """A relevant text chunk found via semantic search."""

    chunk_id: str
    text: str
    score: float
    document_id: str
    document_title: str
    chunk_index: int
    word_count: int


@dataclass(frozen=True, slots=True)
class SemanticSearchResult:
    """Full result of a semantic search query."""

    query: str
    document_id: str
    topic_titles: list[str]
    chunks: list[SemanticChunk]
    total_found: int
    combined_text: str  # Birleştirilmiş metin - soru üretimi için


def _resolve_document_uuid(document_id: str) -> str | None:
    """file_id veya UUID kabul eder; Qdrant payload'undaki document_id (DB UUID) döndürür."""
    try:
        with engine.begin() as conn:
            row = conn.execute(
                text("SELECT id::text FROM documents WHERE id::text = :did OR file_id = :did"),
                {"did": document_id},
            ).fetchone()
        return row[0] if row else None
    except Exception as e:
        print(f"Document resolve error: {e}")
        return None


def _get_embedding_model():
    """Embedding modelini lazy load et."""
    from app.services.embedding import EmbeddingModel
    return EmbeddingModel()


def _get_document_store():
    """Qdrant document store'u lazy load et."""
    from app.services.qdrant_manager import get_document_store
    return get_document_store()


def embed_query(query_text: str) -> list[float]:
    """Sorgu metnini vektöre dönüştür."""
    model = _get_embedding_model()
    vector = model.encode_single(query_text, normalize=True)
    return vector.tolist()


def search_by_topic(
    document_id: str,
    topic_title: str,
    top_k: int = 8,
    score_threshold: float = 0.3,
) -> list[SemanticChunk]:
    """
    Belirli bir konu başlığına göre anlamsal arama yap.

    Args:
        document_id: Hangi dokümanda aranacak
        topic_title: Konu başlığı (arama sorgusu olarak kullanılır)
        top_k: Kaç sonuç döndürülsün
        score_threshold: Minimum benzerlik skoru

    Returns:
        Benzer metin parçaları listesi
    """
    resolved_id = _resolve_document_uuid(document_id) or document_id
    query_vector = embed_query(topic_title)

    store = _get_document_store()
    raw_results = store.search_documents(
        query_vector=query_vector,
        document_id=resolved_id,
        limit=top_k,
        score_threshold=score_threshold,
    )

    chunks = []
    for r in raw_results:
        p = r.payload
        chunks.append(SemanticChunk(
            chunk_id=p.get("chunk_id", r.id),
            text=p.get("text", ""),
            score=r.score,
            document_id=p.get("document_id", document_id),
            document_title=p.get("document_title", ""),
            chunk_index=p.get("chunk_index", 0),
            word_count=p.get("word_count", 0),
        ))

    return chunks


def search_by_topics(
    document_id: str,
    topic_titles: list[str],
    top_k_per_topic: int = 5,
    score_threshold: float = 0.3,
    max_total_chars: int = 12000,
) -> SemanticSearchResult:
    """
    Birden fazla konu başlığı için anlamsal arama yap ve sonuçları birleştir.

    Args:
        document_id: Doküman ID
        topic_titles: Seçilen konu başlıkları listesi
        top_k_per_topic: Her konu için kaç chunk alınsın
        score_threshold: Minimum skor
        max_total_chars: Birleştirilmiş metnin karakter sınırı

    Returns:
        Birleştirilmiş SemanticSearchResult
    """
    all_chunks: dict[str, SemanticChunk] = {}  # chunk_id → chunk (duplikat önleme)

    for title in topic_titles:
        results = search_by_topic(
            document_id=document_id,
            topic_title=title,
            top_k=top_k_per_topic,
            score_threshold=score_threshold,
        )
        for chunk in results:
            # Duplikat chunk'ları yüksek skorlu olanı tut
            if chunk.chunk_id not in all_chunks or chunk.score > all_chunks[chunk.chunk_id].score:
                all_chunks[chunk.chunk_id] = chunk

    # Skora göre sırala
    sorted_chunks = sorted(all_chunks.values(), key=lambda c: c.score, reverse=True)

    # Karakter sınırına kadar birleştir
    combined_parts: list[str] = []
    total_chars = 0
    selected_chunks: list[SemanticChunk] = []

    for chunk in sorted_chunks:
        if total_chars + len(chunk.text) > max_total_chars:
            break
        combined_parts.append(chunk.text)
        total_chars += len(chunk.text)
        selected_chunks.append(chunk)

    combined_text = "\n\n---\n\n".join(combined_parts)

    return SemanticSearchResult(
        query=" | ".join(topic_titles),
        document_id=document_id,
        topic_titles=topic_titles,
        chunks=selected_chunks,
        total_found=len(selected_chunks),
        combined_text=combined_text,
    )


def search_by_topic_ids(
    document_id: str,
    topic_ids: list[str],
    top_k_per_topic: int = 5,
    score_threshold: float = 0.3,
    max_total_chars: int = 12000,
) -> SemanticSearchResult:
    """
    Konu ID'lerine göre arama yap (başlıkları DB'den çeker).

    Args:
        document_id: Doküman ID
        topic_ids: Seçilen konu ID'leri
        top_k_per_topic: Her konu için chunk sayısı
        score_threshold: Minimum skor
        max_total_chars: Karakter sınırı

    Returns:
        SemanticSearchResult
    """
    # Önce DB'den konu başlıklarını çek
    topic_titles = _fetch_topic_titles(topic_ids)

    if not topic_titles:
        # Konu başlığı bulunamazsa dokümanın tüm metnini kullan
        return _fallback_full_text_search(document_id, top_k_per_topic, max_total_chars)

    return search_by_topics(
        document_id=document_id,
        topic_titles=topic_titles,
        top_k_per_topic=top_k_per_topic,
        score_threshold=score_threshold,
        max_total_chars=max_total_chars,
    )


def _fetch_topic_titles(topic_ids: list[str]) -> list[str]:
    """Veritabanından konu başlıklarını getir."""
    if not topic_ids:
        return []
    try:
        import uuid as _uuid
        valid_uuids = []
        for tid in topic_ids:
            try:
                valid_uuids.append(_uuid.UUID(tid))
            except ValueError:
                pass

        if not valid_uuids:
            return []

        with engine.begin() as conn:
            rows = conn.execute(
                text("SELECT title FROM topics WHERE id = ANY(:ids) ORDER BY order_index"),
                {"ids": valid_uuids},
            ).fetchall()

        return [row[0] for row in rows]
    except Exception as e:
        print(f"Topic fetch error: {e}")
        return []


def _fallback_full_text_search(
    document_id: str,
    top_k: int,
    max_total_chars: int,
) -> SemanticSearchResult:
    """
    Konu bulunamazsa dokümanın extracted_text'ini kullan (fallback).
    Qdrant'ta vektör yoksa direkt DB'den metin al.
    """
    try:
        with engine.begin() as conn:
            row = conn.execute(
                text("SELECT filename, extracted_text FROM documents WHERE file_id = :doc_id OR id::text = :doc_id"),
                {"doc_id": document_id},
            ).fetchone()

        if row and row[1]:
            text_content = row[1][:max_total_chars]
            # Basit chunk oluştur
            chunks = [SemanticChunk(
                chunk_id="fallback_0",
                text=text_content,
                score=1.0,
                document_id=document_id,
                document_title=row[0] or "",
                chunk_index=0,
                word_count=len(text_content.split()),
            )]
            return SemanticSearchResult(
                query="full_document",
                document_id=document_id,
                topic_titles=[],
                chunks=chunks,
                total_found=1,
                combined_text=text_content,
            )
    except Exception as e:
        print(f"Fallback search error: {e}")

    return SemanticSearchResult(
        query="",
        document_id=document_id,
        topic_titles=[],
        chunks=[],
        total_found=0,
        combined_text="",
    )


def get_relevant_context(
    file_id: str,
    topic_ids: list[str],
    max_chars: int = 12000,
) -> str:
    """
    Soru üretimi için alakalı bağlamı getir.
    Önce Qdrant'ı dener, başarısız olursa DB'den extracted_text alır.

    Args:
        file_id: Dosya ID'si (file_id veya document UUID)
        topic_ids: Seçilen konu ID'leri
        max_chars: Maksimum karakter sayısı

    Returns:
        Birleştirilmiş bağlam metni
    """
    # Qdrant'ta vektör var mı kontrol et
    try:
        store = _get_document_store()
        stats = store.get_stats()
        has_vectors = stats.get("points_count", 0) > 0
    except Exception:
        has_vectors = False

    if has_vectors and topic_ids:
        result = search_by_topic_ids(
            document_id=file_id,
            topic_ids=topic_ids,
            top_k_per_topic=6,
            score_threshold=0.25,
            max_total_chars=max_chars,
        )
        if result.combined_text:
            return result.combined_text

    # Fallback: DB'den extracted_text al
    fallback = _fallback_full_text_search(file_id, top_k=1, max_total_chars=max_chars)
    return fallback.combined_text
