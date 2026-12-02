"""Text embedding service using sentence-transformers for semantic similarity."""

import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import engine
from app.services.text_chunker import TextChunk, chunk_document

# Default embedding model
DEFAULT_MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"

# Embedding dimensions for the default model
DEFAULT_EMBEDDING_DIM = 384


@dataclass(frozen=True, slots=True)
class EmbeddingVector:
    """A text embedding vector."""

    vector_id: str
    text_chunk_id: str
    document_id: str
    vector: list[float]
    model_name: str
    created_at: str


@dataclass(frozen=True, slots=True)
class EmbeddingSearchResult:
    """Result from embedding similarity search."""

    chunk_id: str
    document_id: str
    text: str
    similarity_score: float
    chunk_index: int


class EmbeddingModel:
    """Wrapper for sentence-transformers model with caching."""
    
    _instance = None
    _model = None
    _model_name = None
    
    def __new__(cls, model_name: str = DEFAULT_MODEL_NAME):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, model_name: str = DEFAULT_MODEL_NAME):
        if EmbeddingModel._model is None or EmbeddingModel._model_name != model_name:
            self._load_model(model_name)
    
    def _load_model(self, model_name: str) -> None:
        """Load the sentence-transformers model."""
        try:
            from sentence_transformers import SentenceTransformer
            EmbeddingModel._model = SentenceTransformer(model_name)
            EmbeddingModel._model_name = model_name
            print(f"Embedding model '{model_name}' loaded successfully.")
        except ImportError:
            raise ImportError(
                "sentence-transformers not installed. "
                "Run: pip install sentence-transformers"
            )
        except Exception as e:
            raise RuntimeError(f"Failed to load model '{model_name}': {e}")
    
    @property
    def model(self):
        """Get the loaded model."""
        if EmbeddingModel._model is None:
            self._load_model(DEFAULT_MODEL_NAME)
        return EmbeddingModel._model
    
    @property
    def embedding_dim(self) -> int:
        """Get embedding dimension."""
        return self.model.get_sentence_embedding_dimension()
    
    def encode(
        self, 
        texts: list[str], 
        normalize: bool = True,
        show_progress: bool = False
    ) -> np.ndarray:
        """
        Encode texts into embeddings.
        
        Args:
            texts: List of texts to encode
            normalize: Whether to L2 normalize embeddings
            show_progress: Show progress bar
            
        Returns:
            numpy array of embeddings
        """
        if not texts:
            return np.array([])
        
        embeddings = self.model.encode(
            texts,
            normalize_embeddings=normalize,
            show_progress_bar=show_progress,
        )
        
        return embeddings
    
    def encode_single(self, text: str, normalize: bool = True) -> np.ndarray:
        """Encode a single text."""
        return self.encode([text], normalize=normalize)[0]


class EmbeddingService:
    """Service for managing text embeddings and similarity search."""
    
    def __init__(self, model_name: Optional[str] = None):
        self.model = EmbeddingModel(model_name or DEFAULT_MODEL_NAME)
    
    @property
    def embedding_dim(self) -> int:
        return self.model.embedding_dim
    
    def embed_texts(
        self, 
        texts: list[str],
        document_id: str,
        chunk_ids: Optional[list[str]] = None,
    ) -> list[EmbeddingVector]:
        """
        Embed multiple texts and store in database.
        
        Args:
            texts: List of text chunks to embed
            document_id: Document ID these chunks belong to
            chunk_ids: Optional chunk IDs (auto-generated if not provided)
            
        Returns:
            List of EmbeddingVector objects
        """
        if not texts:
            return []
        
        # Generate embeddings
        embeddings = self.model.encode(texts, normalize=True)
        
        # Generate vector IDs and timestamps
        vector_ids = [uuid.uuid4().hex for _ in range(len(texts))]
        from datetime import datetime, timezone
        timestamps = [datetime.now(timezone.utc).isoformat() for _ in range(len(texts))]
        
        # Default chunk IDs
        if chunk_ids is None:
            chunk_ids = [f"chunk_{i:04d}" for i in range(len(texts))]
        
        # Create vector objects
        vectors = []
        for i, (text, emb, vid, ts, cid) in enumerate(zip(texts, embeddings, vector_ids, timestamps, chunk_ids)):
            vectors.append(EmbeddingVector(
                vector_id=vid,
                text_chunk_id=cid,
                document_id=document_id,
                vector=emb.tolist(),
                model_name=DEFAULT_MODEL_NAME,
                created_at=ts,
            ))
        
        # Store in database
        self._store_embeddings(vectors)
        
        return vectors
    
    def embed_chunks(
        self, 
        chunks: list[TextChunk],
        document_id: str,
    ) -> list[EmbeddingVector]:
        """
        Embed TextChunk objects.
        
        Args:
            chunks: List of TextChunk objects
            document_id: Document ID
            
        Returns:
            List of EmbeddingVector objects
        """
        texts = [chunk.text for chunk in chunks]
        chunk_ids = [f"chunk_{c.chunk_id}" if isinstance(c.chunk_id, int) else c.chunk_id for c in chunks]
        
        vectors = self.embed_texts(texts, document_id, chunk_ids)
        
        # Qdrant'a kaydedilecek chunk'ları hazırla
        self._store_to_qdrant(chunks, vectors, document_id)
        
        return vectors
    
    def _store_to_qdrant(
        self,
        chunks: list[TextChunk],
        vectors: list[EmbeddingVector],
        document_id: str,
    ) -> None:
        """Store chunks to Qdrant with metadata."""
        try:
            from app.services.qdrant_manager import get_document_store
            
            # Chunk'ları Qdrant formatına çevir
            qdrant_chunks = []
            for chunk, vector in zip(chunks, vectors):
                qdrant_chunks.append({
                    "text": chunk.text,
                    "chunk_id": chunk.chunk_id,
                    "vector": vector.vector,
                    "word_count": chunk.word_count,
                    "char_count": chunk.char_count,
                })
            
            # Qdrant'a kaydet
            store = get_document_store()
            store.store_document_chunks(document_id, "", qdrant_chunks)
            
        except Exception as e:
            print(f"Qdrant storage error: {e}")
            # Devam et, Qdrant opsiyonel
    
    def embed_document_text(
        self,
        text: str,
        document_id: str,
        chunk_size: int = 1000,
        overlap: int = 200,
    ) -> list[EmbeddingVector]:
        """
        Embed full document text (auto-chunks and embeds).
        
        Args:
            text: Full document text
            document_id: Document ID
            chunk_size: Size of each chunk
            overlap: Overlap between chunks
            
        Returns:
            List of EmbeddingVector objects
        """
        # Chunk the document
        chunks = chunk_document(text, chunk_size=chunk_size, chunk_overlap=overlap)
        
        return self.embed_chunks(chunks, document_id)
    
    def _store_embeddings(self, vectors: list[EmbeddingVector]) -> None:
        """Store embeddings in PostgreSQL."""
        try:
            with engine.begin() as conn:
                for vec in vectors:
                    # Convert vector to PostgreSQL array format
                    vector_str = "[" + ",".join(str(x) for x in vec.vector) + "]"
                    
                    conn.execute(
                        text("""
                            INSERT INTO document_embeddings 
                            (id, vector, model_name, text_chunk_id, document_id, created_at)
                            VALUES 
                            (:id, :vector::vector, :model, :chunk_id, :doc_id, :created_at)
                            ON CONFLICT (id) DO NOTHING
                        """),
                        {
                            "id": vec.vector_id,
                            "vector": vector_str,
                            "model": vec.model_name,
                            "chunk_id": vec.text_chunk_id,
                            "doc_id": vec.document_id,
                            "created_at": vec.created_at,
                        },
                    )
        except Exception as e:
            print(f"Error storing embeddings: {e}")
            # Continue without failing - embeddings are supplementary
    
    def cosine_similarity(self, vec1: list[float], vec2: list[float]) -> float:
        """Calculate cosine similarity between two vectors."""
        a = np.array(vec1)
        b = np.array(vec2)
        
        # L2 normalize (already normalized, but just in case)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        
        if norm_a == 0 or norm_b == 0:
            return 0.0
        
        return float(np.dot(a, b) / (norm_a * norm_b))
    
    def search_similar(
        self,
        query: str,
        document_id: str,
        top_k: int = 5,
    ) -> list[EmbeddingSearchResult]:
        """
        Search for similar chunks in a document.
        
        Args:
            query: Search query
            document_id: Document to search in
            top_k: Number of results to return
            
        Returns:
            List of most similar chunks
        """
        # Embed query
        query_embedding = self.model.encode_single(query, normalize=True)
        
        try:
            with engine.begin() as conn:
                # Get all embeddings for document
                result = conn.execute(
                    text("""
                        SELECT id, text_chunk_id, vector::text, document_id
                        FROM document_embeddings
                        WHERE document_id = :doc_id
                        ORDER BY created_at DESC
                    """),
                    {"doc_id": document_id},
                )
                
                rows = result.fetchall()
                
                if not rows:
                    return []
                
                # Calculate similarities
                similarities: list[EmbeddingSearchResult] = []
                
                for row in rows:
                    chunk_id = row[1]
                    doc_id = row[3]
                    
                    # Parse vector from PostgreSQL array format "[x,y,z]"
                    vector_str = row[2].strip("[]")
                    doc_vector = [float(x) for x in vector_str.split(",")]
                    
                    # Calculate similarity
                    sim = self.cosine_similarity(query_embedding.tolist(), doc_vector)
                    
                    # Get chunk text (from text_chunks table if exists, else placeholder)
                    chunk_text = self._get_chunk_text(conn, chunk_id, doc_id)
                    
                    similarities.append(EmbeddingSearchResult(
                        chunk_id=chunk_id,
                        document_id=doc_id,
                        text=chunk_text[:500] if chunk_text else "",
                        similarity_score=sim,
                        chunk_index=0,
                    ))
                
                # Sort by similarity and return top_k
                similarities.sort(key=lambda x: x.similarity_score, reverse=True)
                
                return similarities[:top_k]
                
        except Exception as e:
            print(f"Search error: {e}")
            return []
    
    def _get_chunk_text(self, conn, chunk_id: str, document_id: str) -> str:
        """Get chunk text from database."""
        try:
            result = conn.execute(
                text("""
                    SELECT text FROM document_text_chunks
                    WHERE chunk_id = :chunk_id AND document_id = :doc_id
                """),
                {"chunk_id": chunk_id, "doc_id": document_id},
            )
            row = result.fetchone()
            return row[0] if row else ""
        except Exception:
            return ""
    
    def get_embedding_stats(self, document_id: str) -> dict:
        """Get embedding statistics for a document."""
        try:
            with engine.begin() as conn:
                result = conn.execute(
                    text("""
                        SELECT 
                            COUNT(*) as count,
                            AVG(array_length(vector, 1)) as avg_dim
                        FROM document_embeddings
                        WHERE document_id = :doc_id
                    """),
                    {"doc_id": document_id},
                )
                
                row = result.fetchone()
                return {
                    "vector_count": row[0] or 0,
                    "embedding_dim": row[1] or self.embedding_dim,
                    "model_name": DEFAULT_MODEL_NAME,
                }
        except Exception:
            return {
                "vector_count": 0,
                "embedding_dim": self.embedding_dim,
                "model_name": DEFAULT_MODEL_NAME,
            }


# Convenience function for quick embedding
def embed_query(query: str) -> list[float]:
    """
    Embed a single query text.
    
    Args:
        query: Text to embed
        
    Returns:
        Embedding vector as list
    """
    service = EmbeddingService()
    embedding = service.model.encode_single(query, normalize=True)
    return embedding.tolist()


def find_similar_chunks(
    query: str,
    document_id: str,
    top_k: int = 5,
) -> list[EmbeddingSearchResult]:
    """
    Find chunks similar to query in a document.
    
    Args:
        query: Search query
        document_id: Document to search
        top_k: Number of results
        
    Returns:
        List of similar chunks with scores
    """
    service = EmbeddingService()
    return service.search_similar(query, document_id, top_k)