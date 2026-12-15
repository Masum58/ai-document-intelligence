from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from ..core.config import settings

_qdrant_client: Optional[QdrantClient] = None
_embed_client: Optional[genai.Client] = None


def get_qdrant() -> QdrantClient:
    global _qdrant_client
    if _qdrant_client is None:
        _qdrant_client = QdrantClient(
            url=settings.qdrant_url, timeout=10, check_compatibility=False
        )
    return _qdrant_client


def ensure_collection() -> None:
    """Create the Qdrant collection and payload indexes if they do not exist."""
    client = get_qdrant()
    existing = {c.name for c in client.get_collections().collections}
    if settings.qdrant_collection not in existing:
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(
                size=settings.embedding_dim,
                distance=Distance.COSINE,
            ),
        )
        for field in ("document_id", "invoice_id", "supplier_name", "invoice_number", "doc_type", "status"):
            client.create_payload_index(
                collection_name=settings.qdrant_collection,
                field_name=field,
                field_schema=PayloadSchemaType.KEYWORD,
            )


def generate_embedding(text: str) -> List[float]:
    """Generate a 768-d embedding via Gemini embedding API."""
    global _embed_client
    if _embed_client is None:
        if not settings.gemini_api_key:
            raise RuntimeError("GEMINI_API_KEY is not configured")
        _embed_client = genai.Client(api_key=settings.gemini_api_key)

    resp = _embed_client.models.embed_content(
        model=settings.gemini_embed_model,
        contents=text[:8000],
        config=types.EmbedContentConfig(output_dimensionality=settings.embedding_dim),
    )
    return list(resp.embeddings[0].values)


def upsert_invoice_vector(point_id: str, text: str, payload: Dict[str, Any]) -> None:
    """Embed and store an invoice/document summary in Qdrant using deterministic point_id."""
    ensure_collection()
    vector = generate_embedding(text)
    get_qdrant().upsert(
        collection_name=settings.qdrant_collection,
        points=[PointStruct(id=point_id, vector=vector, payload=payload)],
    )


def search_vectors(
    query: str,
    limit: int = 10,
    filters: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """Semantic search over Qdrant with optional exact payload filters."""
    ensure_collection()
    query_vec = generate_embedding(query)
    qdrant_filter = None
    if filters:
        conditions = [
            FieldCondition(key=k, match=MatchValue(value=v))
            for k, v in filters.items()
            if v
        ]
        if conditions:
            qdrant_filter = Filter(must=conditions)

    results = get_qdrant().query_points(
        collection_name=settings.qdrant_collection,
        query=query_vec,
        query_filter=qdrant_filter,
        limit=limit,
        with_payload=True,
    )
    return [
        {"id": str(pt.id), "score": round(float(pt.score), 4), "payload": pt.payload}
        for pt in results.points
    ]


def delete_document_vectors(document_id: str) -> None:
    """Remove all vector points belonging to a document before reprocessing or deletion."""
    ensure_collection()
    get_qdrant().delete(
        collection_name=settings.qdrant_collection,
        points_selector=FilterSelector(
            filter=Filter(
                must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
            )
        ),
    )
