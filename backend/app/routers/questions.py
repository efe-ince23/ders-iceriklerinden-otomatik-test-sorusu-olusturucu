"""Question generation endpoints."""

from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status

from app.routers.files import to_file_metadata
from app.schemas import GenerateQuestionsResponse
from app.services.file_storage import get_stored_file, save_uploaded_file

router = APIRouter(prefix="/api/questions", tags=["questions"])

ALLOWED_LEVELS = {"Kolay", "Orta", "Zor"}


@router.post("/generate", response_model=GenerateQuestionsResponse)
async def generate_questions(
    file_id: Annotated[str | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
    count: Annotated[int, Form()] = 10,
    level: Annotated[str, Form()] = "Orta",
    topic_ids: Annotated[str | None, Form()] = None,
) -> GenerateQuestionsResponse:
    """
    Generate questions using RAG architecture.
    
    Args:
        file_id: Previously uploaded file ID
        file: Or upload new file
        count: Number of questions (1-50)
        level: Difficulty level (Kolay, Orta, Zor)
        topic_ids: Comma-separated topic UUIDs for targeted generation
    """
    if count < 1 or count > 50:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Soru sayısı 1 ile 50 arasında olmalıdır.",
        )

    if level not in ALLOWED_LEVELS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Zorluk seviyesi Kolay, Orta veya Zor olmalıdır.",
        )

    # Handle file upload or use existing
    if file is not None:
        record = await save_uploaded_file(file)
        file_id_to_use = record.file_id
    elif file_id:
        record = get_stored_file(file_id)
        file_id_to_use = file_id
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Devam etmek için bir ders materyali yükleyin.",
        )

    # Parse topic IDs if provided
    topic_id_list = []
    if topic_ids:
        topic_id_list = [t.strip() for t in topic_ids.split(",") if t.strip()]

    # Generate questions using RAG
    try:
        from app.services.rag_generator import generate_questions_rag, save_generated_questions
        
        result = generate_questions_rag(
            file_id=file_id_to_use,
            topic_ids=topic_id_list,
            count=count,
            difficulty=level,
        )

        # Save to database
        saved_ids = save_generated_questions(file_id_to_use, result.questions, level)

        return GenerateQuestionsResponse(
            status="connected",
            message=(
                f"{result.total_generated} adet {level.lower()} seviye soru üretildi. "
                f"Bağlam uzunluğu: {result.context_length} karakter. "
                f"Konular: {', '.join(result.topics_used) if result.topics_used else 'Genel'}."
            ),
            file=to_file_metadata(record),
            count=result.total_generated,
            level=level,
            questions_ready=True,
        )

    except Exception as e:
        # Fallback response if RAG fails
        return GenerateQuestionsResponse(
            status="connected",
            message=f"Soru üretimi başarısız: {str(e)}",
            file=to_file_metadata(record),
            count=count,
            level=level,
            questions_ready=False,
        )
