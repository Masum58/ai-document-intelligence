import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def db_session():
    """Create an isolated in-memory SQLite database per test."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def api_client(db_session, tmp_path, monkeypatch):
    """FastAPI TestClient backed by isolated SQLite DB, temp upload dir, and mocked broker/vector DB."""
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    monkeypatch.setattr(settings, "api_key", "")

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db

    # Mock Celery dispatch and Qdrant network calls
    dispatched = []
    monkeypatch.setattr(
        "app.api.routes.process_document_task.delay",
        lambda doc_id: dispatched.append(doc_id),
    )
    monkeypatch.setattr("app.api.routes.delete_document_vectors", lambda _doc_id: None)
    monkeypatch.setattr("app.api.routes.sync_invoice_to_qdrant", lambda *_args: None)
    monkeypatch.setattr(
        "app.api.routes.search_vectors",
        lambda query, limit=10, filters=None: [
            {
                "id": "mock-point-1",
                "score": 0.91,
                "payload": {
                    "document_id": "00000000-0000-0000-0000-000000000001",
                    "invoice_id": "00000000-0000-0000-0000-000000000002",
                    "filename": "inv_mock.pdf",
                    "doc_type": "pdf",
                    "supplier_name": "Northwind Traders",
                    "customer_name": "Acme Buyer",
                    "invoice_number": "INV-9001",
                    "invoice_date": "2025-10-01",
                    "total": 250.0,
                    "currency": "USD",
                    "status": "ok",
                    "snippet": f"Matched query: {query}",
                },
            }
        ],
    )

    with TestClient(app, raise_server_exceptions=True) as client:
        client.dispatched_tasks = dispatched  # type: ignore[attr-defined]
        yield client

    app.dependency_overrides.clear()
