"""Endpoints for managing generated questions and taking tests."""

import json
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from sqlalchemy import text

from app.db.session import engine

router = APIRouter(prefix="/api/questions", tags=["generated_questions"])


class QuestionDetail(BaseModel):
    """Detailed question with options."""
    id: str
    question_text: str
    difficulty: str
    explanation: str | None
    options: list[dict]  # {"id": str, "label": str, "text": str, "is_correct": bool}


class QuestionsListResponse(BaseModel):
    """List of generated questions."""
    document_id: str
    filename: str
    total_questions: int
    difficulty: str
    questions: list[QuestionDetail]


class AnswerSubmission(BaseModel):
    """User's answer to a question."""
    question_id: str
    selected_option: int  # 0-3


class TestSubmission(BaseModel):
    """Complete test submission."""
    answers: list[AnswerSubmission]
    token: str | None = None


class TestResult(BaseModel):
    """Test result after submission."""
    total_questions: int
    correct_count: int
    wrong_count: int
    blank_count: int
    score: float
    grade: str  # "Başarısız", "Orta", "İyi", "Mükemmel"


@router.get("/document/{document_id}", response_model=QuestionsListResponse)
async def get_generated_questions(document_id: str) -> QuestionsListResponse:
    """Get all generated questions for a document. Accepts both UUID and file_id."""
    # file_id formatını kontrol et (32 hex karakter)
    is_file_id = bool(document_id and len(document_id) == 32 and re.match(r'^[a-f0-9]+$', document_id))

    doc_uuid: uuid.UUID | None = None

    if is_file_id:
        # file_id ile document id'yi bul
        with engine.begin() as conn:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": document_id},
            )
            row = doc_result.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Doküman bulunamadı.",
                )
            doc_uuid = row[0]
    else:
        # UUID olarak dene
        try:
            doc_uuid = uuid.UUID(document_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz doküman ID formatı.",
            )

    with engine.begin() as conn:
        # Document bilgisi
        doc = conn.execute(
            text("SELECT id, filename FROM documents WHERE id = :id"),
            {"id": doc_uuid},
        ).fetchone()

        if not doc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Doküman bulunamadı.",
            )

        # Questions with options
        questions_result = conn.execute(
            text("""
                SELECT 
                    q.id::text,
                    q.question_text,
                    q.difficulty,
                    q.explanation,
                    json_agg(
                        json_build_object(
                            'id', o.id::text,
                            'label', o.label,
                            'text', o.option_text,
                            'is_correct', o.is_correct
                        ) ORDER BY o.order_index
                    ) as options
                FROM questions q
                LEFT JOIN options o ON q.id = o.question_id
                WHERE q.document_id = :doc_id
                GROUP BY q.id, q.question_text, q.difficulty, q.explanation
                ORDER BY q.created_at
            """),
            {"doc_id": doc_uuid},
        ).fetchall()

        if not questions_result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Bu doküman için üretilmiş soru bulunamadı.",
            )

        questions = []
        difficulty = questions_result[0][2] if questions_result else "Orta"

        for q in questions_result:
            questions.append(QuestionDetail(
                id=q[0],
                question_text=q[1],
                difficulty=q[2],
                explanation=q[3],
                options=[
                    {"id": opt["id"], "label": opt["label"], "text": opt["text"], "is_correct": opt["is_correct"]}
                    for opt in (q[4] or [])
                ],
            ))

        return QuestionsListResponse(
            document_id=str(doc[0]),
            filename=doc[1],
            total_questions=len(questions),
            difficulty=difficulty,
            questions=questions,
        )


@router.post("/document/{document_id}/test", response_model=TestResult)
async def submit_test(document_id: str, submission: TestSubmission) -> TestResult:
    """Submit test answers and get results. Accepts both UUID and file_id."""
    # file_id formatını kontrol et (32 hex karakter)
    is_file_id = bool(document_id and len(document_id) == 32 and re.match(r'^[a-f0-9]+$', document_id))

    doc_uuid: uuid.UUID | None = None

    if is_file_id:
        # file_id ile document id'yi bul
        with engine.begin() as conn:
            doc_result = conn.execute(
                text("SELECT id FROM documents WHERE file_id = :file_id"),
                {"file_id": document_id},
            )
            row = doc_result.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Doküman bulunamadı.",
                )
            doc_uuid = row[0]
    else:
        # UUID olarak dene
        try:
            doc_uuid = uuid.UUID(document_id)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Geçersiz doküman ID.",
            )

    if not submission.answers:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="En az bir cevap göndermelisiniz.",
        )

    # Token varsa kullanıcıyı çöz (test sonuçlarını kullanıcıya bağla)
    from app.routers.auth import get_user_id_from_token
    user_id = get_user_id_from_token(submission.token)

    with engine.begin() as conn:
        # Get all questions and correct answers
        questions_result = conn.execute(
            text("""
                SELECT id::text, question_text FROM questions WHERE document_id = :doc_id
            """),
            {"doc_id": doc_uuid},
        ).fetchall()

        question_map = {q[0]: q[1] for q in questions_result}

        # Get options with correct answers
        correct_answers = {}
        for q_id in question_map.keys():
            opt_result = conn.execute(
                text("""
                    SELECT id::text, label, is_correct FROM options 
                    WHERE question_id = :qid ORDER BY order_index
                """),
                {"qid": uuid.UUID(q_id)},
            ).fetchall()

            correct_answers[q_id] = {
                "correct_index": next(
                    (i for i, o in enumerate(opt_result) if o[2]),
                    -1
                ),
                "options": [{"id": o[0], "label": o[1], "is_correct": o[2]} for o in opt_result]
            }

        # Calculate results
        correct = 0
        wrong = 0
        blank = 0

        for answer in submission.answers:
            if answer.question_id not in correct_answers:
                wrong += 1
            elif answer.selected_option == correct_answers[answer.question_id]["correct_index"]:
                correct += 1
            elif answer.selected_option < 0 or answer.selected_option > 3:
                blank += 1
            else:
                wrong += 1

        total = len(submission.answers)
        score = (correct / total * 100) if total > 0 else 0

        # Grade
        if score >= 90:
            grade = "Mükemmel"
        elif score >= 70:
            grade = "İyi"
        elif score >= 50:
            grade = "Orta"
        else:
            grade = "Başarısız"

        # Test oturumu kaydı oluştur
        doc_row = conn.execute(
            text("SELECT filename FROM documents WHERE id = :doc_id"),
            {"doc_id": doc_uuid},
        ).fetchone()
        filename = doc_row[0] if doc_row else "Test"

        difficulty_row = conn.execute(
            text("SELECT difficulty FROM questions WHERE document_id = :doc_id LIMIT 1"),
            {"doc_id": doc_uuid},
        ).fetchone()
        difficulty = difficulty_row[0] if difficulty_row else "Orta"

        test_id = uuid.uuid4()
        conn.execute(
            text("""
                INSERT INTO tests (id, user_id, document_id, title, difficulty, question_count, created_at)
                VALUES (:id, :user_id, :doc_id, :title, :difficulty, :qcount, NOW() AT TIME ZONE 'utc')
            """),
            {
                "id": test_id,
                "user_id": user_id,
                "doc_id": doc_uuid,
                "title": f"{filename} - {difficulty}",
                "difficulty": difficulty,
                "qcount": len(question_map),
            },
        )

        # Test-soru bağlantılarını kaydet
        for idx, q_id in enumerate(question_map.keys()):
            conn.execute(
                text("""
                    INSERT INTO test_questions (id, test_id, question_id, order_index)
                    VALUES (gen_random_uuid(), :test_id, :question_id, :idx)
                    ON CONFLICT (test_id, question_id) DO NOTHING
                """),
                {"test_id": test_id, "question_id": uuid.UUID(q_id), "idx": idx},
            )

        # Sonucu kaydet
        conn.execute(
            text("""
                INSERT INTO test_results
                (id, test_id, user_id, total_questions, correct_count, wrong_count,
                 blank_count, score, grade, answers_json, completed_at)
                VALUES (gen_random_uuid(), :test_id, :user_id, :total, :correct, :wrong,
                        :blank, :score, :grade, CAST(:answers AS json), NOW() AT TIME ZONE 'utc')
            """),
            {
                "test_id": test_id,
                "user_id": user_id,
                "total": total,
                "correct": correct,
                "wrong": wrong,
                "blank": blank,
                "score": round(score, 1),
                "grade": grade,
                "answers": json.dumps([a.model_dump() for a in submission.answers], ensure_ascii=False),
            },
        )

        return TestResult(
            total_questions=total,
            correct_count=correct,
            wrong_count=wrong,
            blank_count=blank,
            score=round(score, 1),
            grade=grade,
        )


@router.delete("/document/{document_id}")
async def delete_questions(document_id: str) -> dict:
    """Delete all generated questions for a document."""
    try:
        doc_uuid = uuid.UUID(document_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Geçersiz ID")

    with engine.begin() as conn:
        result = conn.execute(
            text("DELETE FROM questions WHERE document_id = :id"),
            {"id": doc_uuid},
        )

        return {"deleted_count": result.rowcount, "status": "deleted"}