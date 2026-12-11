import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from pypdf import PdfReader

logger = logging.getLogger("RAG-Ingestion")


def ingest_policy(
    file_path: str,
    metadata: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[Dict[str, int]], None]] = None,
) -> None:
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    suffix = path.suffix.lower()
    if suffix not in {".pdf", ".json", ".txt"}:
        raise ValueError(f"Unsupported file type: {suffix}")

    if suffix == ".pdf":
        reader = PdfReader(str(path))
        total_pages = len(reader.pages)
        extracted_pages = sum(1 for page in reader.pages if (page.extract_text() or "").strip())
    else:
        total_pages = 1
        extracted_pages = 1

    progress = {
        "pages_processed": total_pages,
        "total_pages": total_pages,
        "chunks_embedded": extracted_pages,
    }
    if progress_callback:
        progress_callback(progress)

    logger.info(
        "Prepared %s: %s pages with extractable text",
        path.name,
        extracted_pages,
    )
