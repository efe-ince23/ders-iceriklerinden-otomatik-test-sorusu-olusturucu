"""RAG-based question generation using retrieved context."""

import os
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import text

from app.db.session import engine


@dataclass(frozen=True, slots=True)
class GeneratedQuestion:
    """A generated question with options."""

    question_text: str
    options: list[str]
    correct_answer: int  # Index of correct option (0-3)
    difficulty: str
    explanation: str
    source_topic: str


@dataclass(frozen=True, slots=True)
class QuestionGenerationResult:
    """Result of question generation."""

    questions: list[GeneratedQuestion]
    total_generated: int
    source_document: str
    topics_used: list[str]
    context_length: int


def _get_llm_client():
    """
    Get LLM client (OpenAI, Ollama, or fallback to mock).
    Returns a dict with 'type' and 'client' keys.
    """
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            from openai import OpenAI
            return {"type": "openai", "client": OpenAI(api_key=openai_key)}
        except ImportError:
            pass

    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    try:
        import requests
        response = requests.get(f"{ollama_url}/api/tags", timeout=2)
        if response.status_code == 200:
            return {"type": "ollama", "client": ollama_url}
    except Exception:
        pass

    return {"type": "mock", "client": None}


def _build_prompt(
    context: str,
    count: int,
    difficulty: str,
    topics: list[str],
    language: str = "Türkçe",
) -> str:
    """Build the question generation prompt."""
    topic_str = ", ".join(topics) if topics else "Genel"

    prompt = f"""Sen eğitimci bir yapay zeka asistanısın. Verilen ders içeriğine dayanarak {count} adet çoktan seçmeli sınav sorusu hazırlayacaksın.

KURALLAR:
1. Sorular {language} dilinde olacak
2. Her soru 4 seçenekli (A, B, C, D) olacak
3. Zorluk seviyesi: {difficulty}
4. Konu alanı: {topic_str}
5. Her soru için doğru cevabı ve kısa açıklama belirt
6. Sorular birbirinden bağımsız olmalı
7. Doğru cevaplar dengeli dağıtılmalı (A, B, C, D)
8. Soru metinleri açık ve anlaşılır olmalı

ÇIKTI FORMATI (JSON):
{{
  "questions": [
    {{
      "question": "Soru metni buraya",
      "options": ["A seçeneği", "B seçeneği", "C seçeneği", "D seçeneği"],
      "correct": 0,
      "explanation": "Doğru cevabın açıklaması"
    }}
  ]
}}

DERS İÇERİĞİ:
---
{context[:8000]}
---

Lütfen {count} adet {difficulty} seviyesinde çoktan seçmeli soru hazırla ve JSON formatında döndür.
"""
    return prompt


def _call_openai(client, prompt: str, model: str = "gpt-4o-mini") -> str:
    """Call OpenAI API."""
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "Sen eğitimci bir yapay zekasın. Sınav soruları hazırlıyorsun."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.7,
        max_tokens=3000,
    )
    return response.choices[0].message.content


def _call_ollama(base_url: str, prompt: str, model: str = "llama3.2") -> str:
    """Call Ollama API."""
    import requests
    import json

    response = requests.post(
        f"{base_url}/api/generate",
        json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": 0.7,
                "num_predict": 3000,
            }
        },
        timeout=120,
    )

    if response.status_code == 200:
        return response.json().get("response", "")
    raise Exception(f"Ollama error: {response.status_code}")


def _generate_mock_questions(
    context: str,
    count: int,
    difficulty: str,
    topics: list[str],
) -> list[GeneratedQuestion]:
    """Generate mock questions when no LLM is available."""
    questions = []

    # İlk 500 karakteri kullanarak basit sorular oluştur
    context_preview = context[:500] if context else "Ders içeriği"

    for i in range(min(count, 5)):
        questions.append(GeneratedQuestion(
            question_text=f"[MOCK] {difficulty} seviye soru {i+1}: Bu soru '{topics[0] if topics else 'Genel'}' konusundandır.",
            options=[
                "Seçenek A - Mock veri",
                "Seçenek B - Mock veri",
                "Seçenek C - Mock veri",
                "Seçenek D - Mock veri",
            ],
            correct_answer=i % 4,
            difficulty=difficulty,
            explanation="Bu bir mock (test) sorusudur. LLM API bağlantısı olmadan gerçek soru üretilemez.",
            source_topic=topics[0] if topics else "Genel",
        ))

    return questions


def _parse_llm_response(response_text: str) -> list[dict]:
    """Parse LLM response to extract questions."""
    import json
    import re

    # Try to find JSON in response
    json_match = re.search(r'\{[\s\S]*"questions"[\s\S]*\}', response_text)
    if json_match:
        try:
            data = json.loads(json_match.group())
            return data.get("questions", [])
        except json.JSONDecodeError:
            pass

    return []


def generate_questions_rag(
    file_id: str,
    topic_ids: list[str],
    count: int = 10,
    difficulty: str = "Orta",
    max_context_chars: int = 12000,
) -> QuestionGenerationResult:
    """
    RAG ile soru üret.

    Args:
        file_id: Dosya ID'si
        topic_ids: Seçilen konu ID'leri
        count: Soru sayısı
        difficulty: Zorluk seviyesi
        max_context_chars: Bağlam için maksimum karakter

    Returns:
        QuestionGenerationResult
    """
    from app.services.semantic_search import get_relevant_context

    # 1. Bağlamı getir (RAG retrieval)
    context = get_relevant_context(
        file_id=file_id,
        topic_ids=topic_ids,
        max_chars=max_context_chars,
    )

    if not context:
        raise ValueError("Yeterli içerik bulunamadı. Lütfen dosyayı kontrol edin.")

    # 2. Konu başlıklarını getir
    topic_titles = _fetch_topic_titles(topic_ids)

    # 3. LLM client'ı al
    llm = _get_llm_client()

    # 4. Prompt oluştur
    prompt = _build_prompt(context, count, difficulty, topic_titles)

    # 5. LLM'i çağır
    try:
        if llm["type"] == "openai":
            response_text = _call_openai(llm["client"], prompt)
        elif llm["type"] == "ollama":
            response_text = _call_ollama(llm["client"], prompt)
        else:
            # Mock mode
            questions = _generate_mock_questions(context, count, difficulty, topic_titles)
            return QuestionGenerationResult(
                questions=questions,
                total_generated=len(questions),
                source_document=file_id,
                topics_used=topic_titles,
                context_length=len(context),
            )

        # 6. Parse et
        raw_questions = _parse_llm_response(response_text)

        if not raw_questions:
            # Fallback to mock if parsing fails
            questions = _generate_mock_questions(context, count, difficulty, topic_titles)
        else:
            questions = [
                GeneratedQuestion(
                    question_text=q.get("question", ""),
                    options=q.get("options", ["A", "B", "C", "D"]),
                    correct_answer=q.get("correct", 0),
                    difficulty=difficulty,
                    explanation=q.get("explanation", ""),
                    source_topic=topic_titles[0] if topic_titles else "Genel",
                )
                for q in raw_questions[:count]
            ]

        return QuestionGenerationResult(
            questions=questions,
            total_generated=len(questions),
            source_document=file_id,
            topics_used=topic_titles,
            context_length=len(context),
        )

    except Exception as e:
        # Fallback to mock on error
        questions = _generate_mock_questions(context, count, difficulty, topic_titles)
        return QuestionGenerationResult(
            questions=questions,
            total_generated=len(questions),
            source_document=file_id,
            topics_used=topic_titles,
            context_length=len(context),
        )


def _fetch_topic_titles(topic_ids: list[str]) -> list[str]:
    """Fetch topic titles from database."""
    if not topic_ids:
        return []

    try:
        import uuid
        valid_uuids = []
        for tid in topic_ids:
            try:
                valid_uuids.append(uuid.UUID(tid))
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
    except Exception:
        return []


def save_generated_questions(
    file_id: str,
    questions: list[GeneratedQuestion],
    difficulty: str = "Orta",
) -> list[str]:
    """
    Üretilen soruları veritabanına kaydet.

    Returns:
        List of question IDs
    """
    import uuid
    from datetime import datetime, timezone

    question_ids = []

    try:
        # Get document ID
        with engine.begin() as conn:
            doc_row = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :fid OR id::text = :fid"),
                {"fid": file_id},
            ).fetchone()

            if not doc_row:
                return question_ids

            document_id = doc_row[0]

            for i, q in enumerate(questions):
                qid = uuid.uuid4()

                # Insert question
                conn.execute(
                    text("""
                        INSERT INTO questions (id, document_id, question_text, difficulty, explanation, created_at)
                        VALUES (:id, :doc_id, :text, :diff, :expl, NOW() AT TIME ZONE 'utc')
                    """),
                    {
                        "id": qid,
                        "doc_id": document_id,
                        "text": q.question_text,
                        "diff": q.difficulty,
                        "expl": q.explanation,
                    },
                )

                # Insert options
                labels = ["A", "B", "C", "D"]
                for j, opt in enumerate(q.options[:4]):
                    conn.execute(
                        text("""
                            INSERT INTO options (id, question_id, label, option_text, is_correct, order_index)
                            VALUES (gen_random_uuid(), :qid, :label, :text, :correct, :idx)
                        """),
                        {
                            "qid": qid,
                            "label": labels[j],
                            "text": opt,
                            "correct": j == q.correct_answer,
                            "idx": j,
                        },
                    )

                question_ids.append(str(qid))

    except Exception as e:
        print(f"Error saving questions: {e}")

    return question_ids
