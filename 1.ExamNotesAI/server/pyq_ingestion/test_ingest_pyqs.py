from __future__ import annotations

import os
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import fitz
from PIL import Image
from qdrant_client import QdrantClient, models

import pyq_ingestion.ingest_pyqs as ingestion
import pyq_ingestion.retrieval_api as retrieval


class SinglePdfIngestionTests(unittest.TestCase):
    def test_collection2_name_is_used_as_hybrid_target_alias(self) -> None:
        with (
            patch.object(sys, "argv", ["ingest_pyqs.py"]),
            patch.dict(
                os.environ,
                {
                    "QDRANT_HYBRID_COLLECTION": "",
                    "QDRANT_COLLECTION2": "QDRANT_COLLECTION2",
                },
            ),
        ):
            args = ingestion.parse_args()

        self.assertEqual(args.collection, "QDRANT_COLLECTION2")

    def test_collection_results_merge_by_rank(self) -> None:
        legacy = [SimpleNamespace(id="shared"), SimpleNamespace(id="legacy")]
        hybrid = [SimpleNamespace(id="hybrid"), SimpleNamespace(id="shared")]

        ranked = retrieval.merge_ranked_points([legacy, hybrid], limit=3)

        self.assertEqual([point.id for point, _ in ranked], ["shared", "hybrid", "legacy"])

    def test_search_endpoint_returns_hybrid_question_images(self) -> None:
        class DenseQueryEmbedding:
            def embed(self, texts: list[str]):
                return iter([[1.0, 0.0, 0.0] for _ in texts])

        class SparseQueryEmbedding:
            def query_embed(self, query: str):
                return iter(
                    [SimpleNamespace(indices=[3], values=[1.0])]
                )

        with tempfile.TemporaryDirectory() as temp_dir:
            qdrant = QdrantClient(path=temp_dir)
            qdrant.create_collection(
                collection_name="hybrid",
                vectors_config={
                    "dense-vector": models.VectorParams(
                        size=3,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "sparese-vector": models.SparseVectorParams(
                        index=models.SparseIndexParams(on_disk=False)
                    )
                },
            )
            qdrant.upsert(
                collection_name="hybrid",
                points=[
                    models.PointStruct(
                        id=str(uuid.uuid4()),
                        vector={
                            "dense-vector": [1.0, 0.0, 0.0],
                            "sparese-vector": models.SparseVector(
                                indices=[3],
                                values=[1.0],
                            ),
                        },
                        payload={
                            "content": "Question about electromagnetic induction",
                            "subject": "Physics",
                            "figureUrls": ["https://images.example/q1.jpg"],
                        },
                    )
                ],
            )

            with (
                patch.object(retrieval, "client", qdrant),
                patch.object(retrieval, "embedding_model", DenseQueryEmbedding()),
                patch.object(
                    retrieval,
                    "sparse_embedding_model",
                    SparseQueryEmbedding(),
                ),
                patch.dict(
                    os.environ,
                    {
                        "PYQ_SERVICE_TOKEN": "test-token",
                        "QDRANT_HYBRID_COLLECTION": "",
                        "QDRANT_COLLECTION2": "hybrid",
                        "QDRANT_COLLECTION": "legacy",
                    },
                ),
            ):
                response = retrieval.search_questions(
                    retrieval.SearchRequest(
                        query="electromagnetic induction",
                        classLevel="Class 12",
                        subject="Physics",
                        topic="induction",
                    ),
                    authorization="Bearer test-token",
                )

            self.assertEqual(len(response["questions"]), 1)
            self.assertEqual(
                response["questions"][0]["metadata"]["figureUrls"],
                ["https://images.example/q1.jpg"],
            )
            qdrant.close()

    def test_search_endpoint_excludes_ids_and_allows_limit_above_50(self) -> None:
        class DenseQueryEmbedding:
            def embed(self, texts: list[str]):
                return iter([[1.0, 0.0, 0.0] for _ in texts])

        class SparseQueryEmbedding:
            def query_embed(self, query: str):
                return iter([SimpleNamespace(indices=[3], values=[1.0])])

        first_id = str(uuid.uuid4())
        second_id = str(uuid.uuid4())
        with tempfile.TemporaryDirectory() as temp_dir:
            qdrant = QdrantClient(path=temp_dir)
            qdrant.create_collection(
                collection_name="hybrid",
                vectors_config={
                    "dense-vector": models.VectorParams(
                        size=3,
                        distance=models.Distance.COSINE,
                    )
                },
                sparse_vectors_config={
                    "sparese-vector": models.SparseVectorParams(
                        index=models.SparseIndexParams(on_disk=False)
                    )
                },
            )
            qdrant.upsert(
                collection_name="hybrid",
                points=[
                    models.PointStruct(
                        id=first_id,
                        vector={
                            "dense-vector": [1.0, 0.0, 0.0],
                            "sparese-vector": models.SparseVector(indices=[3], values=[1.0]),
                        },
                        payload={
                            "content": "First question about Gauss law",
                            "subject": "Physics",
                            "figureUrls": ["https://images.example/q1.jpg"],
                        },
                    ),
                    models.PointStruct(
                        id=second_id,
                        vector={
                            "dense-vector": [0.9, 0.1, 0.0],
                            "sparese-vector": models.SparseVector(indices=[3], values=[0.8]),
                        },
                        payload={
                            "content": "Second question about Gauss law",
                            "subject": "Physics",
                            "figureUrls": ["https://images.example/q2.jpg"],
                        },
                    ),
                ],
            )
            with (
                patch.object(retrieval, "client", qdrant),
                patch.object(retrieval, "embedding_model", DenseQueryEmbedding()),
                patch.object(retrieval, "sparse_embedding_model", SparseQueryEmbedding()),
                patch.dict(
                    os.environ,
                    {
                        "PYQ_SERVICE_TOKEN": "test-token",
                        "QDRANT_HYBRID_COLLECTION": "",
                        "QDRANT_COLLECTION2": "hybrid",
                        "QDRANT_COLLECTION": "legacy",
                    },
                ),
            ):
                response = retrieval.search_questions(
                    retrieval.SearchRequest(
                        query="Gauss law",
                        classLevel="Class 12",
                        subject="Physics",
                        topic="Gauss law",
                        limit=60,
                        excludeIds=[first_id],
                    ),
                    authorization="Bearer test-token",
                )
            self.assertEqual([q["id"] for q in response["questions"]], [second_id])
            qdrant.close()

    def test_repeated_question_sections_merge_and_keep_page_crops(self) -> None:
        question_body = (
            "A long sample question about electromagnetic waves and their "
            "properties, with enough text to avoid OCR fallback. "
        ) * 2
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pdf_path = root / "questions.pdf"
            document = fitz.open()
            for y_position in (80, 160):
                page = document.new_page()
                page.insert_textbox(
                    fitz.Rect(50, y_position, 550, y_position + 220),
                    f"Question 7: (Pages 1-2)\n{question_body}",
                    fontsize=11,
                )
            document.save(pdf_path)
            document.close()

            original_server_dir = ingestion.SERVER_DIR
            ingestion.SERVER_DIR = root / "server"
            try:
                questions = ingestion.load_single_pdf_questions(
                    pdf_path,
                    ocr_language="eng",
                    no_ocr=True,
                )
            finally:
                ingestion.SERVER_DIR = original_server_dir

        self.assertEqual(len(questions), 1)
        question = questions[0]
        self.assertEqual(question.source_question_number, 7)
        self.assertEqual(question.page_numbers, (1, 2))
        self.assertGreaterEqual(len(question.figure_paths), 2)
        self.assertEqual(question.embedding_text.count("electromagnetic waves"), 2)

    def test_extraction_summary_is_excluded_from_question_and_image(self) -> None:
        question_body = (
            "A sufficiently long question about electromagnetic induction "
            "and a changing magnetic flux through a conducting coil."
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pdf_path = root / "summary.pdf"
            document = fitz.open()
            page = document.new_page()
            page.insert_textbox(
                fitz.Rect(50, 60, 550, 220),
                f"Question 1: (Pages 1-2)\n{question_body}",
                fontsize=11,
            )
            page.insert_textbox(
                fitz.Rect(50, 300, 550, 430),
                "Extraction Summary\n"
                "Total questions extracted\n"
                "Questions requiring manual verification",
                fontsize=11,
            )
            document.save(pdf_path)
            document.close()

            original_server_dir = ingestion.SERVER_DIR
            ingestion.SERVER_DIR = root / "server"
            try:
                questions = ingestion.load_single_pdf_questions(
                    pdf_path,
                    ocr_language="eng",
                    no_ocr=True,
                )
            finally:
                ingestion.SERVER_DIR = original_server_dir

            with Image.open(questions[0].figure_paths[0]) as crop:
                crop_height = crop.height

        self.assertEqual(len(questions), 1)
        self.assertNotIn("Extraction Summary", questions[0].embedding_text)
        self.assertLess(crop_height, 792 * 2)

    def test_summary_only_trailing_page_is_not_attached_to_last_question(self) -> None:
        question_body = (
            "A sufficiently long question about electromagnetic induction "
            "and a changing magnetic flux through a conducting coil."
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pdf_path = root / "trailing-summary.pdf"
            document = fitz.open()
            page = document.new_page()
            page.insert_textbox(
                fitz.Rect(50, 60, 550, 220),
                f"Question 1: (Pages 1-2)\n{question_body}",
                fontsize=11,
            )
            page = document.new_page()
            page.insert_textbox(
                fitz.Rect(50, 60, 550, 250),
                "Extraction Summary\n"
                "Total questions extracted\n"
                "Questions requiring manual verification",
                fontsize=11,
            )
            document.save(pdf_path)
            document.close()

            original_server_dir = ingestion.SERVER_DIR
            ingestion.SERVER_DIR = root / "server"
            try:
                questions = ingestion.load_single_pdf_questions(
                    pdf_path,
                    ocr_language="eng",
                    no_ocr=True,
                )
            finally:
                ingestion.SERVER_DIR = original_server_dir

        self.assertEqual(questions[0].page_numbers, (1,))
        self.assertNotIn("Extraction Summary", questions[0].embedding_text)

    def test_extraction_audit_summary_and_box_border_are_excluded(self) -> None:
        question_body = (
            "A sufficiently long question about electromagnetic induction "
            "and a changing magnetic flux through a conducting coil."
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            pdf_path = root / "audit-summary.pdf"
            document = fitz.open()
            page = document.new_page()
            page.insert_textbox(
                fitz.Rect(50, 60, 550, 200),
                f"Question 1: (Pages 1-2)\n{question_body}",
                fontsize=11,
            )
            page.draw_rect(fitz.Rect(50, 286, 545, 440), color=(0.5, 0.5, 0.5))
            page.insert_textbox(
                fitz.Rect(60, 300, 535, 430),
                "Extraction Audit Summary\n"
                "Audit Metric Details\n"
                "Total pages processed 27\n"
                "Total questions extracted 33",
                fontsize=11,
            )
            document.save(pdf_path)
            document.close()

            original_server_dir = ingestion.SERVER_DIR
            ingestion.SERVER_DIR = root / "server"
            try:
                questions = ingestion.load_single_pdf_questions(
                    pdf_path,
                    ocr_language="eng",
                    no_ocr=True,
                )
            finally:
                ingestion.SERVER_DIR = original_server_dir

            with Image.open(questions[0].figure_paths[0]) as crop:
                crop_height = crop.height

        self.assertEqual(len(questions), 1)
        self.assertNotIn("Extraction Audit Summary", questions[0].embedding_text)
        self.assertNotIn("Audit Metric", questions[0].embedding_text)
        self.assertNotIn("Total pages processed", questions[0].embedding_text)
        self.assertLessEqual(crop_height, round((286 - 4) * 2) + 2)

    def test_question_deduplication_uses_normalized_text_and_existing_image(self) -> None:
        first = ingestion.Question(
            point_id=str(uuid.uuid4()),
            embedding_text="What is magnetic flux?",
            content="Source: first.pdf | Page: 1 | Extracted question: 1\nWhat is magnetic flux?",
            source="first.pdf",
            page=1,
            source_question_number=1,
            figure_urls=("/first.jpg",),
            source_files=("first.pdf",),
        )
        second = ingestion.Question(
            point_id=str(uuid.uuid4()),
            embedding_text="What is magnetic flux",
            content="Source: second.pdf | Page: 2 | Extracted question: 1\nWhat is magnetic flux",
            source="second.pdf",
            page=2,
            source_question_number=1,
            figure_urls=("/second.jpg",),
            source_files=("second.pdf",),
        )
        unique, updates = ingestion.deduplicate_questions([first, second], {})
        self.assertEqual(len(unique), 1)
        self.assertEqual(unique[0].source_files, ("first.pdf", "second.pdf"))
        self.assertFalse(updates)

        existing = {
            ingestion.canonical_question_text(first.content): (
                first.point_id,
                {
                    "content": first.content,
                    "source": first.source,
                    "sourceFiles": ["first.pdf"],
                    "figureUrls": ["https://res.cloudinary.com/sample/question.jpg"],
                },
            )
        }
        new, existing_updates = ingestion.deduplicate_questions([second], existing)
        self.assertFalse(new)
        self.assertEqual(len(existing_updates), 1)
        update = existing_updates[first.point_id]
        self.assertFalse(update[1].figure_paths)
        self.assertEqual(update[2], ["first.pdf", "second.pdf"])

    def test_cloudinary_urls_cover_every_question_image_segment(self) -> None:
        class FakeUploader:
            def __init__(self) -> None:
                self.public_ids = []

            def upload(self, image_path: str, **options: Any) -> dict[str, str]:
                public_id = options["public_id"]
                self.public_ids.append(public_id)
                return {"secure_url": f"https://images.example/{public_id}"}

        with tempfile.TemporaryDirectory() as temp_dir:
            first_image = Path(temp_dir) / "first.jpg"
            second_image = Path(temp_dir) / "second.jpg"
            first_image.write_bytes(b"first")
            second_image.write_bytes(b"second")
            question = ingestion.Question(
                point_id=str(uuid.uuid4()),
                embedding_text="question",
                content="question",
                source="paper.pdf",
                page=1,
                source_question_number=25,
                figure_paths=(first_image, second_image),
                page_numbers=(1,),
                figure_page_numbers=(1, 1),
            )
            uploader = FakeUploader()
            with patch.object(
                ingestion,
                "require_cloudinary_uploader",
                return_value=uploader,
            ):
                uploaded = ingestion.upload_question_images_to_cloudinary([question])

        self.assertEqual(len(uploaded[0].figure_urls), 2)
        self.assertEqual(len(set(uploader.public_ids)), 2)

    def test_existing_dense_collection_is_not_modified(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            client = QdrantClient(path=temp_dir)
            try:
                client.create_collection(
                    collection_name="questions",
                    vectors_config=models.VectorParams(
                        size=3,
                        distance=models.Distance.COSINE,
                    ),
                )
                with self.assertRaisesRegex(RuntimeError, "no sparse vector index"):
                    ingestion.ensure_collection(client, "questions", vector_size=3)
                sparse_vectors = client.get_collection(
                    "questions"
                ).config.params.sparse_vectors
                self.assertFalse(sparse_vectors)
            finally:
                client.close()

    def test_empty_named_collection_can_be_recreated_to_local_dimensions(self) -> None:
        sparse_config = models.SparseVectorParams(
            index=models.SparseIndexParams(on_disk=False),
            modifier=models.Modifier.IDF,
        )

        class FakeQdrant:
            def __init__(self) -> None:
                self.deleted = False
                self.created = None

            def collection_exists(self, name: str) -> bool:
                return True

            def get_collection(self, name: str):
                if self.deleted:
                    return SimpleNamespace(
                        config=SimpleNamespace(
                            params=SimpleNamespace(
                                vectors={
                                    "dense-vector": models.VectorParams(
                                        size=384,
                                        distance=models.Distance.COSINE,
                                    )
                                },
                                sparse_vectors={"sparese-vector": sparse_config},
                            )
                        )
                    )
                return SimpleNamespace(
                    config=SimpleNamespace(
                        params=SimpleNamespace(
                            vectors={
                                "dense-vector": models.VectorParams(
                                    size=1536,
                                    distance=models.Distance.COSINE,
                                )
                            },
                            sparse_vectors={"sparese-vector": sparse_config},
                        )
                    )
                )

            def count(self, name: str, exact: bool):
                return SimpleNamespace(count=0)

            def delete_collection(self, name: str) -> None:
                self.deleted = True

            def create_collection(
                self,
                collection_name: str,
                vectors_config,
                sparse_vectors_config,
            ) -> None:
                self.created = (vectors_config, sparse_vectors_config)

        client = FakeQdrant()
        names = ingestion.ensure_collection(
            client,
            "questions",
            vector_size=384,
            recreate_empty_collection=True,
        )
        self.assertEqual(names, ("dense-vector", "sparese-vector"))
        self.assertTrue(client.deleted)
        self.assertEqual(
            client.created[0]["dense-vector"].size,
            384,
        )
        self.assertEqual(client.created[1]["sparese-vector"], sparse_config)

    def test_store_questions_adds_sparse_vectors_and_supports_fusion(self) -> None:
        class DenseEmbedding:
            def __init__(self, model_name: str) -> None:
                self.model_name = model_name

            def embed(self, texts: list[str], batch_size: int):
                return iter([[1.0, 0.0, 0.0] for _ in texts])

        class SparseEmbedding:
            def __init__(self, model_name: str) -> None:
                self.model_name = model_name

            def passage_embed(self, texts: list[str], batch_size: int):
                return iter(
                    [
                        SimpleNamespace(indices=[3, 5], values=[0.7, 0.3])
                        for _ in texts
                    ]
                )

        with tempfile.TemporaryDirectory() as temp_dir:
            client = QdrantClient(path=temp_dir)
            try:
                question = ingestion.Question(
                    point_id=str(uuid.uuid4()),
                    embedding_text="electromagnetic wave question",
                    content="Source: sample.pdf | Page: 1 | Extracted question: 1\nQuestion text",
                    source="sample.pdf",
                    page=1,
                    source_question_number=1,
                    figure_urls=("https://images.example/question.jpg",),
                    page_numbers=(1,),
                )
                with (
                    patch.object(ingestion, "TextEmbedding", DenseEmbedding),
                    patch.object(ingestion, "SparseTextEmbedding", SparseEmbedding),
                ):
                    stored = ingestion.store_questions(
                        [question],
                        client,
                        "questions",
                        batch_size=1,
                        payload_metadata={"subject": "Physics"},
                    )

                self.assertEqual(stored, 1)
                response = client.query_points(
                    collection_name="questions",
                    prefetch=[
                        models.Prefetch(query=[1.0, 0.0, 0.0], limit=5),
                        models.Prefetch(
                            query=models.SparseVector(indices=[3], values=[1.0]),
                            using=ingestion.SPARSE_VECTOR_NAME,
                            limit=5,
                        ),
                    ],
                    query=models.FusionQuery(fusion=models.Fusion.RRF),
                    limit=5,
                    with_payload=True,
                )
                self.assertEqual(len(response.points), 1)
                self.assertEqual(response.points[0].payload["subject"], "Physics")
                self.assertEqual(
                    response.points[0].payload["figureUrls"],
                    ["https://images.example/question.jpg"],
                )
            finally:
                client.close()


if __name__ == "__main__":
    unittest.main()
