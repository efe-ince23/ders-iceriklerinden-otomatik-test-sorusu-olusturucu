"""Text chunking utilities for semantic document processing."""

import re
from dataclasses import dataclass
from typing import Generator, Optional


@dataclass(frozen=True, slots=True)
class TextChunk:
    """A semantic chunk of text from a document."""

    text: str
    chunk_id: str
    start_position: int
    end_position: int
    word_count: int
    char_count: int
    chunk_index: int
    total_chunks: int
    source_title: Optional[str] = None


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    """Configuration for text chunking strategy."""

    chunk_size: int = 1000  # Max characters per chunk
    chunk_overlap: int = 200  # Overlap between chunks
    min_chunk_size: int = 200  # Minimum chunk size
    preserve_paragraphs: bool = True
    split_on_headings: bool = True
    max_sentence_chunk: bool = True  # Don't split mid-sentence
    separators: tuple[str, ...] = ("\n\n", "\n", ". ", "! ", "? ", "; ", ", ")


def split_into_sentences(text: str) -> list[str]:
    """Split text into sentences while preserving Turkish punctuation."""
    # Türkçe ve İngilizce noktalama ile böl
    sentence_pattern = r'(?<=[.!?])\s+'
    sentences = re.split(sentence_pattern, text)
    
    # Paragrafları da koru
    paragraphs = []
    for sentence in sentences:
        if "\n" in sentence:
            parts = re.split(r'\n+', sentence)
            paragraphs.extend([p.strip() for p in parts if p.strip()])
        else:
            paragraphs.append(sentence.strip())
    
    return [p for p in paragraphs if p]


def split_into_paragraphs(text: str) -> list[tuple[str, int, int]]:
    """Split text into paragraphs with their positions."""
    paragraphs: list[tuple[str, int, int]] = []
    
    # Çift newline ile böl (paragraf ayırıcı)
    pattern = r'(\n\s*\n)'
    parts = re.split(pattern, text)
    
    current_pos = 0
    for i, part in enumerate(parts):
        if i % 2 == 0:  # Normal metin parçası
            if part.strip():
                start = text.find(part, current_pos)
                end = start + len(part)
                paragraphs.append((part.strip(), start, end))
                current_pos = end
        else:  # Separator (\n\n)
            current_pos += len(part)
    
    return paragraphs


def split_on_headings(text: str) -> list[tuple[str, int, int]]:
    """Split text on headings (ÜNİTE, KONU, etc.)."""
    segments: list[tuple[str, int, int]] = []
    
    # Başlık kalıpları
    heading_patterns = [
        r'\d+\.\s*ÜNİTE\b',
        r'\d+\.\s*KONU\b',
        r'^[IVX]+\.\s',
        r'^\d+\.\d*\.\s',
        r'^#{1,6}\s',
    ]
    
    combined_pattern = '|'.join(heading_patterns)
    lines = text.split('\n')
    
    current_segment = ""
    current_start = 0
    
    for i, line in enumerate(lines):
        is_heading = bool(re.match(combined_pattern, line.strip(), re.IGNORECASE))
        
        if is_heading and current_segment.strip():
            # Önceki segmenti kaydet
            start_pos = text.find(current_segment, current_start)
            segments.append((current_segment.strip(), start_pos, start_pos + len(current_segment)))
            current_segment = line
            current_start = start_pos + len(current_segment)
        else:
            current_segment += ("\n" if current_segment else "") + line
    
    # Son segmenti kaydet
    if current_segment.strip():
        start_pos = text.find(current_segment, current_start)
        segments.append((current_segment.strip(), start_pos, start_pos + len(current_segment)))
    
    return segments


class TextChunker:
    """Advanced text chunker for semantic document processing."""
    
    def __init__(self, config: Optional[ChunkingConfig] = None):
        self.config = config or ChunkingConfig()
    
    def chunk_text(self, text: str, source_title: Optional[str] = None) -> list[TextChunk]:
        """
        Split text into semantic chunks.
        
        Args:
            text: Full document text
            source_title: Optional document/section title
            
        Returns:
            List of semantic text chunks
        """
        if not text.strip():
            return []
        
        chunks: list[TextChunk] = []
        
        # 1. Başlıklara göre böl (opsiyonel)
        if self.config.split_on_headings:
            segments = split_on_headings(text)
        else:
            segments = [(text, 0, len(text))]
        
        # 2. Her segmenti ayrı ayrı chunkla
        for seg_idx, (segment, seg_start, seg_end) in enumerate(segments):
            if len(segment) < self.config.min_chunk_size:
                # Çok küçük segment - bir sonrakine ekle veya tek chunk yap
                if chunks and seg_idx < len(segments) - 1:
                    # Bir sonraki segmente ekle
                    continue
                elif not chunks:
                    chunks.append(self._create_single_chunk(
                        text, source_title, 0, len(text), 0, 1
                    ))
                continue
            
            segment_chunks = self._chunk_segment(
                segment, source_title, seg_start
            )
            chunks.extend(segment_chunks)
        
        # Chunk ID'lerini ve toplam sayıyı güncelle
        for i, chunk in enumerate(chunks):
            chunks[i] = TextChunk(
                text=chunk.text,
                chunk_id=f"chunk_{i+1:04d}",
                start_position=chunk.start_position,
                end_position=chunk.end_position,
                word_count=chunk.word_count,
                char_count=chunk.char_count,
                chunk_index=i,
                total_chunks=len(chunks),
                source_title=chunk.source_title,
            )
        
        return chunks
    
    def _chunk_segment(
        self, 
        segment: str, 
        source_title: Optional[str],
        offset: int
    ) -> list[TextChunk]:
        """Chunk a single segment with overlap."""
        chunks: list[TextChunk] = []
        
        # Paragraf bazlı yaklaşım
        if self.config.preserve_paragraphs:
            paragraphs = split_into_paragraphs(segment)
            
            current_chunk = ""
            current_start = 0
            
            for para_idx, (para, para_start, para_end) in enumerate(paragraphs):
                para_offset = offset + para_start
                
                # Paragraf çok büyükse cümlelere böl
                if len(para) > self.config.chunk_size:
                    sentences = split_into_sentences(para)
                    for sent_idx, sentence in enumerate(sentences):
                        sent_offset = para_offset + para.find(sentence)
                        
                        if len(current_chunk) + len(sentence) <= self.config.chunk_size:
                            current_chunk += (" " if current_chunk else "") + sentence
                        else:
                            if current_chunk:
                                chunks.append(self._create_chunk(
                                    current_chunk, source_title, 
                                    offset + current_start, 
                                    offset + current_start + len(current_chunk),
                                    len(chunks)
                                ))
                            
                            # Overlap ile başlangıç
                            overlap_start = max(0, len(current_chunk) - self.config.chunk_overlap)
                            if overlap_start > 0:
                                current_chunk = current_chunk[overlap_start:]
                                current_start = current_start + len(current_chunk) - overlap_start
                            else:
                                current_chunk = sentence
                                current_start = sent_offset
                else:
                    # Normal paragraf
                    if len(current_chunk) + len(para) <= self.config.chunk_size:
                        current_chunk += ("\n\n" if current_chunk else "") + para
                    else:
                        if current_chunk:
                            chunks.append(self._create_chunk(
                                current_chunk, source_title,
                                offset + current_start,
                                offset + current_start + len(current_chunk),
                                len(chunks)
                            ))
                        
                        # Overlap
                        overlap_start = max(0, len(current_chunk) - self.config.chunk_overlap)
                        if overlap_start > 0 and len(current_chunk) > self.config.chunk_overlap:
                            current_chunk = current_chunk[overlap_start:]
                            current_start = current_start + len(current_chunk) - overlap_start
                        else:
                            current_chunk = para
                            current_start = para_offset
            
            # Son chunk
            if current_chunk.strip() and len(current_chunk.strip()) >= self.config.min_chunk_size:
                chunks.append(self._create_chunk(
                    current_chunk.strip(), source_title,
                    offset + current_start,
                    offset + current_start + len(current_chunk),
                    len(chunks)
                ))
        
        return chunks
    
    def _create_single_chunk(
        self,
        text: str,
        source_title: Optional[str],
        start: int,
        end: int,
        index: int,
        total: int
    ) -> TextChunk:
        """Create a single chunk from full text."""
        clean_text = text.strip()
        return TextChunk(
            text=clean_text,
            chunk_id=f"chunk_{index:04d}",
            start_position=start,
            end_position=end,
            word_count=len(clean_text.split()),
            char_count=len(clean_text),
            chunk_index=index,
            total_chunks=total,
            source_title=source_title,
        )
    
    def _create_chunk(
        self,
        text: str,
        source_title: Optional[str],
        start: int,
        end: int,
        index: int
    ) -> TextChunk:
        """Create a single chunk."""
        clean_text = text.strip()
        return TextChunk(
            text=clean_text,
            chunk_id=f"chunk_{index:04d}",
            start_position=start,
            end_position=end,
            word_count=len(clean_text.split()),
            char_count=len(clean_text),
            chunk_index=index,
            total_chunks=0,  # Will be updated later
            source_title=source_title,
        )
    
    def chunk_with_sources(
        self, 
        text: str, 
        topics: list[tuple[str, int, int]]
    ) -> dict[str, list[TextChunk]]:
        """
        Chunk text with topic-based source tracking.
        
        Returns dict mapping topic title to its chunks.
        """
        result: dict[str, list[TextChunk]] = {}
        
        for title, start, end in topics:
            topic_text = text[start:end]
            chunks = self.chunk_text(topic_text, source_title=title)
            result[title] = chunks
        
        return result


def chunk_document(
    text: str,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
    source_title: Optional[str] = None,
) -> list[TextChunk]:
    """
    Convenience function for basic text chunking.
    
    Args:
        text: Document text to chunk
        chunk_size: Maximum characters per chunk
        chunk_overlap: Overlap between chunks
        source_title: Optional document title
        
    Returns:
        List of text chunks
    """
    config = ChunkingConfig(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        split_on_headings=True,
    )
    
    chunker = TextChunker(config)
    return chunker.chunk_text(text, source_title)


def analyze_chunk_quality(chunks: list[TextChunk]) -> dict:
    """Analyze the quality of generated chunks."""
    if not chunks:
        return {"status": "empty", "chunks": 0}
    
    char_counts = [c.char_count for c in chunks]
    word_counts = [c.word_count for c in chunks]
    
    return {
        "total_chunks": len(chunks),
        "avg_char_count": sum(char_counts) / len(char_counts),
        "min_char_count": min(char_counts),
        "max_char_count": max(char_counts),
        "avg_word_count": sum(word_counts) / len(word_counts),
        "total_chars": sum(char_counts),
        "total_words": sum(word_counts),
        "coverage": chunks[-1].end_position if chunks else 0,
        "status": "good" if min(char_counts) >= 200 else "check",
    }