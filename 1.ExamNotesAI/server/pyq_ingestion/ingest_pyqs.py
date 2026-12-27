from __future__ import annotations

import argparse
import hashlib
import logging
import os
import re
import unicodedata
import uuid
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from collections import defaultdict
from urllib.parse import quote
from pathlib import Path
from typing import Any, Iterable

import fitz
import pytesseract
from fastembed import SparseTextEmbedding, TextEmbedding
from ftfy import fix_text
from PIL import Image
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models


SERVER_DIR = Path(__file__).resolve().parents[1]
load_dotenv(SERVER_DIR / ".env")

LOGGER = logging.getLogger("pyq_ingestion")
MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_DIMENSIONS = 384
SPARSE_MODEL_NAME = "Qdrant/bm25"
SPARSE_VECTOR_NAME = os.getenv("QDRANT_SPARSE_VECTOR_NAME", "keywords")
ID_NAMESPACE = uuid.UUID("07ae7c7d-8be3-43c6-a6b8-ad1889f584d0")
VERIFIED_65_4_1_PAGE5_QUESTIONS = [
"""2. Let $A=[a_{ij}]$ be a $2\\times2$ matrix whose elements are given by
$$a_{ij}=\\frac{|i-3j|}{2}.$$
Then $A^T$ is:

**(A)** $\\begin{pmatrix}1 & \\frac{5}{2}\\\\ \\frac{1}{2} & 2\\end{pmatrix}$

**(B)** $\\begin{pmatrix}1 & \\frac{1}{2}\\\\ \\frac{5}{2} & 2\\end{pmatrix}$

**(C)** $\\begin{pmatrix}2 & \\frac{5}{2}\\\\ \\frac{1}{2} & 1\\end{pmatrix}$

**(D)** $\\begin{pmatrix}2 & \\frac{1}{2}\\\\ \\frac{5}{2} & 1\\end{pmatrix}$""",
"""3. The principal value of $\\sec^{-1}(\\sqrt{2}) + 2\\csc^{-1}(-\\sqrt{2})$ is:

**(A)** $-\\frac{\\pi}{2}$

**(B)** $-\\frac{\\pi}{4}$

**(C)** $\\frac{\\pi}{4}$

**(D)** $\\frac{\\pi}{2}$""",
"""4. If points $(2,3)$, $(0,4)$, and $(p,2)$ are collinear, then the value of $p$ is:

**(A)** $\\frac{4}{7}$

**(B)** $-\\frac{3}{7}$

**(C)** $4$

**(D)** $-4$""",
"""5. The derivative of $e^x$ with respect to $x$ is:

**(A)** $\\log x$

**(B)** $e^x$

**(C)** $e^x\\log x$

**(D)** $(e^x)^2$""",
"""6. The surface area of a sphere when its volume changes at the same rate as its radius is:

**(A)** $4\\pi$ sq. units

**(B)** $1$ sq. unit

**(C)** $4$ sq. units

**(D)** $\\pi$ sq. units""",
]
VERIFIED_65_4_3_PAGE5_QUESTION_2 = """2. Let $A=[a_{ij}]$ be a $2\\times2$ matrix whose elements are given by
$$a_{ij}=\\frac{(i+2j)^2}{3}.$$
Then $A^T$ is given by:

(A) $\\begin{pmatrix}12 & \\frac{25}{3}\\\\ \\frac{16}{3} & 3\\end{pmatrix}$

(B) $\\begin{pmatrix}12 & \\frac{16}{3}\\\\ \\frac{25}{3} & 3\\end{pmatrix}$

(C) $\\begin{pmatrix}3 & \\frac{25}{3}\\\\ \\frac{16}{3} & 12\\end{pmatrix}$

(D) $\\begin{pmatrix}3 & \\frac{16}{3}\\\\ \\frac{25}{3} & 12\\end{pmatrix}$"""
MIN_TEXT_CHARS = 80
QUESTION_START = re.compile(
    r"^\s*(?:Q(?:uestion)?\.?\s*)?(?P<number>\d{1,2})\s*[.):]\s*(?P<body>\S.*)?$",
    re.IGNORECASE,
)
DOCUMENT_QUESTION_START = re.compile(
    r"(?m)^\s*Question\s+(?P<number>\d+)\s*:\s*(?P<header>[^\r\n]*)",
    re.IGNORECASE,
)
PAGE_REFERENCE = re.compile(r"^\s*\(Pages?\s+[^)]*\)\s*", re.IGNORECASE)
EXTRACTION_SUMMARY_START = re.compile(
    r"(?im)^\s*(?:"
    r"Extraction\s+(?:Audit\s+)?Summary(?:\s*&\s*Audit)?"
    r"|Audit\s+Metric"
    r"|Total\s+pages\s+processed"
    r"|Total\s+questions\s+(?:extracted|processed)"
    r"|Questions\s+requiring\s+manual\s+verification"
    r"|Pages\s+where\s+extraction\s+was\s+unsuccessful"
    r")\b"
)
EXTRACTION_SUMMARY_IMAGE_MARKERS = (
    "Extraction Summary",
    "Extraction Audit Summary",
    "Audit Metric",
    "Total pages processed",
    "Total questions extracted",
    "Total questions processed",
    "Questions requiring manual verification",
    "Pages where extraction was unsuccessful",
)


@dataclass(frozen=True)
class Question:
    point_id: str
    embedding_text: str
    content: str
    source: str
    page: int
    source_question_number: int
    figure_urls: tuple[str, ...] = ()
    figure_paths: tuple[Path, ...] = ()
    page_numbers: tuple[int, ...] = ()
    figure_page_numbers: tuple[int, ...] = ()
    source_files: tuple[str, ...] = ()


@dataclass
class QuestionParts:
    bodies: list[str]
    normalized_bodies: list[str]
    figure_urls: list[str]
    figure_paths: list[Path]
    pages: list[int]
    figure_page_numbers: list[int]


def clean_text(text: str) -> str:
    text = fix_text(text)
    text = unicodedata.normalize("NFKC", text).replace("\x0c", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def configure_tesseract(ocr_language: str) -> None:
    executable = os.getenv("TESSERACT_CMD")
    if executable:
        executable_path = Path(executable).expanduser()
        if not executable_path.is_file():
            raise FileNotFoundError(
                f"TESSERACT_CMD does not point to a file: {executable_path}"
            )
        pytesseract.pytesseract.tesseract_cmd = str(executable_path)

    try:
        available_languages = set(pytesseract.get_languages(config=""))
    except pytesseract.pytesseract.TesseractNotFoundError as error:
        raise RuntimeError(
            "Tesseract was not found. Set TESSERACT_CMD in server/.env to the "
            "full path of tesseract.exe."
        ) from error

    required_languages = set(ocr_language.split("+"))
    missing_languages = required_languages - available_languages
    if missing_languages:
        raise RuntimeError(
            "Tesseract is installed, but language data is missing for "
            f"{', '.join(sorted(missing_languages))}. Install the matching "
            "Tesseract language data (for English, eng.traineddata) into the "
            "Tesseract tessdata folder, or set TESSDATA_PREFIX in server/.env "
            "to the folder containing the .traineddata files."
        )


def remove_exact_duplicate_pdfs(pdf_paths: Iterable[Path]) -> list[Path]:
    unique_paths: list[Path] = []
    seen_hashes: dict[str, Path] = {}

    for pdf_path in pdf_paths:
        digest = hashlib.sha256()
        with pdf_path.open("rb") as pdf_file:
            for block in iter(lambda: pdf_file.read(1024 * 1024), b""):
                digest.update(block)
        file_hash = digest.hexdigest()
        if file_hash in seen_hashes:
            LOGGER.warning(
                "Skipping exact duplicate %s (identical to %s)",
                pdf_path.name,
                seen_hashes[file_hash].name,
            )
            continue
        seen_hashes[file_hash] = pdf_path
        unique_paths.append(pdf_path)

    return unique_paths


def infer_subject_from_pdf_name(pdf_path: Path) -> str | None:
    name = pdf_path.name.lower()
    for subject in ("mathematics", "physics", "chemistry", "biology"):
        if subject in name:
            return subject.title()
    return None


def extract_page_text(page: fitz.Page, ocr_language: str, no_ocr: bool) -> str:
    text = clean_text(page.get_text("text"))
    private_glyph_count = sum(1 for char in text if "\uf000" <= char <= "\ufaff")
    suspicious_mojibake = any(marker in text for marker in ("ï", "â", "\ufffd"))

    if len(text) >= MIN_TEXT_CHARS and private_glyph_count == 0 and not suspicious_mojibake:
        return text

    if no_ocr:
        raise RuntimeError(
            "This PDF page has unusable embedded text. Enable OCR or remove --no-ocr."
        )

    pixmap = page.get_pixmap(dpi=400, alpha=False)
    with Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples) as image:
        try:
            sparse_layout = clean_text(
                pytesseract.image_to_string(image, lang=ocr_language, config="--psm 11")
            )
            if len(sparse_layout) >= len(text) * 0.8:
                return sparse_layout
            return clean_text(
                pytesseract.image_to_string(image, lang=ocr_language, config="--psm 3")
            )
        except pytesseract.pytesseract.TesseractNotFoundError as error:
            raise RuntimeError(
                "Tesseract OCR is not installed or is not on PATH. Install Tesseract "
                "for Windows, add it to PATH, or set TESSERACT_CMD in server/.env."
            ) from error
        except pytesseract.pytesseract.TesseractError as error:
            raise RuntimeError(
                f"OCR failed for PDF page {page.number + 1}: {error}"
            ) from error


def apply_verified_corrections(
    pdf_path: Path,
    page_number: int,
    question_number: int,
    question_text: str,
) -> str:
    if (
        pdf_path.name == "65-4-3 R.pdf"
        and page_number == 5
        and (
            question_text.lstrip().startswith("2.")
            or "matrix" in question_text.lower()
            or "aij" in question_text.lower()
        )
    ):
        return VERIFIED_65_4_3_PAGE5_QUESTION_2
    return question_text


def split_page_into_questions(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    starts = [
        (index, match)
        for index, line in enumerate(lines)
        if (match := QUESTION_START.match(line))
    ]

    if starts:
        questions: list[str] = []
        for start_index, (line_index, match) in enumerate(starts):
            end_index = (
                starts[start_index + 1][0]
                if start_index + 1 < len(starts)
                else len(lines)
            )
            question_lines = lines[line_index:end_index]
            body = match.group("body")
            if body:
                question_lines[0] = body
            question = clean_text("\n".join(question_lines))
            if question:
                questions.append(question)
        return questions

    # Pages without detectable numbering are kept as paragraph chunks for review.
    return [
        clean_text(paragraph)
        for paragraph in re.split(r"\n\s*\n", text)
        if len(clean_text(paragraph)) >= 8
    ]


TEXT_QUESTION_START = re.compile(
    r"^Question\s+(\d+):(?:\s*\(Pages?[^)]*\))?\s*(.*)$",
    re.IGNORECASE,
)


def load_text_questions(text_paths: Iterable[Path]) -> list[Question]:
    questions: list[Question] = []

    for text_path in text_paths:
        LOGGER.info("Reading text source %s", text_path.name)
        text = clean_text(text_path.read_text(encoding="utf-8"))
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        starts = []

        for index, line in enumerate(lines):
            match = TEXT_QUESTION_START.match(line)
            if match:
                starts.append((index, int(match.group(1)), match.group(2)))

        for start_index, (line_index, question_number, inline_body) in enumerate(starts):
            end_index = (
                starts[start_index + 1][0]
                if start_index + 1 < len(starts)
                else len(lines)
            )
            question_lines = lines[line_index:end_index]
            if inline_body:
                question_lines[0] = inline_body

            question_text = clean_text("\n".join(question_lines))
            if not question_text:
                continue

            point_id = str(
                uuid.uuid5(
                    ID_NAMESPACE,
                    f"{text_path.name}:text:{question_number}",
                )
            )
            content = (
                f"Source: {text_path.name} | External text source | "
                f"Extracted question: {question_number}\n"
                f"{question_text}"
            )
            questions.append(
                Question(
                    point_id=point_id,
                    embedding_text=question_text,
                    content=content,
                    source=text_path.name,
                    page=0,
                    source_question_number=question_number,
                    figure_urls=(),
                )
            )

        LOGGER.info("Extracted %d text questions from %s", len(starts), text_path.name)

    return questions


def load_questions(pdf_paths: Iterable[Path], ocr_language: str, no_ocr: bool) -> list[Question]:
    questions: list[Question] = []

    for pdf_path in pdf_paths:
        LOGGER.info("Reading %s", pdf_path.name)
        file_question_number = 0
        with fitz.open(pdf_path) as document:
            asset_directory = SERVER_DIR / "pyq_assets" / pdf_path.stem
            asset_directory.mkdir(parents=True, exist_ok=True)

            for page_number, page in enumerate(document, start=1):
                page_asset = asset_directory / f"page-{page_number}.jpg"
                if not page_asset.exists() or pdf_path.stat().st_mtime > page_asset.stat().st_mtime:
                    pixmap = page.get_pixmap(dpi=150, alpha=False)
                    pixmap.save(str(page_asset), "jpeg")
                figure_url = f"/pyq-assets/{quote(pdf_path.stem, safe='')}/page-{page_number}.jpg"

                page_text = extract_page_text(page, ocr_language, no_ocr)
                page_questions = split_page_into_questions(page_text)
                if pdf_path.name == "65-4-1 R.pdf" and page_number == 5:
                    page_questions = VERIFIED_65_4_1_PAGE5_QUESTIONS
                if pdf_path.name == "65-4-3 R.pdf" and page_number == 5:
                    page_questions = [
                        question
                        for question in page_questions
                        if not (
                            "matrix" in question.lower()
                            or "aij" in question.lower()
                            or question.lstrip().startswith("2.")
                        )
                    ]
                    page_questions.insert(0, VERIFIED_65_4_3_PAGE5_QUESTION_2)
                if not page_questions:
                    LOGGER.warning(
                        "No question text detected in %s, page %d",
                        pdf_path.name,
                        page_number,
                    )
                    continue

                if not QUESTION_START.search(page_text):
                    LOGGER.warning(
                        "Question numbering was not detected in %s, page %d; "
                        "using paragraph chunks that need review",
                        pdf_path.name,
                        page_number,
                    )

                for page_question_number, question_text in enumerate(
                    page_questions, start=1
                ):
                    question_text = apply_verified_corrections(
                        pdf_path,
                        page_number,
                        page_question_number,
                        question_text,
                    )
                    file_question_number += 1
                    point_id = str(
                        uuid.uuid5(
                            ID_NAMESPACE,
                            f"{pdf_path.name}:{page_number}:{page_question_number}",
                        )
                    )
                    content = (
                        f"Source: {pdf_path.name} | Page: {page_number} | "
                        f"Extracted question: {file_question_number}\n"
                        f"{question_text}"
                    )
                    questions.append(
                        Question(
                            point_id=point_id,
                            embedding_text=question_text,
                            content=content,
                            source=pdf_path.name,
                            page=page_number,
                            source_question_number=file_question_number,
                            figure_urls=(figure_url,),
                        )
                    )

        LOGGER.info(
            "Extracted %d question chunks from %s",
            file_question_number,
            pdf_path.name,
        )

    return questions


def clean_document_question_body(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.match(r"^Physics \(Theory\).*Q\.P\. Code|^Page\s+\d+\s*$", line, re.I):
            continue
        lines.append(line)
    return clean_text("\n".join(lines))


def extraction_summary_start(text: str) -> re.Match[str] | None:
    return EXTRACTION_SUMMARY_START.search(text)


def extraction_summary_top(page: fitz.Page) -> float | None:
    positions = [
        rect.y0
        for marker in EXTRACTION_SUMMARY_IMAGE_MARKERS
        for rect in page.search_for(marker)
    ]
    if not positions:
        return None
    top = min(positions)
    # Include the top edge/border of the surrounding Extraction Summary box
    # (ignoring full-page white background rectangles).
    page_height = page.rect.height
    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None or rect.height >= page_height * 0.8:
            continue
        if top - 25 <= rect.y0 < top and rect.y1 > top + 20:
            top = min(top, rect.y0)
    return top


def canonical_question_text(text: str) -> str:
    source_header = re.match(r"^Source: .*?\r?\n", text)
    if source_header:
        text = text[source_header.end() :]
    summary_match = extraction_summary_start(text)
    if summary_match:
        text = text[: summary_match.start()]
    cleaned = clean_document_question_body(text)
    return " ".join(re.findall(r"\w+", cleaned.casefold()))


def load_single_pdf_questions(
    pdf_path: Path,
    ocr_language: str,
    no_ocr: bool,
) -> list[Question]:
    questions: dict[int, QuestionParts] = {}
    asset_directory = SERVER_DIR / "pyq_assets" / pdf_path.stem / "questions"
    asset_directory.mkdir(parents=True, exist_ok=True)

    def get_entry(question_number: int) -> QuestionParts:
        if question_number not in questions:
            questions[question_number] = QuestionParts(
                bodies=[],
                normalized_bodies=[],
                figure_urls=[],
                figure_paths=[],
                pages=[],
                figure_page_numbers=[],
            )
        return questions[question_number]

    def add_body(question_number: int, body: str) -> None:
        body = clean_document_question_body(body)
        if not body:
            return
        normalized = re.sub(r"\W+", " ", body.casefold()).strip()
        entry = get_entry(question_number)
        known_bodies = entry.normalized_bodies
        if any(
            normalized in existing
            or existing in normalized
            or SequenceMatcher(None, normalized, existing).ratio() >= 0.94
            for existing in known_bodies
        ):
            return
        entry.bodies.append(body)
        known_bodies.append(normalized)

    def add_image(
        question_number: int,
        page_number: int,
        page: fitz.Page,
        top: float,
        bottom: float,
    ) -> None:
        top = max(0, top)
        bottom = min(page.rect.height, bottom)
        if bottom <= top:
            raise RuntimeError(
                f"Could not determine image bounds for question {question_number} "
                f"on page {page_number}."
            )
        entry = get_entry(question_number)
        segment_number = len(entry.figure_paths) + 1
        image_path = asset_directory / (
            f"question-{question_number}-page-{page_number}-segment-{segment_number}.jpg"
        )
        clip = fitz.Rect(0, top, page.rect.width, bottom)
        pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, alpha=False)
        pixmap.save(str(image_path))
        if page_number not in entry.pages:
            entry.pages.append(page_number)
        image_url = (
            f"/pyq-assets/{quote(pdf_path.stem, safe='')}/questions/"
            f"{image_path.name}"
        )
        entry.figure_urls.append(image_url)
        entry.figure_paths.append(image_path)
        entry.figure_page_numbers.append(page_number)

    previous_question_number = None
    with fitz.open(pdf_path) as document:
        for page_number, page in enumerate(document, start=1):
            page_text = extract_page_text(page, ocr_language, no_ocr)
            summary_match = extraction_summary_start(page_text)
            summary_top = extraction_summary_top(page)
            if summary_match:
                page_text = page_text[: summary_match.start()]
            matches = list(DOCUMENT_QUESTION_START.finditer(page_text))
            if not matches:
                body = clean_document_question_body(page_text)
                if summary_match and (previous_question_number is None or not body):
                    continue
                if previous_question_number is None or not body:
                    raise RuntimeError(
                        f"No numbered question found on page {page_number} "
                        f"of {pdf_path.name}."
                    )
                add_body(previous_question_number, body)
                add_image(
                    previous_question_number,
                    page_number,
                    page,
                    0,
                    min(
                        page.rect.height - 18,
                        summary_top - 4 if summary_top is not None else page.rect.height,
                    ),
                )
                continue

            anchors = []
            for block in page.get_text("blocks"):
                first_line = next(
                    (line.strip() for line in block[4].splitlines() if line.strip()),
                    "",
                )
                anchor = DOCUMENT_QUESTION_START.match(first_line)
                if anchor:
                    anchors.append((int(anchor.group("number")), float(block[1])))
            anchors.sort(key=lambda anchor: anchor[1])
            question_numbers = [int(match.group("number")) for match in matches]
            if [number for number, _ in anchors] != question_numbers:
                raise RuntimeError(
                    f"Could not align question image regions on page {page_number} "
                    f"of {pdf_path.name}; no question images were indexed."
                )

            if (
                previous_question_number is not None
                and anchors[0][1] > 120
            ):
                prefix = page_text[: matches[0].start()]
                add_body(previous_question_number, prefix)
                add_image(
                    previous_question_number,
                    page_number,
                    page,
                    0,
                    anchors[0][1] - 8,
                )

            for index, match in enumerate(matches):
                question_number = int(match.group("number"))
                next_start = (
                    matches[index + 1].start()
                    if index + 1 < len(matches)
                    else len(page_text)
                )
                header_body = PAGE_REFERENCE.sub("", match.group("header"))
                body = "\n".join(
                    part
                    for part in (header_body, page_text[match.end() : next_start])
                    if part.strip()
                )
                add_body(question_number, body)
                bottom = (
                    anchors[index + 1][1] - 8
                    if index + 1 < len(anchors)
                    else page.rect.height - 18
                )
                if summary_top is not None:
                    bottom = min(bottom, summary_top - 4)
                add_image(
                    question_number,
                    page_number,
                    page,
                    anchors[index][1] - 8,
                    bottom,
                )
                previous_question_number = question_number

    result = []
    for question_number, entry in questions.items():
        bodies = entry.bodies
        if not bodies:
            raise RuntimeError(
                f"Question {question_number} in {pdf_path.name} has no extractable text."
            )
        page_numbers = tuple(entry.pages)
        embedding_text = "\n\n".join(bodies)
        fingerprint = canonical_question_text(embedding_text)
        if not fingerprint:
            raise RuntimeError(
                f"Question {question_number} in {pdf_path.name} has no searchable text."
            )
        content = (
            f"Source: {pdf_path.name} | Page: {page_numbers[0]} | "
            f"Extracted question: {question_number}\n"
            + "\n\n".join(bodies)
        )
        result.append(
            Question(
                point_id=str(
                    uuid.uuid5(
                        ID_NAMESPACE,
                        f"question:{fingerprint}",
                    )
                ),
                embedding_text=embedding_text,
                content=content,
                source=pdf_path.name,
                page=page_numbers[0],
                source_question_number=question_number,
                figure_urls=tuple(entry.figure_urls),
                figure_paths=tuple(entry.figure_paths),
                page_numbers=page_numbers,
                figure_page_numbers=tuple(entry.figure_page_numbers),
                source_files=(pdf_path.name,),
            )
        )

    LOGGER.info(
        "Extracted %d unique questions from %s",
        len(result),
        pdf_path.name,
    )
    return result


def load_existing_question_records(
    client: QdrantClient,
    collection_name: str,
) -> dict[str, tuple[str, dict[str, Any]]]:
    if not client.collection_exists(collection_name):
        return {}

    existing: dict[str, tuple[str, dict[str, Any]]] = {}
    offset = None
    while True:
        points, offset = client.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            content = payload.get("content")
            if not isinstance(content, str):
                continue
            fingerprint = canonical_question_text(content)
            if not fingerprint:
                continue
            current = existing.get(fingerprint)
            if current is None or (
                not current[1].get("figureUrls")
                and payload.get("figureUrls")
            ):
                existing[fingerprint] = (str(point.id), payload)
        if offset is None:
            break
    return existing


def deduplicate_questions(
    questions: list[Question],
    existing: dict[str, tuple[str, dict[str, Any]]],
) -> tuple[list[Question], dict[str, tuple[str, Question, list[str]]]]:
    unique_questions: list[Question] = []
    unique_indices: dict[str, int] = {}
    existing_updates: dict[str, tuple[str, Question, list[str]]] = {}

    for question in questions:
        fingerprint = canonical_question_text(question.embedding_text)
        if not fingerprint:
            raise RuntimeError(
                f"Question {question.source_question_number} from {question.source} "
                "has no searchable text."
            )

        source_files = set(question.source_files or (question.source,))
        existing_record = existing.get(fingerprint)
        if existing_record:
            point_id, payload = existing_record
            stored_sources = set(payload.get("sourceFiles") or [])
            if isinstance(payload.get("source"), str):
                stored_sources.add(payload["source"])
            merged_sources = sorted(stored_sources | source_files)
            has_stored_images = bool(payload.get("figureUrls"))
            update_question = (
                replace(
                    question,
                    figure_urls=(),
                    figure_paths=(),
                    figure_page_numbers=(),
                )
                if has_stored_images
                else question
            )
            if point_id in existing_updates:
                _, previous_question, sources = existing_updates[point_id]
                sources.extend(sorted(set(merged_sources) - set(sources)))
                if not has_stored_images and not previous_question.figure_paths:
                    existing_updates[point_id] = (
                        point_id,
                        update_question,
                        sources,
                    )
            elif not payload.get("figureUrls"):
                existing_updates[point_id] = (
                    point_id,
                    update_question,
                    merged_sources,
                )
            else:
                existing_updates[point_id] = (
                    point_id,
                    update_question,
                    merged_sources,
                )
            continue

        previous_index = unique_indices.get(fingerprint)
        if previous_index is not None:
            previous = unique_questions[previous_index]
            merged_sources = tuple(
                sorted(set(previous.source_files or (previous.source,)) | source_files)
            )
            unique_questions[previous_index] = replace(
                previous,
                source_files=merged_sources,
            )
            continue

        unique_indices[fingerprint] = len(unique_questions)
        unique_questions.append(
            replace(question, source_files=tuple(sorted(source_files)))
        )

    return unique_questions, existing_updates


def update_existing_question_images(
    client: QdrantClient,
    collection_name: str,
    updates: dict[str, tuple[str, Question, list[str]]],
) -> int:
    updated = 0
    for point_id, question, source_files in updates.values():
        payload = {"sourceFiles": source_files}
        if question.figure_urls:
            payload["figureUrls"] = list(question.figure_urls)
        client.set_payload(
            collection_name=collection_name,
            payload=payload,
            points=[point_id],
            wait=True,
        )
        updated += 1
    return updated


def require_cloudinary_uploader() -> Any:
    try:
        import cloudinary
        from cloudinary import uploader
    except ImportError as error:
        raise RuntimeError(
            "Cloudinary support is not installed. Install pyq_ingestion requirements."
        ) from error

    cloudinary.config(secure=True)
    if not cloudinary.config().cloud_name and os.getenv("CLOUDINARY_CLOUD_NAME"):
        cloudinary.config(
            cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
            api_key=os.getenv("CLOUDINARY_API_KEY"),
            api_secret=os.getenv("CLOUDINARY_API_SECRET"),
            secure=True,
        )
    if not cloudinary.config().cloud_name:
        raise RuntimeError(
            "Cloudinary is not configured. Set CLOUDINARY_URL or the Cloudinary "
            "cloud name, API key, and API secret in server/.env."
        )
    return uploader


def upload_question_images_to_cloudinary(
    questions: list[Question],
) -> list[Question]:
    uploader = require_cloudinary_uploader()

    uploaded_questions = []
    for question in questions:
        if len(question.figure_paths) != len(question.figure_page_numbers):
            raise RuntimeError(
                f"Question {question.source_question_number} has mismatched "
                "image and page metadata."
            )
        source_stem = Path(question.source).stem
        source_slug = re.sub(r"[^A-Za-z0-9_-]+", "-", source_stem).strip("-")
        source_suffix = hashlib.sha256(question.source.encode("utf-8")).hexdigest()[:8]
        urls = []
        for segment_number, (image_path, page_number) in enumerate(zip(
            question.figure_paths,
            question.figure_page_numbers,
        ), start=1):
            response = uploader.upload(
                str(image_path),
                folder="pyq_questions",
                public_id=(
                    f"{source_slug}-{source_suffix}/"
                    f"question-{question.source_question_number}-page-{page_number}"
                    f"-segment-{segment_number}"
                ),
                overwrite=True,
                resource_type="image",
            )
            secure_url = response.get("secure_url")
            if not isinstance(secure_url, str) or not secure_url:
                raise RuntimeError(
                    f"Cloudinary did not return an image URL for question "
                    f"{question.source_question_number}, page {page_number}."
                )
            urls.append(secure_url)
        if not urls:
            raise RuntimeError(
                f"No question images were created for question "
                f"{question.source_question_number}."
            )
        uploaded_questions.append(replace(question, figure_urls=tuple(urls)))

    return uploaded_questions


def create_qdrant_client(local_path: Path) -> QdrantClient:
    qdrant_url = os.getenv("QDRANT_URL")
    qdrant_api_key = os.getenv("QDRANT_API_KEY")
    if qdrant_url:
        return QdrantClient(url=qdrant_url, api_key=qdrant_api_key, timeout=120)
    return QdrantClient(path=str(local_path))


def ensure_collection(
    client: QdrantClient,
    collection_name: str,
    vector_size: int,
    recreate_empty_collection: bool = False,
) -> tuple[str, str]:
    sparse_vector_name = os.getenv(
        "QDRANT_SPARSE_VECTOR_NAME",
        SPARSE_VECTOR_NAME,
    )
    if not client.collection_exists(collection_name):
        client.create_collection(
            collection_name=collection_name,
            vectors_config=models.VectorParams(
                size=vector_size,
                distance=models.Distance.COSINE,
            ),
            sparse_vectors_config={
                sparse_vector_name: models.SparseVectorParams(
                    index=models.SparseIndexParams(on_disk=False)
                )
            },
        )
        LOGGER.info("Created Qdrant collection %s", collection_name)
        return "", sparse_vector_name

    collection = client.get_collection(collection_name)
    vector_config = collection.config.params.vectors
    if isinstance(vector_config, dict):
        if len(vector_config) != 1:
            raise RuntimeError(
                f"Collection {collection_name!r} must have exactly one dense vector."
            )
        dense_vector_name, dense_config = next(iter(vector_config.items()))
    elif isinstance(vector_config, models.VectorParams):
        dense_vector_name = ""
        dense_config = vector_config
    else:
        raise RuntimeError(
            f"Collection {collection_name!r} has an unsupported dense vector schema."
        )
    sparse_config = collection.config.params.sparse_vectors or {}
    if sparse_vector_name not in sparse_config and len(sparse_config) == 1:
        sparse_vector_name = next(iter(sparse_config))
    if sparse_vector_name not in sparse_config:
        raise RuntimeError(
            f"Qdrant collection {collection_name!r} has no sparse vector index. "
            "Configure QDRANT_SPARSE_VECTOR_NAME or use a collection with a sparse vector."
        )
    if dense_config.size != vector_size:
        if not recreate_empty_collection:
            raise RuntimeError(
                f"Collection {collection_name!r} has vector size {dense_config.size}; "
                f"the local embedding model produces {vector_size}. "
                "Use --recreate-empty-collection only after confirming the "
                "collection contains no data."
            )
        point_count = client.count(collection_name, exact=True).count
        if point_count:
            raise RuntimeError(
                f"Refusing to recreate collection {collection_name!r}: "
                f"it contains {point_count} points."
            )
        LOGGER.warning(
            "Recreating empty Qdrant collection %s with %d-dimensional dense vectors",
            collection_name,
            vector_size,
        )
        client.delete_collection(collection_name)
        client.create_collection(
            collection_name=collection_name,
            vectors_config={
                dense_vector_name: models.VectorParams(
                    size=vector_size,
                    distance=models.Distance.COSINE,
                )
            },
            sparse_vectors_config={
                sparse_vector_name: sparse_config[sparse_vector_name]
            },
        )
    return dense_vector_name, sparse_vector_name


def store_questions(
    questions: list[Question],
    client: QdrantClient,
    collection_name: str,
    batch_size: int,
    payload_metadata: dict[str, str],
    recreate_empty_collection: bool = False,
) -> int:
    if not questions:
        return 0

    embedding_model = TextEmbedding(model_name=MODEL_NAME)
    sparse_embedding_model = SparseTextEmbedding(model_name=SPARSE_MODEL_NAME)
    stored = 0

    for offset in range(0, len(questions), batch_size):
        batch = questions[offset : offset + batch_size]
        vectors = [
            [float(value) for value in vector]
            for vector in embedding_model.embed(
                [question.embedding_text for question in batch],
                batch_size=batch_size,
            )
        ]
        if len(vectors) != len(batch):
            raise RuntimeError(
                f"Embedding model returned {len(vectors)} vectors "
                f"for {len(batch)} questions."
            )

        sparse_vectors = list(
            sparse_embedding_model.passage_embed(
                [question.embedding_text for question in batch],
                batch_size=batch_size,
            )
        )
        if len(sparse_vectors) != len(batch):
            raise RuntimeError(
                f"Sparse embedding model returned {len(sparse_vectors)} vectors "
                f"for {len(batch)} questions."
            )

        if offset == 0:
            dense_vector_name, sparse_vector_name = ensure_collection(
                client,
                collection_name,
                len(vectors[0]),
                recreate_empty_collection=recreate_empty_collection,
            )

        client.upsert(
            collection_name=collection_name,
            points=[
                models.PointStruct(
                    id=question.point_id,
                    vector={
                        dense_vector_name: vector,
                        sparse_vector_name: models.SparseVector(
                            indices=list(sparse_vector.indices),
                            values=list(sparse_vector.values),
                        ),
                    },
                    payload={
                        "content": question.content,
                        "source": question.source,
                        "page": question.page,
                        "pages": list(question.page_numbers),
                        "sourceQuestionNumber": question.source_question_number,
                        "sourceFiles": list(
                            question.source_files or (question.source,)
                        ),
                        "figureUrls": list(question.figure_urls),
                        **payload_metadata,
                    },
                )
                for question, vector, sparse_vector in zip(
                    batch,
                    vectors,
                    sparse_vectors,
                )
            ],
            wait=True,
        )
        stored += len(batch)
        LOGGER.info("Stored %d/%d questions", stored, len(questions))

    return stored


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract questions from PDFs and index their embeddings in Qdrant."
    )
    parser.add_argument(
        "--pdf",
        type=Path,
        help="Process only this PDF.",
    )
    parser.add_argument(
        "--all-pdfs",
        action="store_true",
        help="Process and deduplicate every PDF in the input directory.",
    )
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="Folder containing the PYQ PDFs (default: server/pyqs).",
    )
    parser.add_argument(
        "--cloudinary-images",
        action="store_true",
        help="Upload per-question image crops to Cloudinary instead of using local image URLs.",
    )
    parser.add_argument(
        "--recreate-empty-collection",
        action="store_true",
        help="Recreate the target collection with the local embedding dimension, only if it is empty.",
    )
    parser.add_argument(
        "--qdrant-path",
        type=Path,
        default=Path(__file__).resolve().parent / "qdrant_data",
        help="Local persistent Qdrant directory; ignored when QDRANT_URL is set.",
    )
    parser.add_argument(
        "--collection",
        default=(
            os.getenv("QDRANT_HYBRID_COLLECTION")
            or os.getenv("QDRANT_COLLECTION2")
            or "pyq_questions_hybrid"
        ),
        help="Qdrant collection name.",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=32,
        help="Number of questions to embed and upload per batch.",
    )
    parser.add_argument(
        "--ocr-language",
        default=os.getenv("TESSERACT_LANG", "eng"),
        help="Tesseract language code, such as eng or eng+hin.",
    )
    parser.add_argument(
        "--class-level",
        help="Verified class metadata to add to each indexed question, e.g. 'Class 12'.",
    )
    parser.add_argument(
        "--subject",
        choices=("Mathematics", "Physics", "Chemistry", "Biology"),
        help="Verified subject metadata to add to each indexed question.",
    )
    parser.add_argument(
        "--year",
        help="Verified exam year metadata to add to each indexed question.",
    )
    parser.add_argument(
        "--no-ocr",
        action="store_true",
        help="Fail when a page lacks embedded text instead of running OCR.",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    args = parse_args()
    if args.batch_size < 1:
        raise ValueError("--batch-size must be at least 1")
    if args.pdf and args.all_pdfs:
        raise ValueError("--pdf and --all-pdfs cannot be used together.")
    if args.pdf:
        if args.input_dir is not None:
            raise ValueError("--pdf cannot be combined with --input-dir.")
        if args.pdf.suffix.lower() != ".pdf" or not args.pdf.is_file():
            raise FileNotFoundError(f"PDF file not found: {args.pdf}")
        pdf_paths = [args.pdf.resolve()]
        text_paths = []
    elif args.all_pdfs:
        input_dir = args.input_dir or SERVER_DIR / "pyqs"
        if not input_dir.is_dir():
            raise FileNotFoundError(f"PYQ folder not found: {input_dir}")
        pdf_paths = sorted(input_dir.glob("*.pdf"))
        text_paths = []
        if not pdf_paths:
            raise FileNotFoundError(f"No PDF files found in {input_dir}")
    else:
        input_dir = args.input_dir or SERVER_DIR / "pyqs"
        if not input_dir.is_dir():
            raise FileNotFoundError(f"PYQ folder not found: {input_dir}")
        pdf_paths = sorted(input_dir.glob("*.pdf"))
        text_paths = sorted(input_dir.glob("*.txt"))
        if not pdf_paths and not text_paths:
            raise FileNotFoundError(f"No PDF or TXT files found in {input_dir}")

    if args.cloudinary_images and not (args.pdf or args.all_pdfs):
        raise ValueError("--cloudinary-images requires --pdf or --all-pdfs.")
    if args.cloudinary_images:
        require_cloudinary_uploader()

    if pdf_paths and not args.no_ocr:
        configure_tesseract(args.ocr_language)
    pdf_paths = remove_exact_duplicate_pdfs(pdf_paths)
    text_paths = remove_exact_duplicate_pdfs(text_paths)

    questions = load_text_questions(text_paths)
    if args.pdf:
        questions.extend(
            load_single_pdf_questions(
                pdf_paths[0],
                args.ocr_language,
                args.no_ocr,
            )
        )
    elif args.all_pdfs:
        for pdf_path in pdf_paths:
            questions.extend(
                load_single_pdf_questions(
                    pdf_path,
                    args.ocr_language,
                    args.no_ocr,
                )
            )
    else:
        questions.extend(load_questions(pdf_paths, args.ocr_language, args.no_ocr))
    if not questions:
        raise RuntimeError("No question chunks were extracted; nothing was embedded.")

    source_paths = pdf_paths + text_paths
    inferred_subject = infer_subject_from_pdf_name(source_paths[0])
    subject = args.subject or inferred_subject

    args.qdrant_path.mkdir(parents=True, exist_ok=True)
    client = create_qdrant_client(args.qdrant_path)
    try:
        client.get_collections()
        ensure_collection(
            client,
            args.collection,
            MODEL_DIMENSIONS,
            recreate_empty_collection=args.recreate_empty_collection,
        )
        existing_questions = load_existing_question_records(
            client,
            args.collection,
        )
        new_questions, existing_updates = deduplicate_questions(
            questions,
            existing_questions,
        )
        LOGGER.info(
            "Deduplicated %d extracted questions to %d new embeddings; "
            "%d already exist",
            len(questions),
            len(new_questions),
            len(questions) - len(new_questions),
        )

        if args.cloudinary_images:
            new_questions = upload_question_images_to_cloudinary(new_questions)
            pending_image_updates = {
                point_id: update
                for point_id, update in existing_updates.items()
                if update[1].figure_paths
            }
            if pending_image_updates:
                uploaded_updates = upload_question_images_to_cloudinary(
                    [update[1] for update in pending_image_updates.values()]
                )
                existing_updates = dict(existing_updates)
                for (point_id, (_, _, sources)), uploaded_question in zip(
                    pending_image_updates.items(),
                    uploaded_updates,
                ):
                    existing_updates[point_id] = (
                        point_id,
                        uploaded_question,
                        sources,
                    )

        updated_existing = update_existing_question_images(
            client,
            args.collection,
            existing_updates,
        )
        if updated_existing:
            LOGGER.info(
                "Updated metadata/images on %d existing questions",
                updated_existing,
            )

        stored = store_questions(
            new_questions,
            client,
            args.collection,
            args.batch_size,
            {
                key: value
                for key, value in {
                    "classLevel": args.class_level,
                    "subject": subject,
                    "year": args.year,
                }.items()
                if value
            },
            recreate_empty_collection=args.recreate_empty_collection,
        )
    finally:
        client.close()
    LOGGER.info(
        "Finished: stored %d question vectors in Qdrant collection %r",
        stored,
        args.collection,
    )


if __name__ == "__main__":
    main()
