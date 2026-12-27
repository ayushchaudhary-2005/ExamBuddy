from __future__ import annotations

import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException
from fastembed import SparseTextEmbedding, TextEmbedding
from pydantic import BaseModel, Field
from qdrant_client import QdrantClient, models


SERVER_DIR = Path(__file__).resolve().parents[1]
load_dotenv(SERVER_DIR / ".env")

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
SPARSE_MODEL_NAME = "Qdrant/bm25"
SPARSE_VECTOR_NAME = "keywords"
MIN_RELEVANCE_SCORE = 0.45
RRF_K = 60
LOGGER = logging.getLogger("pyq_retrieval")
PUBLIC_METADATA_FIELDS = {
    "answer",
    "board",
    "class",
    "class_level",
    "classLevel",
    "difficulty",
    "explanation",
    "figureUrls",
    "grade",
    "marks",
    "options",
    "page",
    "pages",
    "question_number",
    "questionNumber",
    "source",
    "sourceFiles",
    "sourceQuestionNumber",
    "subject",
    "subject_name",
    "subjectName",
    "topic",
    "year",
}
client: QdrantClient | None = None
embedding_model: TextEmbedding | None = None
sparse_embedding_model: SparseTextEmbedding | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    classLevel: str = Field(min_length=1, max_length=40)
    subject: str = Field(min_length=1, max_length=40)
    topic: str = Field(min_length=1, max_length=160)
    limit: int = Field(default=25, ge=1, le=200)
    excludeIds: list[str] = Field(default_factory=list, max_length=500)


def create_qdrant_client() -> QdrantClient:
    qdrant_url = os.getenv("QDRANT_URL")
    if qdrant_url:
        return QdrantClient(
            url=qdrant_url,
            api_key=os.getenv("QDRANT_API_KEY"),
            timeout=90,
        )

    local_path = Path(__file__).resolve().parent / "qdrant_data"
    return QdrantClient(path=str(local_path))


@asynccontextmanager
async def lifespan(_: FastAPI):
    global client, embedding_model, sparse_embedding_model
    client = create_qdrant_client()
    embedding_model = TextEmbedding(model_name=MODEL_NAME)
    sparse_embedding_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)
    try:
        yield
    finally:
        if client is not None:
            client.close()
            client = None
        embedding_model = None
        sparse_embedding_model = None


app = FastAPI(title="PYQ Qdrant Retrieval", lifespan=lifespan)


def normalize_subject(value: Any) -> str:
    normalized = str(value).strip().lower()
    aliases = {"math": "mathematics", "maths": "mathematics"}
    return aliases.get(normalized, normalized)


def normalize_class(value: Any) -> str:
    normalized = str(value).strip().lower()
    normalized = normalized.replace("class", "").replace("grade", "").strip()
    aliases = {"xii": "12", "12th": "12"}
    return aliases.get(normalized, normalized)


def metadata_matches(
    payload: dict[str, Any],
    class_level: str,
    subject: str,
    topic: str,
) -> bool:
    nested_metadata = payload.get("metadata")
    metadata = {**payload}
    if isinstance(nested_metadata, dict):
        metadata.update(nested_metadata)

    class_value = next(
        (
            metadata[key]
            for key in ("classLevel", "class_level", "class", "grade")
            if metadata.get(key) is not None
        ),
        None,
    )
    subject_value = next(
        (
            metadata[key]
            for key in ("subject", "subjectName", "subject_name")
            if metadata.get(key) is not None
        ),
        None,
    )

    if class_value is not None and normalize_class(class_value) != normalize_class(class_level):
        return False
    if subject_value is not None and normalize_subject(subject_value) != normalize_subject(subject):
        return False
    topic_value = metadata.get("topic")
    if topic_value is not None:
        topic_values = topic_value if isinstance(topic_value, list) else [topic_value]
        normalized_topic = " ".join(topic.lower().split())
        if not any(
            isinstance(value, str)
            and " ".join(value.lower().split()) == normalized_topic
            for value in topic_values
        ):
            return False
    return True


def metadata_for_response(payload: dict[str, Any]) -> dict[str, Any]:
    nested_metadata = payload.get("metadata")
    metadata = {
        key: value
        for key, value in payload.items()
        if key in PUBLIC_METADATA_FIELDS
    }
    if isinstance(nested_metadata, dict):
        metadata.update(
            {
                key: value
                for key, value in nested_metadata.items()
                if key in PUBLIC_METADATA_FIELDS
            }
        )
    return metadata


def merge_ranked_points(
    result_sets: list[list[Any]],
    limit: int,
) -> list[tuple[Any, float]]:
    scores: dict[str, float] = {}
    points: dict[str, Any] = {}
    for result_set in result_sets:
        for rank, point in enumerate(result_set, start=1):
            point_id = str(point.id)
            points[point_id] = point
            scores[point_id] = scores.get(point_id, 0.0) + 1 / (RRF_K + rank)
    ranked = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [(points[point_id], scores[point_id]) for point_id in ranked]


def dense_vector_config(
    collection: Any,
) -> tuple[str | None, Any]:
    vector_config = collection.config.params.vectors
    if isinstance(vector_config, dict):
        if len(vector_config) != 1:
            raise RuntimeError("Question collection must have exactly one dense vector.")
        name, config = next(iter(vector_config.items()))
        return name, config
    return None, vector_config


def sparse_vector_name(collection: Any) -> str | None:
    sparse_config = collection.config.params.sparse_vectors or {}
    configured_name = os.getenv("QDRANT_SPARSE_VECTOR_NAME")
    if configured_name in sparse_config:
        return configured_name
    if len(sparse_config) == 1:
        return next(iter(sparse_config))
    return None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/search")
def search_questions(
    request: SearchRequest,
    authorization: str | None = Header(default=None),
) -> dict[str, list[dict[str, Any]]]:
    expected_token = os.getenv("PYQ_SERVICE_TOKEN")
    if not expected_token:
        raise HTTPException(status_code=503, detail="Retrieval service is not configured.")
    if not authorization or not hmac.compare_digest(
        authorization, f"Bearer {expected_token}"
    ):
        raise HTTPException(status_code=401, detail="Unauthorized.")
    if client is None or embedding_model is None or sparse_embedding_model is None:
        raise HTTPException(status_code=503, detail="Retrieval service is not ready.")

    legacy_collection_name = os.getenv("QDRANT_COLLECTION", "pyq_questions")
    hybrid_collection_name = (
        os.getenv("QDRANT_HYBRID_COLLECTION")
        or os.getenv("QDRANT_COLLECTION2")
        or "pyq_questions_hybrid"
    )
    try:
        vector = list(next(iter(embedding_model.embed([request.query]))))
        exclude_ids = {str(item) for item in request.excludeIds if item}
        candidate_limit = min(
            max(request.limit * 3, len(exclude_ids) + request.limit + 40),
            250,
        )
        prefetch_limit = max(120, candidate_limit)
        collection_names = {
            collection.name for collection in client.get_collections().collections
        }
        ranked_results = []

        if hybrid_collection_name in collection_names:
            collection = client.get_collection(hybrid_collection_name)
            dense_name, dense_config = dense_vector_config(collection)
            if dense_config.size != len(vector):
                raise RuntimeError(
                    f"Qdrant collection {hybrid_collection_name} expects "
                    f"{dense_config.size}-dimension vectors; the configured "
                    f"embedding model produces {len(vector)}."
                )
            sparse_name = sparse_vector_name(collection)
            if sparse_name:
                sparse_vector = next(
                    iter(sparse_embedding_model.query_embed(request.query))
                )
                if len(sparse_vector.indices):
                    dense_prefetch = {"query": vector, "limit": prefetch_limit}
                    if dense_name:
                        dense_prefetch["using"] = dense_name
                    response = client.query_points(
                        collection_name=hybrid_collection_name,
                        prefetch=[
                            models.Prefetch(**dense_prefetch),
                            models.Prefetch(
                                query=models.SparseVector(
                                    indices=list(sparse_vector.indices),
                                    values=list(sparse_vector.values),
                                ),
                                using=sparse_name,
                                limit=prefetch_limit,
                            ),
                        ],
                        query=models.FusionQuery(fusion=models.Fusion.RRF),
                        limit=candidate_limit,
                        with_payload=True,
                    )
                    ranked_results.append(response.points)
                else:
                    LOGGER.warning(
                        "BM25 returned no terms for the question search query"
                    )
                    dense_query = {
                        "collection_name": hybrid_collection_name,
                        "query": vector,
                        "limit": candidate_limit,
                        "score_threshold": MIN_RELEVANCE_SCORE,
                        "with_payload": True,
                    }
                    if dense_name:
                        dense_query["using"] = dense_name
                    response = client.query_points(**dense_query)
                    ranked_results.append(response.points)
            else:
                LOGGER.warning(
                    "Qdrant collection %s has no sparse index; using semantic search only",
                    hybrid_collection_name,
                )
                dense_query = {
                    "collection_name": hybrid_collection_name,
                    "query": vector,
                    "limit": candidate_limit,
                    "score_threshold": MIN_RELEVANCE_SCORE,
                    "with_payload": True,
                }
                if dense_name:
                    dense_query["using"] = dense_name
                response = client.query_points(**dense_query)
                ranked_results.append(response.points)

        if (
            legacy_collection_name in collection_names
            and legacy_collection_name != hybrid_collection_name
        ):
            legacy_collection = client.get_collection(legacy_collection_name)
            legacy_dense_name, legacy_dense_config = dense_vector_config(
                legacy_collection
            )
            if legacy_dense_config.size == len(vector):
                legacy_query = {
                    "collection_name": legacy_collection_name,
                    "query": vector,
                    "limit": candidate_limit,
                    "score_threshold": MIN_RELEVANCE_SCORE,
                    "with_payload": True,
                }
                if legacy_dense_name:
                    legacy_query["using"] = legacy_dense_name
                response = client.query_points(**legacy_query)
                ranked_results.append(response.points)
            else:
                LOGGER.warning(
                    "Skipping legacy Qdrant collection %s because its dense "
                    "vector dimension differs from the configured embedding model",
                    legacy_collection_name,
                )

        if not ranked_results:
            raise RuntimeError("No configured Qdrant question collection was found.")
        ranked_points = merge_ranked_points(ranked_results, candidate_limit)
    except Exception as error:
        LOGGER.exception("Qdrant question search failed")
        raise HTTPException(
            status_code=503,
            detail="Qdrant question search failed.",
        ) from error

    questions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for point, fused_score in ranked_points:
        payload = point.payload or {}
        content = payload.get("content")
        point_id = str(point.id)
        if (
            not isinstance(content, str)
            or not content.strip()
            or point_id in seen_ids
            or point_id in exclude_ids
            or not metadata_matches(
                payload,
                request.classLevel,
                request.subject,
                request.topic,
            )
        ):
            continue

        seen_ids.add(point_id)
        questions.append(
            {
                "id": point_id,
                "content": content,
                "score": fused_score,
                "metadata": metadata_for_response(payload),
            }
        )
        if len(questions) >= request.limit:
            break

    return {"questions": questions}
