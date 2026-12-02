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
    Get LLM client (Gemini, OpenAI, Ollama, or fallback to mock).
    Returns a dict with 'type' and 'client' keys.
    """
    # Try Gemini first (Google) - Yeni google-genai SDK
    gemini_key = os.getenv("GEMINI_API_KEY")
    if gemini_key:
        try:
            from google import genai
            client = genai.Client(api_key=gemini_key)
            return {"type": "gemini", "client": client}
        except ImportError:
            pass

    # Fallback to OpenAI
    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        try:
            from openai import OpenAI
            return {"type": "openai", "client": OpenAI(api_key=openai_key)}
        except ImportError:
            pass

    # Fallback to Ollama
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

    prompt = f"""Sen eğitimci bir yapay zeka asistanısın. Verilen ders içeriğine dayanarak TAM OLARAK {count} adet çoktan seçmeli sınav sorusu hazırlayacaksın.

KESİN KURALLAR:
1. Sorular {language} dilinde olacak
2. Her soru TAM OLARAK 4 seçenekli olacak (A, B, C, D)
3. Zorluk seviyesi: {difficulty}
4. Konu alanı: {topic_str}
5. Her soru için doğru cevabı (0,1,2,3) ve kısa açıklama belirt
6. Sorular birbirinden bağımsız olmalı
7. Doğru cevaplar dengeli dağıtılmalı (0,1,2,3 kullan)
8. Soru metinleri açık ve anlaşılır olmalı
9. SORULAR SADECE VERİLEN İÇERİKTEN OLMALI, uydurma sorular ekleme
10. SADECE JSON formatında cevap ver, başka açıklama ekleme

ÇIKTI FORMATI (Sadece JSON):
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

Lütfen TAM OLARAK {count} adet {difficulty} seviyesinde çoktan seçmeli soru hazırla ve SADECE JSON formatında döndür.
"""
    return prompt


def _call_gemini(client, prompt: str, model: str = "gemini-2.0-flash", max_tokens: int = 4000) -> str:
    """Call Google Gemini API using new google-genai SDK."""
    try:
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config={
                "temperature": 0.7,
                "max_output_tokens": max_tokens,
            }
        )
        return response.text
    except Exception as e:
        raise Exception(f"Gemini error: {e}")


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
    """Generate mock questions from actual context when no LLM is available."""
    import re

    questions = []

    # Context'ten cümleleri ve anahtar kelimeleri çıkar
    sentences = re.split(r'[.!?]+', context)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 20]

    # Anahtar kelimeleri bul
    words = re.findall(r'\b[A-ZĞÜŞİÖÇ][a-zğüşöçıı]+', context)
    key_terms = list(set(words))[:10]  # İlk 10 benzersiz kelime

    topic_name = topics[0] if topics else "Genel"

    for i in range(min(count, min(len(sentences), len(key_terms)))):
        sentence = sentences[i % len(sentences)]
        term = key_terms[i % len(key_terms)]

        # Soru metni oluştur
        question_text = f"{difficulty} seviye soru {i+1}: {topic_name} konusundaki '{term}' hakkında doğru ifade hangisidir?"

        # Seçenekleri oluştur (bir doğru, üç yanlış)
        options = [
            f"{term} {sentence[:30]}...",
            f"{term} ile ilgili olmayan ifade",
            f"{key_terms[(i+1) % len(key_terms)]} kavramı",
            f"{key_terms[(i+2) % len(key_terms)]} terimi",
        ]

        # Karıştır
        import random
        random.shuffle(options)
        correct_answer = options.index(f"{term} {sentence[:30]}...")

        questions.append(GeneratedQuestion(
            question_text=question_text,
            options=options,
            correct_answer=correct_answer,
            difficulty=difficulty,
            explanation=f"Doğru cevap: {options[correct_answer]}. Bu soru gerçek içerikten otomatik oluşturulmuştur.",
            source_topic=topic_name,
        ))

    return questions


def _parse_llm_response(response_text: str) -> list[dict]:
    """Parse LLM response to extract questions."""
    import json
    import re

    # Try to find JSON in response (including markdown code blocks)
    json_patterns = [
        r'```json\s*(\{[\s\S]*?\})\s*```',
        r'```\s*(\{[\s\S]*?\})\s*```',
        r'(\{[\s\S]*?"questions"[\s\S]*?\})',
    ]

    for pattern in json_patterns:
        json_match = re.search(pattern, response_text)
        if json_match:
            try:
                json_str = json_match.group(1) if json_match.groups() else json_match.group()
                data = json.loads(json_str)
                return data.get("questions", [])
            except json.JSONDecodeError:
                continue

    return []


def generate_questions_rag(
    file_id: str,
    topic_ids: list[str],
    count: int = 10,
    difficulty: str = "Orta",
    max_context_chars: int = 12000,
) -> QuestionGenerationResult:
    """
    RAG ile soru üret ve doğrula.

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
        # max_tokens'i soru sayısına göre ayarla (soru başına ~200 token)
        max_tokens = count * 200 + 1000

        if llm["type"] == "gemini":
            response_text = _call_gemini(llm["client"], prompt, max_tokens=max_tokens)
        elif llm["type"] == "openai":
            response_text = _call_openai(llm["client"], prompt)
        elif llm["type"] == "ollama":
            response_text = _call_ollama(llm["client"], prompt)
        else:
            # Mock mode
            questions = _generate_mock_questions(context, count, difficulty, topic_titles)
            # Doğrula ve kaydet
            return _validate_and_save_questions(
                file_id,
                topic_ids,
                questions,
                context,
                difficulty,
                topic_titles,
            )

        # 6. Parse et
        raw_questions = _parse_llm_response(response_text)

        if not raw_questions:
            # JSON parse başarısız - hata ver
            raise ValueError("Gemini AI'dan geçerli soru formatı alınamadı. Lütfen tekrar deneyin.")
        else:
            # Kesin olarak istenen sayıda soru al
            raw_questions = raw_questions[:count]
            questions = [
                GeneratedQuestion(
                    question_text=q.get("question", ""),
                    options=q.get("options", ["A", "B", "C", "D"]),
                    correct_answer=q.get("correct", 0),
                    difficulty=difficulty,
                    explanation=q.get("explanation", ""),
                    source_topic=topic_titles[0] if topic_titles else "Genel",
                )
                for q in raw_questions
            ]

        # 7. Doğrula ve kaydet
        return _validate_and_save_questions(
            file_id,
            topic_ids,
            questions,
            context,
            difficulty,
            topic_titles,
        )

    except Exception as e:
        # Fallback to mock on error
        print(f"Gemini API error: {e}")
        import traceback
        traceback.print_exc()
        questions = _generate_mock_questions(context, count, difficulty, topic_titles)
        return _validate_and_save_questions(
            file_id,
            topic_ids,
            questions,
            context,
            difficulty,
            topic_titles,
        )


def _validate_and_save_questions(
    file_id: str,
    topic_ids: list[str],
    questions: list[GeneratedQuestion],
    context: str,
    difficulty: str,
    topic_titles: list[str],
) -> QuestionGenerationResult:
    """
    Soruları doğrula ve veritabanına kaydet.

    Args:
        file_id: Dosya ID
        topic_ids: Konu ID'leri
        questions: Üretilen sorular
        context: Bağlam metni
        difficulty: Zorluk
        topic_titles: Konu başlıkları

    Returns:
        QuestionGenerationResult
    """
    from app.services.question_validator import (
        QuestionValidator,
        filter_valid_questions,
        validate_questions_batch,
    )

    # Convert to dict format for validator
    questions_dict = [
        {
            "question_text": q.question_text,
            "options": q.options,
            "correct_answer": q.correct_answer,
        }
        for q in questions
    ]

    # Validate all questions
    validation_results = validate_questions_batch(questions_dict, context)

    # Filter valid questions (min score 0.7)
    valid_questions_dict = filter_valid_questions(
        questions_dict, validation_results, min_score=0.7
    )

    # Convert back to GeneratedQuestion
    valid_questions = [
        GeneratedQuestion(
            question_text=q["question_text"],
            options=q["options"],
            correct_answer=q["correct_answer"],
            difficulty=difficulty,
            explanation="",
            source_topic=topic_titles[0] if topic_titles else "Genel",
        )
        for q in valid_questions_dict
    ]

    # Save to database
    if valid_questions:
        saved_ids = save_generated_questions(file_id, valid_questions, difficulty)
        print(f"Saved {len(saved_ids)} validated questions to database")
    else:
        print("No questions passed validation, using all questions as fallback")
        valid_questions = questions
        save_generated_questions(file_id, valid_questions, difficulty)

    return QuestionGenerationResult(
        questions=valid_questions,
        total_generated=len(valid_questions),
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
    topic_ids: list[str] | None = None,
) -> list[str]:
    """
    Üretilen soruları veritabanına kaydet.

    Args:
        file_id: Dosya ID'si
        questions: Soru listesi
        difficulty: Zorluk seviyesi
        topic_ids: İlgili konu ID'leri (opsiyonel)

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

            # Get first topic ID if provided
            topic_id = None
            if topic_ids and len(topic_ids) > 0:
                try:
                    topic_id = uuid.UUID(topic_ids[0])
                except ValueError:
                    pass

            for i, q in enumerate(questions):
                qid = uuid.uuid4()

                # Insert question
                conn.execute(
                    text("""
                        INSERT INTO questions (id, document_id, topic_id, question_text, difficulty, explanation, created_at)
                        VALUES (:id, :doc_id, :topic_id, :text, :diff, :expl, NOW() AT TIME ZONE 'utc')
                    """),
                    {
                        "id": qid,
                        "doc_id": document_id,
                        "topic_id": topic_id,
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
