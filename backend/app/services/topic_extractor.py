"""Topic and subtitle extraction from document text using NLP and pattern matching."""

import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True, slots=True)
class Topic:
    """A topic/subtopic extracted from document content."""

    title: str
    level: int  # 1 = main topic, 2 = subtopic, 3 = sub-subtopic
    summary: Optional[str] = None
    start_position: int = 0
    end_position: int = 0
    parent_topic: Optional[str] = None


@dataclass
class TopicExtractionResult:
    """Result of topic extraction process."""

    topics: list[Topic]
    full_text_length: int
    topics_found: int
    extraction_method: str  # "rule_based", "ai_fallback", "hybrid"


class HeadingPatternExtractor(ABC):
    """Base class for heading pattern detection strategies."""
    
    @abstractmethod
    def extract_headings(self, text: str) -> list[tuple[str, int, int]]:
        """Extract headings with their levels and positions."""
        pass


class RuleBasedHeadingExtractor(HeadingPatternExtractor):
    """
    Rule-based heading extraction using common patterns.
    Works without AI for basic document structures.
    """
    
    # Heading patterns - ordered by specificity
    ROMAN_NUMERAL = re.compile(r"^(I{1,3}|IV|V|VI{0,3}|IX|X{1,3})\.?\s+(.+)$", re.MULTILINE)
    LETTER_PATTERN = re.compile(r"^([A-ZĞÜŞİÖÇ])\.?\s+(.+)$", re.MULTILINE)
    NUMBER_PATTERN = re.compile(r"^(\d+\.?\d*\.?)\s+(.+)$", re.MULTILINE)
    BULLET_PATTERN = re.compile(r"^[\•\-\*\•]\s+(.+)$", re.MULTILINE)
    UNDERLINE_HEADING = re.compile(r"^(.+)\n[=\-]{3,}$", re.MULTILINE)
    MARKDOWN_HEADING = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

    # Turkish education patterns
    UNIT_PATTERN = re.compile(r"^(\d+)\.?\s*ÜNİTE\.?\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
    LESSON_PATTERN = re.compile(r"^(\d+)\.?\s*KONU\.?\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
    TITLE_PATTERN = re.compile(r"^([A-ZĞÜŞİÖÇ][A-ZĞÜŞİÖÇa-zğüşöçı\s]{5,50})$", re.MULTILINE)

    # Additional patterns for better detection
    SECTION_PATTERN = re.compile(r"^BÖLÜM\s*\d+[:\.\s]*(.+)$", re.IGNORECASE | re.MULTILINE)
    CHAPTER_PATTERN = re.compile(r"^BÖLÜM\s*\d+[:\.\s]*(.+)$", re.IGNORECASE | re.MULTILINE)
    PARENTHESIS_PATTERN = re.compile(r"^(\d+)\)\s+(.+)$", re.MULTILINE)
    BRACKET_PATTERN = re.compile(r"^\[(\d+)\]\s+(.+)$", re.MULTILINE)
    DASH_PATTERN = re.compile(r"^[-–—]\s+(.+)$", re.MULTILINE)
    
    def __init__(self, min_heading_length: int = 3, max_heading_length: int = 80):
        self.min_heading_length = min_heading_length
        self.max_heading_length = max_heading_length
    
    def _is_valid_heading(self, text: str) -> bool:
        """Check if extracted text looks like a heading."""
        stripped = text.strip()
        if len(stripped) < self.min_heading_length:
            return False
        if len(stripped) > self.max_heading_length:
            return False
        # Heading shouldn't be a complete sentence (no period at end)
        if stripped.endswith(".") and not stripped.startswith(("http", "www")):
            return False
        # Shouldn't contain multiple sentences
        if ". " in stripped or "? " in stripped:
            return False
        return True
    
    def _get_level_from_pattern(self, match_type: str) -> int:
        """Determine heading level based on pattern type."""
        level_map = {
            "unit": 1,
            "lesson": 1,
            "section": 1,
            "chapter": 1,
            "roman": 1,
            "letter": 2,
            "number": 2,
            "parenthesis": 2,
            "bracket": 2,
            "markdown": 0,  # Will be calculated from # count
            "bullet": 3,
            "dash": 3,
            "underline": 1,
            "title": 1,
        }
        return level_map.get(match_type, 2)
    
    def extract_headings(self, text: str) -> list[tuple[str, int, int]]:
        """Extract all headings from text."""
        headings: list[tuple[str, int, int]] = []
        seen_titles = set()

        # 1. ÜNİTE pattern (highest priority - Turkish education standard)
        for match in self.UNIT_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 1, match.start()))
                seen_titles.add(title)

        # 2. KONU pattern (Turkish education standard)
        for match in self.LESSON_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 1, match.start()))
                seen_titles.add(title)

        # 3. BÖLÜM/SECTION pattern
        for match in self.SECTION_PATTERN.finditer(text):
            title = match.group(1).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 1, match.start()))
                seen_titles.add(title)

        # 4. CHAPTER pattern
        for match in self.CHAPTER_PATTERN.finditer(text):
            title = match.group(1).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 1, match.start()))
                seen_titles.add(title)

        # Always add other patterns (not just if ÜNİTE/KONU not found)
        # 5. Roman numerals
        for match in self.ROMAN_NUMERAL.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 1, match.start()))
                seen_titles.add(title)

        # 6. Markdown headings
        for match in self.MARKDOWN_HEADING.finditer(text):
            level = len(match.group(1))
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, level, match.start()))
                seen_titles.add(title)

        # 7. Numbered sections
        for match in self.NUMBER_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                num = match.group(1)
                if num.count(".") <= 1:
                    headings.append((title, 2, match.start()))
                    seen_titles.add(title)

        # 8. Letter patterns (A. B. C.)
        for match in self.LETTER_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 2, match.start()))
                seen_titles.add(title)

        # 9. Parenthesis patterns (1) 2) 3))
        for match in self.PARENTHESIS_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 2, match.start()))
                seen_titles.add(title)

        # 10. Bracket patterns [1] [2] [3]
        for match in self.BRACKET_PATTERN.finditer(text):
            title = match.group(2).strip()
            if self._is_valid_heading(title) and title not in seen_titles:
                headings.append((title, 2, match.start()))
                seen_titles.add(title)

        # Sort by position
        headings.sort(key=lambda x: x[2])

        return headings


def group_headings_by_hierarchy(headings: list[tuple[str, int, int]]) -> list[Topic]:
    """Group extracted headings into a hierarchical topic structure."""
    if not headings:
        return []
    
    topics: list[Topic] = []
    stack: list[tuple[str, int]] = []  # (title, level)
    
    for idx, (heading, level, position) in enumerate(headings):
        # Find parent topic
        parent = None
        while stack and stack[-1][1] >= level:
            stack.pop()
        
        if stack:
            parent = stack[-1][0]
        
        # Determine end position
        if idx + 1 < len(headings):
            end_pos = headings[idx + 1][2]
        else:
            end_pos = position + len(heading)
        
        topic = Topic(
            title=heading,
            level=level,
            start_position=position,
            end_position=end_pos,
            parent_topic=parent,
        )
        
        topics.append(topic)
        stack.append((heading, level))
    
    return topics


def split_text_by_topics(text: str, topics: list[Topic]) -> list[tuple[str, str]]:
    """Split text content by topic boundaries."""
    if not topics:
        return [("Genel", text[:5000] if len(text) > 5000 else text)]
    
    segments: list[tuple[str, str]] = []
    
    for i, topic in enumerate(topics):
        if i + 1 < len(topics):
            content = text[topic.start_position:topics[i + 1].start_position]
        else:
            content = text[topic.start_position:]
        
        # Clean up the content (remove the heading itself)
        content = content.replace(topic.title, "", 1).strip()
        if content:
            segments.append((topic.title, content[:2000]))  # Limit segment size
    
    return segments


def extract_topics_simple(text: str, use_hierarchy: bool = True) -> TopicExtractionResult:
    """
    Extract topics from text using rule-based methods only.
    No AI required - works offline.
    
    Args:
        text: Document text to analyze
        use_hierarchy: Whether to build hierarchical topic structure
    
    Returns:
        TopicExtractionResult with extracted topics
    """
    extractor = RuleBasedHeadingExtractor()
    raw_headings = extractor.extract_headings(text)
    
    if use_hierarchy:
        topics = group_headings_by_hierarchy(raw_headings)
    else:
        topics = [
            Topic(title=h[0], level=h[1], start_position=h[2])
            for h in raw_headings
        ]
    
    return TopicExtractionResult(
        topics=topics,
        full_text_length=len(text),
        topics_found=len(topics),
        extraction_method="rule_based",
    )


def extract_topics_ai(
    text: str,
    api_key: Optional[str] = None,
    model: str | None = None,
    max_topics: int = 10,
) -> TopicExtractionResult:
    """
    Extract topics with content using AI for semantic analysis.
    Uses Gemini if API key provided, otherwise falls back to rule-based.

    Args:
        text: Document text to analyze
        api_key: AI service API key
        model: AI model to use
        max_topics: Maximum number of topics to extract

    Returns:
        TopicExtractionResult with AI-generated topics and content
    """
    if not api_key:
        # Fallback to rule-based extraction
        return extract_topics_simple(text)

    try:
        from google import genai
        import json

        client = genai.Client(api_key=api_key)

        # Metni parçalara böl (5000 karakter sınırı için)
        text_sample = text[:5000] if len(text) > 5000 else text

        prompt = f"""Aşağıdaki ders materyalinden ANA KONULARI ve her konunun İLGİLİ BİLGİSİNİ çıkar.

KURALLAR:
- En fazla {max_topics} adet ana konu çıkar
- Her konu için:
  - title: Konu başlığı (kısa ve net, max 50 karakter)
  - level: 1 (ana konu), 2 (alt konu), 3 (alt alt konu)
  - content: Bu konuyla ilgili 200-500 karakterlik içerik özeti
  - summary: Tek cümlelik özet
- Türkçe karakterler korunmalı
- JSON formatında döndür

FORMAT:
{{
    "topics": [
        {{
            "title": "Konusu",
            "level": 1,
            "content": "Bu konunun ilgili bilgileri ve açıklamaları...",
            "summary": "Tek cümlelik özet"
        }},
        {{
            "title": "Alt konusu",
            "level": 2,
            "content": "Alt konunun ilgili bilgileri...",
            "summary": "Alt konunun özeti"
        }},
        ...
    ]
}}

METİN:
{text_sample}

JSON:"""

        model = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config={
                "temperature": 0.3,
                "max_output_tokens": 4000,
            }
        )

        # Parse JSON response
        response_text = response.text

        # Extract JSON from response (handle markdown code blocks)
        if "```json" in response_text:
            json_start = response_text.find("```json") + 7
            json_end = response_text.find("```", json_start)
            response_text = response_text[json_start:json_end].strip()
        elif "```" in response_text:
            json_start = response_text.find("```") + 3
            json_end = response_text.find("```", json_start)
            response_text = response_text[json_start:json_end].strip()

        # If JSON parsing fails, try to extract topics manually
        try:
            data = json.loads(response_text)
            topics_data = data.get("topics", [])
        except json.JSONDecodeError:
            # Fallback: extract topics from plain text response
            topics_data = []
            lines = response_text.split('\n')
            for line in lines:
                line = line.strip()
                if line and not line.startswith('{') and not line.startswith('}'):
                    # Simple extraction: "- Title" or "1. Title"
                    import re
                    match = re.match(r'[-\d\.\)]*\s*([^\n:]+)', line)
                    if match:
                        title = match.group(1).strip()
                        if len(title) > 5 and len(title) < 50:
                            topics_data.append({
                                "title": title,
                                "level": 1,
                                "content": "",
                                "summary": "",
                            })

        # Convert to Topic objects with content
        topics = []
        for i, topic_data in enumerate(topics_data[:max_topics]):
            topic = Topic(
                title=topic_data.get("title", f"Konu {i+1}"),
                level=topic_data.get("level", 1),
                summary=topic_data.get("summary") or topic_data.get("content", "")[:100],
                start_position=0,
                end_position=0,
                parent_topic=None,
            )
            topics.append(topic)

        return TopicExtractionResult(
            topics=topics,
            full_text_length=len(text),
            topics_found=len(topics),
            extraction_method="ai_gemini",
        )

    except Exception as e:
        print(f"AI topic extraction error: {e}")
        import traceback
        traceback.print_exc()
        # Fallback to rule-based
        return extract_topics_simple(text)


def extract_topics_hybrid(
    text: str,
    api_key: Optional[str] = None,
    max_topics: int = 10,
) -> TopicExtractionResult:
    """
    Hybrid topic extraction: first rule-based, then AI-enhanced.
    Best results when AI is available.
    """
    # First, try rule-based extraction
    rule_result = extract_topics_simple(text)
    
    if len(rule_result.topics) >= 3:
        # Good coverage with rules, return rule-based
        return rule_result
    
    # If rules didn't find enough topics, try AI
    if api_key:
        ai_result = extract_topics_ai(text, api_key, max_topics=max_topics)
        if ai_result.topics_found > rule_result.topics_found:
            return ai_result
    
    # Return rule-based as fallback
    return rule_result


def generate_topic_summary(text: str, topic_title: str) -> str:
    """
    Generate a brief summary for a topic based on its content.
    Uses simple extractive summarization.
    """
    # Find topic position in text
    pos = text.find(topic_title)
    if pos == -1:
        return ""
    
    # Get content after heading (approx 500 chars for summary)
    content_start = pos + len(topic_title)
    content = text[content_start:content_start + 800]
    
    # Clean up and get first meaningful sentences
    sentences = re.split(r"[.!?]", content)
    if not sentences:
        return ""
    
    # Take first sentence or first two short sentences
    summary = sentences[0].strip()
    if len(summary) < 50 and len(sentences) > 1:
        summary += ". " + sentences[1].strip()
    
    # Limit summary length
    if len(summary) > 300:
        summary = summary[:297] + "..."
    
    return summary


def count_topics_by_level(topics: list[Topic]) -> dict[int, int]:
    """Count topics grouped by their level."""
    counts: dict[int, int] = {}
    for topic in topics:
        counts[topic.level] = counts.get(topic.level, 0) + 1
    return counts


# Convenience function
def analyze_document_structure(text: str) -> dict:
    """
    Analyze document structure and return comprehensive info.
    Safe, rule-based function that works offline.
    """
    result = extract_topics_simple(text)
    
    return {
        "total_topics": result.topics_found,
        "topics_by_level": count_topics_by_level(result.topics),
        "topics": [
            {
                "title": t.title,
                "level": t.level,
                "parent": t.parent_topic,
            }
            for t in result.topics
        ],
        "text_length": result.full_text_length,
        "extraction_method": result.extraction_method,
        "content_segments": [
            {"topic": title, "preview": content[:200]}
            for title, content in split_text_by_topics(text, result.topics)
        ],
    }