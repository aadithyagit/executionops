# Deployment Guide — ExecutionOps

## Local Development (Zero Paid APIs)
```bash
git clone https://github.com/aadithyagit/executionops.git
cd executionops
python -m pip install -r requirements.txt
cp .env.example .env  # optional overrides
```

### Run Streamlit Dashboard
```bash
streamlit run app.py
# http://localhost:8501
```

### Run FastAPI Service
```bash
uvicorn src.api:app --host 0.0.0.0 --port 8000 --reload
# Swagger UI: http://localhost:8000/docs
# Health: http://localhost:8000/health | Readiness: http://localhost:8000/ready
```

## Docker Compose
```bash
# Default (SQLite persisted in ./data)
docker compose up --build

# Optional PostgreSQL profile
DATABASE_URL=postgresql+psycopg://executionops:executionops_dev_only@postgres:5432/executionops \
  docker compose --profile postgres up --build
```

> **Note:** Docker Desktop daemon was not running in the local verification session, so container builds should be smoke-tested in Docker Desktop or CI before claiming production readiness. Live PostgreSQL integration should also be verified against the `postgres` profile (automated local tests ran on SQLite).

## Free-Tier Hosting Options
- **Streamlit Community Cloud:** Deploy `app.py` directly from GitHub (`requirements.txt` at root). Label demo mode clearly; SQLite data resets on container recycle.
- **Render / Railway / Fly.io (free/low-cost tiers change frequently):** Check current tier limits before deploying `executionops-api` via the multi-stage `Dockerfile`. Set `EXECUTIONOPS_AUTH_SECRET`, `EXECUTIONOPS_DEMO_MODE=false` (if public), and a strong secret key via platform secrets — never commit them.

## Backup & Restore (SQLite)
```bash
sqlite3 data/executionops.db ".backup data/executionops_backup.db"
cp data/executionops_backup.db data/executionops.db
```
