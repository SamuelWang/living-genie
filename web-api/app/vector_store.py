import uuid
from datetime import date
from functools import lru_cache

from qdrant_client import QdrantClient, models

from app.settings import get_settings

COLLECTION_NAME = "entry_chunks"
VECTOR_SIZE = 768
_POINT_ID_NAMESPACE = uuid.UUID("2f5b6b2a-9c3e-4b8e-9c0a-9a5f6d9c2b10")


@lru_cache
def get_qdrant_client() -> QdrantClient:
    return QdrantClient(url=get_settings().qdrant_url)


def _point_id(source_type: str, source_id: uuid.UUID, chunk_index: int) -> str:
    return str(uuid.uuid5(_POINT_ID_NAMESPACE, f"{source_type}:{source_id}:{chunk_index}"))


def ensure_collection() -> None:
    client = get_qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        client.create_collection(
            collection_name=COLLECTION_NAME,
            vectors_config=models.VectorParams(
                size=VECTOR_SIZE, distance=models.Distance.COSINE, on_disk=True
            ),
        )
    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="user_id",
        field_schema=models.KeywordIndexParams(
            type=models.PayloadSchemaType.KEYWORD, is_tenant=True
        ),
    )


def upsert_chunks(
    source_type: str,
    source_id: uuid.UUID,
    user_id: uuid.UUID,
    date: date,
    chunks: list[str],
    vectors: list[list[float]],
) -> None:
    delete_source_points(source_type, source_id, user_id)
    if not chunks:
        return
    points = [
        models.PointStruct(
            id=_point_id(source_type, source_id, index),
            vector=vector,
            payload={
                "user_id": str(user_id),
                "source_type": source_type,
                "source_id": str(source_id),
                "chunk_index": index,
                "chunk_text": chunk,
                "date": date.isoformat(),
            },
        )
        for index, (chunk, vector) in enumerate(zip(chunks, vectors))
    ]
    get_qdrant_client().upsert(collection_name=COLLECTION_NAME, points=points)


def _scoped_filter(source_type: str, source_id: uuid.UUID, user_id: uuid.UUID) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="source_type", match=models.MatchValue(value=source_type)
            ),
            models.FieldCondition(
                key="source_id", match=models.MatchValue(value=str(source_id))
            ),
            models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id))),
        ]
    )


def delete_source_points(source_type: str, source_id: uuid.UUID, user_id: uuid.UUID) -> None:
    client = get_qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return
    client.delete(
        collection_name=COLLECTION_NAME,
        points_selector=models.FilterSelector(
            filter=_scoped_filter(source_type, source_id, user_id)
        ),
    )


def search(user_id: uuid.UUID, query_vector: list[float], top_k: int) -> list[models.ScoredPoint]:
    client = get_qdrant_client()
    if not client.collection_exists(COLLECTION_NAME):
        return []
    response = client.query_points(
        collection_name=COLLECTION_NAME,
        query=query_vector,
        query_filter=models.Filter(
            must=[models.FieldCondition(key="user_id", match=models.MatchValue(value=str(user_id)))]
        ),
        limit=top_k,
    )
    return response.points
