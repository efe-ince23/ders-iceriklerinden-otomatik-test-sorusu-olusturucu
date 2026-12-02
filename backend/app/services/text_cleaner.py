"""Text cleaning and formatting utilities for extracted document content."""

import re
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True, slots=True)
class CleanedText:
    """Result of cleaning extracted text."""

    text: str
    original_length: int
    cleaned_length: int
    removed_ratio: float


def _normalize_whitespace(text: str) -> str:
    """Normalize whitespace: remove excessive spaces while preserving paragraph structure."""
    # Her satırdaki gereksiz boşlukları temizle
    lines = text.split("\n")
    cleaned_lines = []
    
    for line in lines:
        # Satır başı ve sonundaki boşlukları kaldır
        stripped = line.strip()
        # Birden fazla boşluğu tek boşluğa dönüştür
        collapsed = re.sub(r"[ \t]+", " ", stripped)
        if collapsed:
            cleaned_lines.append(collapsed)
    
    # Paragrafları koru, boş satırları tek satıra düşür
    result = "\n\n".join(cleaned_lines)
    return result


def _remove_repeated_chars(text: str) -> str:
    """Remove repeated characters like '.....', '------', '====' etc."""
    # 4 veya daha fazla aynı karakteri 2'ye düşür
    # Nokta, tire, alt çizgi, eşittir, yıldız
    repeated_patterns = [
        r"\.{4,}",  # .....
        r"-{4,}",   # -----
        r"_{4,}",   # _____
        r"={4,}",   # =====
        r"\*{4,}",  # *****
        r"~{4,}",   # ~~~~~
        r"# {4,}",  # ####
    ]
    
    for pattern in repeated_patterns:
        text = re.sub(pattern, lambda m: m.group(0)[0] * 2, text)
    
    return text


def _remove_page_breaks(text: str) -> str:
    """Remove page break markers while preserving content."""
    # Yaygın sayfa sonu işaretleri
    patterns = [
        r"\f",           # Form feed (sayfa sonu)
        r"\[SAYFA \d+\]",  # [SAYFA 1]
        r"Page \d+",     # Page 1
        r"Page\s+\d+",
        r"\s*-\s*\d+\s*-", # - 15 -
    ]
    
    for pattern in patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE)
    
    return text


def _remove_header_footer(text: str) -> str:
    """Remove common header/footer patterns."""
    # Tekrar eden satırlar (muhtemelen header/footer)
    lines = text.split("\n")
    unique_lines = []
    seen = set()
    
    for line in lines:
        stripped = line.strip()
        # Çok kısa satırlar (tek kelime) muhtemelen footer değil
        if len(stripped) > 15 or stripped not in seen:
            unique_lines.append(line)
            seen.add(stripped)
        elif stripped and len(stripped) < 5:
            # Çok kısa ama daha önce görülmemiş - koru
            unique_lines.append(line)
            seen.add(stripped)
    
    return "\n".join(unique_lines)


def _remove_special_chars(text: str) -> str:
    """Remove special formatting characters while preserving Turkish characters."""
    # Yaygın temizleme
    replacements = {
        r"[\u201c\u201d]": '"',  # Left/right double quotes to straight quote
        r"[\u2018\u2019]": "'",  # Left/right single quotes to straight quote
        r"\xa0": " ",   # Non-breaking space
        r"\u200b": "",  # Zero-width space
        r"\u2003": " ", # Em space
        r"\u2002": " ", # En space
    }
    
    for pattern, replacement in replacements.items():
        text = re.sub(pattern, replacement, text)
    
    return text


def _fix_turkish_chars(text: str) -> str:
    """Fix common encoding issues with Turkish characters."""
    replacements = {
        "Ã¼": "ü",
        "Ã§": "ç",
        "Ä�": "ğ",
        "Ã¶": "ö",
        "Ä±": "ı",
        "Å": "ş",
        "Ãœ": "Ü",
        "Ã‡": "Ç",
        "Äž": "Ğ",
        "Ã–": "Ö",
        "Ä°": "I",
        "Åž": "Ş",
    }
    
    for wrong, correct in replacements.items():
        text = text.replace(wrong, correct)
    
    return text


def _remove_garbage(text: str) -> str:
    """Remove meaningless content patterns."""
    # OCR veya kopya hatası olabilecek patternler
    garbage_patterns = [
        r"\[?\]?",  # Tek başına köşeli parantez
        r"^\s*[\(\)\[\]{}]+\s*$",  # Sadece parantez içeren satırlar
        r"http[s]?://\S+",  # URL'ler (opsiyonel, içerik olarak korunabilir)
        r"\[\d+\]",  # [1], [2] gibi referans numaraları
        r"^\s*\d+\s*$",  # Sadece rakam içeren satırlar
    ]
    
    for pattern in garbage_patterns:
        text = re.sub(pattern, "", text, flags=re.MULTILINE)
    
    return text


def _preserve_paragraphs(text: str) -> str:
    """Ensure proper paragraph separation."""
    # Birden fazla yeni satırı tek paragraf ayırıcısına dönüştür
    text = re.sub(r"\n{3,}", "\n\n", text)
    
    # Satır sonunda gereksiz boşlukları kaldır
    text = re.sub(r" +\n", "\n", text)
    
    return text


def clean_extracted_text(
    text: str,
    *,
    remove_urls: bool = False,
    remove_references: bool = True,
    preserve_structure: bool = True,
) -> CleanedText:
    """
    Clean and normalize extracted text from documents.
    
    Args:
        text: Raw extracted text
        remove_urls: Whether to remove URLs from text
        remove_references: Whether to remove reference numbers like [1], [2]
        preserve_structure: Whether to preserve paragraph structure
    
    Returns:
        CleanedText with original and cleaned content
    """
    original_length = len(text)
    
    # 1. Özel karakterleri temizle
    text = _remove_special_chars(text)
    
    # 2. Türkçe karakter sorunlarını düzelt
    text = _fix_turkish_chars(text)
    
    # 3. Sayfa sonu işaretlerini kaldır
    if preserve_structure:
        text = _remove_page_breaks(text)
    
    # 4. Tekrar eden karakterleri temizle
    text = _remove_repeated_chars(text)
    
    # 5. Anlamsız içeriği kaldır
    if remove_references:
        text = _remove_garbage(text)
    
    # 6. Header/footer benzeri tekrar eden satırları temizle
    if preserve_structure:
        text = _remove_header_footer(text)
    
    # 7. Boşlukları normalize et
    text = _normalize_whitespace(text)
    
    # 8. Paragraf yapısını koru
    if preserve_structure:
        text = _preserve_paragraphs(text)
    
    # 9. URL'leri kaldır (opsiyonel)
    if remove_urls:
        text = re.sub(r"https?://\S+", "", text)
    
    # Son temizlik: gereksiz boş satırlar
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    
    cleaned_length = len(text)
    removed_ratio = (original_length - cleaned_length) / original_length if original_length > 0 else 0
    
    return CleanedText(
        text=text,
        original_length=original_length,
        cleaned_length=cleaned_length,
        removed_ratio=round(removed_ratio, 4),
    )


def truncate_for_question_generation(text: str, max_chars: int = 50000) -> str:
    """
    Truncate text to a maximum length for question generation.
    Truncates at the last complete sentence before the limit.
    """
    if len(text) <= max_chars:
        return text
    
    truncated = text[:max_chars]
    
    # Son cümleyi bul ve oradan kes
    last_period = truncated.rfind(".")
    last_newline = truncated.rfind("\n\n")
    cutoff = max(last_period, last_newline)
    
    if cutoff > max_chars * 0.8:  # En az %80'i koru
        return text[:cutoff + 1]
    
    return truncated.strip()


# Convenience function for simple cleaning
def quick_clean(text: str) -> str:
    """Quick text cleaning without granular options."""
    result = clean_extracted_text(text)
    return result.text