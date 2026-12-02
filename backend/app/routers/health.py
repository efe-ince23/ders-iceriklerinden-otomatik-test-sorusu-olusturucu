"""Health check endpoints."""

from fastapi import APIRouter

from app.db.session import check_db_connection
from app.schemas import HealthResponse

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Return service and database health status."""
    db_status = "connected" if check_db_connection() else "disconnected"
    
    # Qdrant health check
    vector_store = "unknown"
    try:
        from app.services.qdrant_manager import get_qdrant_manager
        manager = get_qdrant_manager()
        manager.get_collection_info("documents")
        vector_store = "connected"
    except Exception:
        vector_store = "disconnected"
    
    return HealthResponse(
        status="ok",
        service="dersmatik-api",
        version="0.1.0",
        database=db_status,
        vector_store=vector_store,
    )
