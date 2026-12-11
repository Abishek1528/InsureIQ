import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"

sys.path.insert(0, str(BACKEND))

if os.getenv("VERCEL"):
    os.environ.setdefault(
        "CHROMA_PERSIST_DIRECTORY",
        "/tmp/insureiq/chroma_db",
    )
    os.environ.setdefault(
        "INGESTION_JOBS_DB",
        "/tmp/insureiq/ingestion_jobs.sqlite3",
    )
    os.environ.setdefault(
        "UPLOAD_DIR",
        "/tmp/insureiq/uploads",
    )

from fastapi import FastAPI
from main import app as backend_app

app = FastAPI(title="InsureIQ")
app.mount("/api", backend_app)
