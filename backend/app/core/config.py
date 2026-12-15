import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")


class Settings(BaseModel):
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    gemini_embed_model: str = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    embedding_dim: int = int(os.getenv("EMBEDDING_DIM", "768"))
    rpm_limit: int = int(os.getenv("RPM", "14"))
    max_text_chars: int = int(os.getenv("MAX_TEXT_CHARS", "30000"))
    min_text_chars: int = int(os.getenv("MIN_TEXT_CHARS", "50"))
    max_images: int = int(os.getenv("MAX_IMAGES", "6"))
    max_sheet_rows: int = int(os.getenv("MAX_SHEET_ROWS", "300"))
    low_ocr_confidence: float = float(os.getenv("LOW_OCR_CONF", "60"))
    database_url: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://postgres:postgres@localhost:5432/docintel",
    )
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    qdrant_url: str = os.getenv("QDRANT_URL", "http://localhost:6333")
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "documents")
    upload_dir: str = os.getenv("UPLOAD_DIR", str(ROOT_DIR / "uploads"))
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    api_key: str = os.getenv("API_KEY", "")


settings = Settings()
