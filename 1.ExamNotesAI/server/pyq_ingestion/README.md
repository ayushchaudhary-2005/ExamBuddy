# PYQ embeddings and retrieval service

The ingestion script reads PDFs inside `server/pyqs`, extracts question chunks,
creates dense and sparse embeddings, and upserts Qdrant points with question
text, source metadata, and image URLs. The FastAPI retrieval service combines
semantic and keyword results with reciprocal-rank fusion. Express handles
authentication, Groq topic validation and candidate selection, credits, and
history. Groq only returns IDs selected from Qdrant results; the backend returns
the original stored text.

## Setup on Windows

From `server`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\pyq_ingestion\requirements.txt
```

Install the Tesseract OCR application separately when processing scanned PDFs.
Text-based PDFs can use `--no-ocr`. You can either add the folder
containing `tesseract.exe` to `PATH`, or set its full executable path in
`server/.env`:

```env
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
TESSERACT_LANG=eng
```

Use the actual location where you installed Tesseract. `TESSERACT_CMD` must
point to `tesseract.exe`, not just the containing folder. `TESSERACT_LANG`
defaults to `eng`; for Hindi papers, install Tesseract's Hindi language data
and set `TESSERACT_LANG=hin` or `TESSERACT_LANG=eng+hin`.

The script checks that the requested OCR language data is installed before
processing PDFs. If it reports missing `eng.traineddata`, modify or rerun the
Tesseract Windows installer and select the English language data, or place the
official `eng.traineddata` file in the install's `tessdata` directory. If your
language files are stored elsewhere, set `TESSDATA_PREFIX` in `server/.env` to
the directory containing them.

## Run

```powershell
python .\pyq_ingestion\ingest_pyqs.py
```

By default, Qdrant uses persistent local storage under
`server/pyq_ingestion/qdrant_data`. To use a Qdrant server instead, set
`QDRANT_URL` and, if required, `QDRANT_API_KEY`. `QDRANT_COLLECTION` names the
legacy dense-only collection (default `pyq_questions`);
`QDRANT_HYBRID_COLLECTION` names the dense-plus-sparse collection (default
`pyq_questions_hybrid`). `QDRANT_COLLECTION2` is also accepted as an alias for
the hybrid collection name. The ingestion script writes to the hybrid collection.
The script reads these settings from `server/.env` or the process environment.

For Qdrant Cloud, add the following to `server/.env` and replace the example
values with the credentials from your Qdrant cluster:

```env
QDRANT_URL=https://your-cluster-address
QDRANT_API_KEY=your-qdrant-api-key
QDRANT_COLLECTION=pyq_questions
QDRANT_HYBRID_COLLECTION=pyq_questions_hybrid
```

`QDRANT_URL` and `QDRANT_API_KEY` are only needed for a remote Qdrant server.
Without them, the script uses local persistent Qdrant storage and needs no
Qdrant credentials. FastEmbed creates embeddings locally, so no embedding API
key is required. Do not post real API keys in chat or commit them to source
control.

The first run downloads the FastEmbed model
`sentence-transformers/all-MiniLM-L6-v2` (384 dimensions) and the `Qdrant/bm25`
tokenizer for sparse keyword vectors. The input PDFs are not uploaded to the
embedding models; embeddings run locally. If
`QDRANT_URL` points to a remote database, extracted question content and vectors
are sent to that Qdrant server.

Question splitting uses visible question numbering when detected and otherwise
falls back to page paragraphs. Scanned-paper OCR and automatic splitting can
make mistakes, so review the logged fallback pages and extracted content
before using it for frequency analytics or student answers. This script
does not infer or store class, topic, or marks. Subject and year metadata are
added only when supplied or identified from the source filename.

### Ingesting one PDF with per-question images

Use `--pdf` to select one file explicitly; this does not scan the other PDFs in
`server/pyqs`. It extracts each numbered question, merges repeated question
sections across pages, renders a crop for each question/page, uploads those
crops to Cloudinary, and indexes dense plus BM25 sparse vectors in Qdrant.
Use `--all-pdfs` to run the same question-aware extraction over every PDF in
the input directory. Extraction-summary/audit sections are excluded from both
question text and image crops. Exact normalized question text is deduplicated
against the batch and existing Qdrant points before any Cloudinary uploads or
embedding work; duplicate sources are recorded in `sourceFiles`, while an
existing Cloudinary image is retained.
Cloudinary credentials must be configured locally as `CLOUDINARY_URL` or the
`CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, and
`CLOUDINARY_API_SECRET` variables. Never put credential values in chat or
source control.

From `server`:

```powershell
python .\pyq_ingestion\ingest_pyqs.py `
  --pdf .\pyqs\pyq1questions.pdf `
  --subject Physics `
  --cloudinary-images `
  --no-ocr `
  --recreate-empty-collection
```

Only verified metadata is stored. For this paper, the PDF title identifies
Physics; the command intentionally omits class and year. Rerunning the same
file uses deterministic Qdrant IDs and Cloudinary public IDs.
`--recreate-empty-collection` is only needed when the existing target's dense
dimension does not match the local embedding model; it refuses to replace a
collection containing points. The existing collection's named dense and sparse
vectors are preserved when it is recreated.

To ingest all PDFs currently in the input folder without duplicate questions:

```powershell
python .\pyq_ingestion\ingest_pyqs.py `
  --all-pdfs `
  --subject Physics `
  --cloudinary-images `
  --no-ocr
```

The ingestion script writes hybrid vectors to `QDRANT_HYBRID_COLLECTION` and
does not modify the legacy dense-only collection. The retrieval API combines
ranked results from both collections; older points remain searchable
semantically, while new hybrid points also participate in keyword ranking.

The script is safe to rerun for the same unchanged PDF filenames and question
positions: deterministic IDs cause Qdrant to replace those points instead of
adding duplicates. It does not remove stale points if a PDF is deleted, renamed,
or produces fewer chunks on a later run; use a fresh collection when rebuilding
after such changes.

Each ingested point also stores its source filename, page number, and extracted
chunk number. Add class, subject, or year metadata only when it has been
independently verified for every PDF in the input folder. For example:

```powershell
python .\pyq_ingestion\ingest_pyqs.py --class-level "Class 12" --subject Mathematics --year 2024
```

These options update the existing deterministic Qdrant points' payloads as they
are re-embedded. Do not apply a shared class/year flag to mixed papers.

## Question search API

Set these variables in the server environment (do not commit secret values):

```env
GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=openai/gpt-oss-120b
PYQ_SERVICE_URL=http://127.0.0.1:8100
PYQ_SERVICE_TOKEN=use-the-same-long-random-value-for-both-services
```

`GROQ_MODEL` is optional. The backend also accepts the legacy key variable
`GROK_API_KEY`, so the existing key in `server/.env` does not need to be
renamed. `PYQ_SERVICE_URL` defaults to the local URL above during local
development and is required on Render. `PYQ_SERVICE_TOKEN` must be set to the
same value in the Express server and retrieval API. Set Qdrant URL, API key,
and collection on the retrieval API and ingestion environment.

Start the retrieval API from the `server` directory in one terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn pyq_ingestion.retrieval_api:app --host 127.0.0.1 --port 8100
```

Start Express in another terminal:

```powershell
npm run dev
```

### Deploying the retrieval API on Render

The Node backend and FastAPI retrieval API are separate services. The local
default `http://127.0.0.1:8100` only works when both processes run on the same
machine. On Render, create a **Private Service** for FastAPI in the same region
as the Node backend:

- Root Directory: `1.ExamNotesAI/server`
- Build Command: `pip install -r pyq_ingestion/requirements.txt`
- Start Command: `uvicorn pyq_ingestion.retrieval_api:app --host 0.0.0.0 --port 10000`

Set `PYQ_SERVICE_TOKEN`, `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`,
and `QDRANT_HYBRID_COLLECTION` on the Python service. Set the same token on the Node
backend, plus `PYQ_SERVICE_URL` pointing to the FastAPI
service's internal address from Render's **Connect** panel, including its port
(for example, `http://<internal-hostname>:10000`). The browser must continue
calling only the Node backend; do not expose the private retrieval service or
its token to the frontend.

Also configure `GROQ_API_KEY` on the Node backend; never place server secrets
in frontend code. After saving environment variables, redeploy both services.

Existing Qdrant records contain only `content`, not verified class, subject,
topic, year, or marks metadata. Retrieval applies class, subject, and topic
filtering when those metadata fields exist on a point. Where they do not, Groq
is asked to reject candidates that do not match the selected class, subject,
and topic. The service does not infer or add missing metadata. Semantic
retrieval currently applies a 0.45 cosine-score floor so low-scoring unrelated
matches are excluded rather than used to fill the ten-question limit.

### Calling and checking the APIs

The student-facing endpoint is the authenticated Express API:

```text
POST http://localhost:8001/api/notes/generate-questions
Cookie: token=<login JWT>
Content-Type: application/json
```

Request body:

```json
{
  "classLevel": "Class 12",
  "subject": "Mathematics",
  "topic": "Matrices"
}
```

On success, Express returns `data.questions` (up to 10 Qdrant-backed
questions), the validated topic, `noteId`, and `creditsLeft`. A question's
text and source details come from the stored Qdrant payload; Groq only
validates the topic and selects IDs from retrieved candidates. This endpoint
requires the student's login cookie and a working Groq API key.

The private FastAPI service used by Express exposes:

```text
GET  http://127.0.0.1:8100/health
POST http://127.0.0.1:8100/search
Authorization: Bearer <PYQ_SERVICE_TOKEN>
Content-Type: application/json
```

`/search` accepts `query`, `classLevel`, `subject`, `topic`, and an optional
`limit` from 1 to 50. It returns `questions` containing each Qdrant point's
ID, original `content`, similarity `score`, and available verified metadata.
For example:

```json
{
  "query": "Class 12 Mathematics matrices determinants",
  "classLevel": "Class 12",
  "subject": "Mathematics",
  "topic": "Matrices",
  "limit": 10
}
```

Keep `/search` private to the backend; do not put `PYQ_SERVICE_TOKEN` or
Qdrant credentials in the frontend. `/health` confirms that the API process is
responding; a successful authenticated `/search` is the check that also
exercises embedding and Qdrant connectivity.
