# AcademicFlow

Agentic literature-review pipeline: ingests academic papers, extracts findings with an LLM (Google Gemini) and detects contradictions across studies using RAG over a pgvector store. Orchestrated with Dagster, with a Streamlit dashboard for results.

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
