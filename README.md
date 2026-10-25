# AcademicFlow

Self-hosted agentic literature-review pipeline: ingests academic papers, extracts findings with an LLM (Google Gemini) and detects contradictions across studies using RAG over a pgvector store. Orchestrated with Dagster, with a Streamlit dashboard for results.

## Prerequisites

- Set `GEMINI_API_KEY` in `.env` using a key generated from the Google Gemini API
- Python 3.12 + `uv` (never `pip`)
- Docker (for Postgres + pgvector: `docker compose up -d postgres`)

## Running the application

One command, everything runs in Docker containers:

```bash
docker compose up -d                 # Postgres + migrate + Dagster + Streamlit
```

| Service | URL | Purpose |
|---|---|---|
| `postgres` | `localhost:5432` | Postgres + pgvector |
| `migrate` | n/a (one-shot) | runs `alembic upgrade head` once |
| `dagster` | [localhost:3000](http://localhost:3000) | orchestrator, scheduled daily at 09:00 |
| `streamlit` | [localhost:8501](http://localhost:8501) | dashboard |

To stop:

```bash
docker compose down
# or remove everything, including volumes
docker compose down -v
```

### Manual run (mainly for local development)

```bash
docker compose up -d postgres
uv run alembic upgrade head
uv run dagster dev -m academicflow.pipeline
uv run streamlit run src/academicflow/dashboard/Home.py
```

## Abstract

AcademicFlow is a self-hosted research assistant for automated literature synthesis. It ingests newly published papers from arXiv every day, triages them in two cost-aware stages (title and abstract first, full PDF only when needed), extracts structured findings (methodology, results, limitations) directly from the PDFs with an LLM, and detects contradictions between studies by pairing semantically similar findings through vector similarity and having the LLM arbitrate each pair. Verified results are organised into a review matrix and served through a researcher-facing dashboard. The system is built for researchers and practitioners who run literature reviews and need to keep up with a fast-moving field without reading every paper end to end. Key decisions are left to the human; the pipeline removes the mechanical work of triage, extraction and comparison.

Written as a BSc thesis at Babeș-Bolyai University (Business Informatics, 2026). Full text in Romanian: [`docs/thesis.pdf`](docs/thesis.pdf).

## Highlights

- **LLM output treated as data**: every model response is validated against a Pydantic schema; hallucinated foreign keys are filtered before any database write.
- **Cost as an architectural constraint**: two-stage triage, extract-once-reuse-everywhere across research topics, network-level caching of uploaded PDFs, and per-feature token spend visible in a Telemetry page.
- **Idempotent, concurrent-safe pipeline**: Dagster assets with unique database indexes and idempotent writes; a sensor closes failed runs cleanly so nothing is left "running".
- **Around 420 automated tests** running in under 5 seconds: pure unit tests, repository tests on a real PostgreSQL built from the full Alembic migration history, Dagster asset tests with a mocked LLM client, and 8 opt-in live integration tests against arXiv and Gemini. CI runs ruff, mypy (strict) and the non-integration suite on every push.
- **Known limitations**: single data source (arXiv), single user, single machine; contradiction detection compares paper-level findings within a topic, not sentence-level claims; extraction quality is bounded by the LLM; no labelled corpus or usability study yet.
