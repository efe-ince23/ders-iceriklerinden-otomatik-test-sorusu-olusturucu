"""Text extraction from PDF, DOCX, and PPTX files."""

from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document
from pptx import Presentation

from app.services.text_cleaner import clean_extracted_text, truncate_for_question_generation


@dataclass(frozen=True, slots=True)
class ExtractedText:
    """Result of extracting text from a document."""

    text: str
    unit_count: int
    unit_label: str
    character_count: int


def _extract_pdf_text(file_path: Path) -> ExtractedText:
    """Extract text from PDF using PyMuPDF."""
    doc = fitz.open(file_path)
    
    if doc.is_encrypted:
        raise ValueError("Şifreli PDF dosyaları desteklenmiyor.")
    
    page_count = len(doc)
    if page_count == 0:
        raise ValueError("PDF dosyasında sayfa bulunamadı.")
    
    text_chunks: list[str] = []
    for page in doc:
        text = page.get_text("text", sort=True)
        if text and text.strip():
            text_chunks.append(text.strip())
    
    doc.close()
    
    raw_text = "\n\n".join(text_chunks)
    
    # Metni temizle
    cleaned = clean_extracted_text(raw_text, remove_references=True)
    
    char_count = len(cleaned.text)
    if char_count == 0:
        raise ValueError(
            "PDF dosyası içinde okunabilir metin bulunamadı. "
            "Yalnızca taranmış görsellerden oluşan PDF'ler henüz desteklenmiyor."
        )
    
    return ExtractedText(
        text=cleaned.text,
        unit_count=page_count,
        unit_label="sayfa",
        character_count=char_count,
    )


def _extract_docx_text(file_path: Path) -> ExtractedText:
    """Extract text from DOCX using python-docx."""
    document = Document(file_path)
    
    text_chunks: list[str] = []
    
    # Paragrafları al
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            text_chunks.append(text)
    
    # Tabloları al
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    text_chunks.append(cell_text)
    
    raw_text = "\n\n".join(text_chunks)
    
    # Metni temizle
    cleaned = clean_extracted_text(raw_text)
    
    char_count = len(cleaned.text)
    if char_count == 0:
        raise ValueError("DOCX dosyası içinde okunabilir metin bulunamadı.")
    
    return ExtractedText(
        text=cleaned.text,
        unit_count=len(text_chunks),
        unit_label="paragraf",
        character_count=char_count,
    )


def _extract_pptx_text(file_path: Path) -> ExtractedText:
    """Extract text from PPTX using python-pptx."""
    presentation = Presentation(file_path)
    
    slide_count = len(presentation.slides)
    if slide_count == 0:
        raise ValueError("PPTX dosyasında slayt bulunamadı.")
    
    text_chunks: list[str] = []
    
    for slide in presentation.slides:
        # Slayt içindeki şekillerin metinlerini al
        for shape in slide.shapes:
            if shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    text_chunks.append(text)
            
            # Tabloları al
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        if cell_text:
                            text_chunks.append(cell_text)
    
    raw_text = "\n\n".join(text_chunks)
    
    # Metni temizle
    cleaned = clean_extracted_text(raw_text)
    
    char_count = len(cleaned.text)
    if char_count == 0:
        raise ValueError("PPTX dosyası içinde okunabilir metin bulunamadı.")
    
    return ExtractedText(
        text=cleaned.text,
        unit_count=slide_count,
        unit_label="slayt",
        character_count=char_count,
    )


_EXTRACTORS = {
    ".pdf": _extract_pdf_text,
    ".docx": _extract_docx_text,
    ".pptx": _extract_pptx_text,
}


def extract_text(file_path: Path, extension: str) -> ExtractedText:
    """Extract text from a document file based on its extension."""
    extractor = _EXTRACTORS.get(extension)
    if extractor is None:
        raise ValueError("Desteklenmeyen dosya formatı.")
    return extractor(file_path)