# AcademicFlow

Asistent de cercetare local bazat pe LLM

## Cerințe preliminare:

— setează `GEMINI_API_KEY` în `.env` folosind o cheie generată Google Gemini API  
- Python 3.12 + `uv` (never `pip`)
- Docker (pentru Postgres + pgvector — `docker compose up -d postgres`)

## Lansare aplicație

O singură comandă, totul e executat într-un container Docker

```bash
docker compose up -d                 # Postgres + migrate + Dagster + Streamlit
```

| Service | URL | Purpose |
|---|---|---|
| `postgres` | `localhost:5432` | Postgres + pgvector |
| `migrate` | — (one-shot) | execută `alembic upgrade head` o singură dată |
| `dagster` | [localhost:3000](http://localhost:3000) | orchestrator rulare zilnică 09:00 |
| `streamlit` | [localhost:8501](http://localhost:8501) | tablou de comandă |

Pentru oprirea execuției:

```bash
docker compose down
# sau ștergere totală
docker compose down -v
```

### Executare manuală (mai mult pentru development local)

```bash
docker compose up -d postgres
uv run alembic upgrade head
uv run dagster dev -m academicflow.pipeline
uv run streamlit run src/academicflow/dashboard/Home.py
```