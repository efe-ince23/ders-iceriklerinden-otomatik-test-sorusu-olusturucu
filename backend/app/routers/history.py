"""Test history and results endpoints."""

import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from sqlalchemy import text

from app.db.session import engine

router = APIRouter(prefix="/api/history", tags=["history"])


class TestHistoryItem(BaseModel):
    """A test result in history."""
    test_id: str
    document_id: str
    filename: str
    difficulty: str
    question_count: int
    score: float
    grade: str
    correct_count: int
    wrong_count: int
    blank_count: int
    completed_at: str


class TestHistoryResponse(BaseModel):
    """User's test history."""
    user_id: str
    total_tests: int
    average_score: float
    history: list[TestHistoryItem]


@router.get("/user/{user_id}", response_model=TestHistoryResponse)
async def get_user_test_history(
    user_id: str,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
) -> TestHistoryResponse:
    """Get user's test history with results."""
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz kullanıcı ID formatı.",
        )

    with engine.begin() as conn:
        # Get all test results for user
        results = conn.execute(
            text("""
                SELECT
                    tr.id::text as test_id,
                    COALESCE(d.id::text, '') as document_id,
                    COALESCE(d.filename, t.title) as filename,
                    t.difficulty,
                    t.question_count,
                    tr.score,
                    tr.grade,
                    tr.correct_count,
                    tr.wrong_count,
                    tr.blank_count,
                    tr.completed_at
                FROM test_results tr
                JOIN tests t ON tr.test_id = t.id
                LEFT JOIN documents d ON t.document_id = d.id
                WHERE tr.user_id = :user_id
                ORDER BY tr.completed_at DESC
                LIMIT :limit
            """),
            {"user_id": user_uuid, "limit": limit}
        ).fetchall()

        # Calculate average score
        avg_result = conn.execute(
            text("""
                SELECT AVG(score) as avg_score
                FROM test_results
                WHERE user_id = :user_id
            """),
            {"user_id": user_uuid}
        ).fetchone()

        history = []
        for row in results:
            history.append(TestHistoryItem(
                test_id=row[0],
                document_id=row[1],
                filename=row[2],
                difficulty=row[3],
                question_count=row[4],
                score=float(row[5]),
                grade=row[6],
                correct_count=row[7],
                wrong_count=row[8],
                blank_count=row[9],
                completed_at=row[10].isoformat() if row[10] else "",
            ))

        return TestHistoryResponse(
            user_id=user_id,
            total_tests=len(history),
            average_score=float(avg_result[0]) if avg_result and avg_result[0] else 0.0,
            history=history,
        )


@router.get("/test/{test_id}")
async def get_test_detail(test_id: str) -> dict:
    """Get detailed information about a specific test."""
    try:
        test_uuid = uuid.UUID(test_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz test ID formatı.",
        )

    with engine.begin() as conn:
        # Get test info
        test = conn.execute(
            text("""
                SELECT
                    t.id::text,
                    t.title,
                    t.difficulty,
                    t.question_count,
                    COALESCE(d.filename, t.title) as filename,
                    tr.score,
                    tr.grade,
                    tr.correct_count,
                    tr.wrong_count,
                    tr.blank_count,
                    tr.completed_at,
                    tr.answers_json
                FROM tests t
                LEFT JOIN documents d ON t.document_id = d.id
                LEFT JOIN test_results tr ON tr.test_id = t.id
                WHERE t.id = :test_id
            """),
            {"test_id": test_uuid}
        ).fetchone()

        if not test:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Test bulunamadı.",
            )

        # Get questions with answers
        questions = conn.execute(
            text("""
                SELECT
                    q.id::text,
                    q.question_text,
                    q.difficulty,
                    json_agg(
                        json_build_object(
                            'id', o.id::text,
                            'label', o.label,
                            'text', o.option_text,
                            'is_correct', o.is_correct
                        ) ORDER BY o.order_index
                    ) as options
                FROM test_questions tq
                JOIN questions q ON tq.question_id = q.id
                LEFT JOIN options o ON q.id = o.question_id
                WHERE tq.test_id = :test_id
                GROUP BY q.id, q.question_text, q.difficulty
                ORDER BY tq.order_index
            """),
            {"test_id": test_uuid}
        ).fetchall()

        question_list = []
        for q in questions:
            question_list.append({
                "id": q[0],
                "question_text": q[1],
                "difficulty": q[2],
                "options": q[3] or [],
            })

        return {
            "test_id": test[0],
            "title": test[1],
            "difficulty": test[2],
            "question_count": test[3],
            "filename": test[4],
            "score": float(test[5]) if test[5] else 0,
            "grade": test[6],
            "correct_count": test[7],
            "wrong_count": test[8],
            "blank_count": test[9],
            "completed_at": test[10].isoformat() if test[10] else "",
            "answers": test[11],
            "questions": question_list,
        }


@router.get("/stats/{user_id}")
async def get_user_stats(user_id: str) -> dict:
    """Get user's performance statistics."""
    try:
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçersiz kullanıcı ID formatı.",
        )

    with engine.begin() as conn:
        # Get statistics
        stats = conn.execute(
            text("""
                SELECT
                    COUNT(*) as total_tests,
                    AVG(score) as avg_score,
                    MAX(score) as best_score,
                    SUM(correct_count) as total_correct,
                    SUM(wrong_count) as total_wrong,
                    SUM(blank_count) as total_blank
                FROM test_results
                WHERE user_id = :user_id
            """),
            {"user_id": user_uuid}
        ).fetchone()

        # Get tests by difficulty
        by_difficulty = conn.execute(
            text("""
                SELECT
                    t.difficulty,
                    COUNT(*) as count,
                    AVG(tr.score) as avg_score
                FROM test_results tr
                JOIN tests t ON tr.test_id = t.id
                WHERE tr.user_id = :user_id
                GROUP BY t.difficulty
            """),
            {"user_id": user_uuid}
        ).fetchall()

        difficulty_stats = {}
        for row in by_difficulty:
            difficulty_stats[row[0]] = {
                "count": row[1],
                "avg_score": float(row[2]) if row[2] else 0.0,
            }

        return {
            "user_id": user_id,
            "total_tests": stats[0] or 0,
            "average_score": float(stats[1]) if stats[1] else 0.0,
            "best_score": float(stats[2]) if stats[2] else 0.0,
            "total_correct": stats[3] or 0,
            "total_wrong": stats[4] or 0,
            "total_blank": stats[5] or 0,
            "by_difficulty": difficulty_stats,
        }
