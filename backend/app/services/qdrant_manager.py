"""Qdrant vector database management and semantic search."""

import os
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

# Qdrant configuration
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", None)

# Collection names
DOCUMENTS_COLLECTION = "documents"
QUESTIONS_COLLECTION = "questions"


@dataclass(frozen=True, slots=True)
class QdrantPoint:
    """A point in Qdrant collection."""

    id: str
    vector: list[float]
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class QdrantSearchResult:
    """Search result from Qdrant."""

    id: str
    score: float
    payload: dict[str, Any]


class QdrantManager:
    """Manager for Qdrant vector database operations."""

    def __init__(
        self,
        host: str = QDRANT_HOST,
        port: int = QDRANT_PORT,
        api_key: Optional[str] = QDRANT_API_KEY,
    ):
        """Initialize Qdrant client."""
        self.host = host
        self.port = port
        self.api_key = api_key

        try:
            self.client = QdrantClient(
                host=host,
                port=port,
                api_key=api_key,
                timeout=30,
            )
            print(f"✓ Qdrant connected at {host}:{port}")
        except Exception as e:
            raise RuntimeError(f"Failed to connect to Qdrant: {e}")

    def ensure_collection_exists(
        self,
        collection_name: str,
        vector_size: int = 384,
        distance_metric: Distance = Distance.COSINE,
    ) -> None:
        """Create collection if it doesn't exist."""
        try:
            # Check if collection exists
            try:
                self.client.get_collection(collection_name)
                print(f"✓ Collection '{collection_name}' exists")
                return
            except Exception:
                pass

            # Create collection
            self.client.create_collection(
                collection_name=collection_name,
                vectors_config=VectorParams(size=vector_size, distance=distance_metric),
            )
            print(f"✓ Collection '{collection_name}' created")
        except Exception as e:
            raise RuntimeError(f"Failed to create collection: {e}")

    def upsert_points(
        self,
        collection_name: str,
        points: list[QdrantPoint],
    ) -> None:
        """Insert or update points in collection."""
        try:
            # Convert to PointStruct format
            qdrant_points = [
                PointStruct(
                    id=int(p.id.replace("-", "")[:15]),  # Convert to numeric ID
                    vector=p.vector,
                    payload=p.payload,
                )
                for p in points
            ]

            self.client.upsert(
                collection_name=collection_name,
                points=qdrant_points,
            )
            print(f"✓ Upserted {len(points)} points to '{collection_name}'")
        except Exception as e:
            print(f"✗ Error upserting points: {e}")
            raise

    def search(
        self,
        collection_name: str,
        query_vector: list[float],
        limit: int = 5,
        score_threshold: float = 0.0,
        filters: Optional[dict] = None,
    ) -> list[QdrantSearchResult]:
        """Search for similar vectors."""
        try:
            results = self.client.search(
                collection_name=collection_name,
                query_vector=query_vector,
                limit=limit,
                score_threshold=score_threshold,
                query_filter=filters,
            )

            return [
                QdrantSearchResult(
                    id=str(r.id),
                    score=r.score,
                    payload=r.payload or {},
                )
                for r in results
            ]
        except Exception as e:
            print(f"✗ Search error: {e}")
            return []

    def delete_collection(self, collection_name: str) -> None:
        """Delete a collection."""
        try:
            self.client.delete_collection(collection_name)
            print(f"✓ Collection '{collection_name}' deleted")
        except Exception as e:
            print(f"✗ Error deleting collection: {e}")

    def get_collection_info(self, collection_name: str) -> dict:
        """Get collection information."""
        try:
            info = self.client.get_collection(collection_name)
            return {
                "name": collection_name,
                "points_count": info.points_count,
                "vectors_count": info.vectors_count,
                "config": {
                    "vector_size": info.config.params.vectors.size
                    if hasattr(info.config.params.vectors, "size")
                    else "unknown",
                    "distance": str(info.config.params.vectors.distance)
                    if hasattr(info.config.params.vectors, "distance")
                    else "unknown",
                },
            }
        except Exception as e:
            print(f"✗ Error getting collection info: {e}")
            return {}


class DocumentVectorStore:
    """High-level interface for document vectors in Qdrant."""

    def __init__(self, qdrant_manager: Optional[QdrantManager] = None):
        self.qdrant = qdrant_manager or QdrantManager()
        self.qdrant.ensure_collection_exists(DOCUMENTS_COLLECTION)

    def store_document_chunks(
        self,
        document_id: str,
        document_title: str,
        chunks: list[dict],  # {text, chunk_id, vector, word_count, ...}
    ) -> None:
        """Store document chunks with metadata."""
        points = []

        for idx, chunk in enumerate(chunks):
            point_id = f"{document_id}_{chunk['chunk_id']}_{idx}"

            payload = {
                "document_id": document_id,
                "document_title": document_title,
                "chunk_id": chunk.get("chunk_id", f"chunk_{idx}"),
                "text": chunk.get("text", "")[:5000],  # Limit text size
                "word_count": chunk.get("word_count", 0),
                "char_count": chunk.get("char_count", 0),
                "chunk_index": idx,
                "total_chunks": len(chunks),
            }

            points.append(
                QdrantPoint(
                    id=point_id,
                    vector=chunk["vector"],
                    payload=payload,
                )
            )

        self.qdrant.upsert_points(DOCUMENTS_COLLECTION, points)

    def search_documents(
        self,
        query_vector: list[float],
        document_id: Optional[str] = None,
        limit: int = 5,
        score_threshold: float = 0.6,
    ) -> list[QdrantSearchResult]:
        """Search document chunks."""
        filters = None
        if document_id:
            filters = {
                "must": [{"key": "document_id", "match": {"value": document_id}}]
            }

        return self.qdrant.search(
            DOCUMENTS_COLLECTION,
            query_vector,
            limit=limit,
            score_threshold=score_threshold,
            filters=filters,
        )

    def delete_document(self, document_id: str) -> None:
        """Delete all chunks of a document."""
        try:
            # Note: Qdrant doesn't support direct delete by filter easily
            # This is a placeholder - in production, you'd maintain an index
            print(f"Note: To delete document {document_id}, rebuild the collection")
        except Exception as e:
            print(f"Error deleting document: {e}")

    def get_stats(self) -> dict:
        """Get collection statistics."""
        return self.qdrant.get_collection_info(DOCUMENTS_COLLECTION)


class QuestionVectorStore:
    """High-level interface for question vectors in Qdrant."""

    def __init__(self, qdrant_manager: Optional[QdrantManager] = None):
        self.qdrant = qdrant_manager or QdrantManager()
        self.qdrant.ensure_collection_exists(QUESTIONS_COLLECTION)

    def store_questions(
        self,
        questions: list[dict],  # {id, text, vector, difficulty, ...}
    ) -> None:
        """Store question vectors."""
        points = []

        for question in questions:
            payload = {
                "question_id": question.get("id", ""),
                "text": question.get("text", "")[:5000],
                "difficulty": question.get("difficulty", "Orta"),
                "document_id": question.get("document_id", ""),
                "topic_id": question.get("topic_id", ""),
            }

            points.append(
                QdrantPoint(
                    id=question.get("id", uuid.uuid4().hex),
                    vector=question["vector"],
                    payload=payload,
                )
            )

        self.qdrant.upsert_points(QUESTIONS_COLLECTION, points)

    def search_similar_questions(
        self,
        query_vector: list[float],
        limit: int = 5,
        difficulty: Optional[str] = None,
    ) -> list[QdrantSearchResult]:
        """Search for similar questions."""
        filters = None
        if difficulty:
            filters = {"must": [{"key": "difficulty", "match": {"value": difficulty}}]}

        return self.qdrant.search(
            QUESTIONS_COLLECTION,
            query_vector,
            limit=limit,
            score_threshold=0.5,
            filters=filters,
        )

    def get_stats(self) -> dict:
        """Get collection statistics."""
        return self.qdrant.get_collection_info(QUESTIONS_COLLECTION)


# Global instances
_qdrant_manager = None
_document_store = None
_question_store = None


def get_qdrant_manager() -> QdrantManager:
    """Get or create Qdrant manager (singleton)."""
    global _qdrant_manager
    if _qdrant_manager is None:
        _qdrant_manager = QdrantManager()
    return _qdrant_manager


def get_document_store() -> DocumentVectorStore:
    """Get or create document vector store."""
    global _document_store
    if _document_store is None:
        _document_store = DocumentVectorStore(get_qdrant_manager())
    return _document_store


def get_question_store() -> QuestionVectorStore:
    """Get or create question vector store."""
    global _question_store
    if _question_store is None:
        _question_store = QuestionVectorStore(get_qdrant_manager())
    return _question_store
