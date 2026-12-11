import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List

from pypdf import PdfReader

logger = logging.getLogger("RAG-Retrieval")
TOP_K = 8
CHUNK_SIZE = 1800
CHUNK_OVERLAP = 250


def _chunk_text(text: str, source: str) -> List[Dict[str, Any]]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []

    chunks = []
    start = 0
    chunk_index = 0
    while start < len(clean):
        end = min(start + CHUNK_SIZE, len(clean))
        chunk_index += 1
        chunks.append({
            "content": clean[start:end],
            "source": source,
            "page": max(1, (start // CHUNK_SIZE) + 1),
            "policy_name": "Uploaded policy",
            "insurer": "Unknown",
            "score": 0.0,
        })
        start += CHUNK_SIZE - CHUNK_OVERLAP
    return chunks


def _extract_file(file_path: Path) -> List[Dict[str, Any]]:
    suffix = file_path.suffix.lower()
    try:
        if suffix == ".pdf":
            reader = PdfReader(str(file_path))
            chunks = []
            for page_number, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ""
                for chunk in _chunk_text(text, file_path.name):
                    chunk["page"] = page_number
                    chunks.append(chunk)
            return chunks
        if suffix == ".txt":
            return _chunk_text(file_path.read_text(encoding="utf-8"), file_path.name)
        if suffix == ".json":
            data = json.loads(file_path.read_text(encoding="utf-8"))
            return _chunk_text(json.dumps(data, ensure_ascii=False), file_path.name)
    except Exception as error:
        logger.warning("Unable to read %s: %s", file_path, error)
    return []


def get_vector_store():
    return None


def retrieve_policy_chunks(query: str) -> List[Dict[str, Any]]:
    if not query or not query.strip():
        return []

    upload_dir = Path(os.getenv("UPLOAD_DIR", Path(__file__).with_name("data")))
    if not upload_dir.exists():
        return []

    terms = {term.lower() for term in re.findall(r"[A-Za-z0-9]+", query) if len(term) >= 3}
    ranked = []

    for file_path in upload_dir.iterdir():
        if not file_path.is_file() or file_path.suffix.lower() not in {".pdf", ".txt", ".json"}:
            continue
        for chunk in _extract_file(file_path):
            content_lower = chunk["content"].lower()
            score = sum(content_lower.count(term) for term in terms)
            if terms and score == 0:
                continue
            chunk["score"] = float(score)
            ranked.append(chunk)

    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked[:TOP_K]


def build_context(chunks: List[Dict[str, Any]]) -> str:
    if not chunks:
        return "No relevant context found."
    return "\n\n".join(
        f"--- Chunk {index} [Source: {chunk['source']}, Page: {chunk['page']}, "
        f"Policy: {chunk.get('policy_name', 'Unknown')}, Insurer: {chunk.get('insurer', 'Unknown')}] ---\n"
        f"{chunk['content']}"
        for index, chunk in enumerate(chunks, 1)
    )


def delete_policy_from_db(file_name: str) -> bool:
    upload_dir = Path(os.getenv("UPLOAD_DIR", Path(__file__).with_name("data")))
    removed = False
    for file_path in upload_dir.iterdir() if upload_dir.exists() else []:
        if file_path.is_file() and file_name in file_path.name:
            file_path.unlink()
            removed = True
    return removed


def list_indexed_policies() -> List[Dict[str, Any]]:
    upload_dir = Path(os.getenv("UPLOAD_DIR", Path(__file__).with_name("data")))
    policies = []
    if not upload_dir.exists():
        return policies
    for file_path in sorted(upload_dir.iterdir()):
        if file_path.is_file() and file_path.suffix.lower() in {".pdf", ".txt", ".json"}:
            policies.append({
                "source": file_path.name,
                "policy_name": "Uploaded policy",
                "insurer": "Unknown",
                "upload_date": "Unknown",
                "file_type": file_path.suffix.upper().lstrip("."),
            })
    return policies


def update_policy_metadata(source: str, new_metadata: Dict[str, Any]) -> bool:
    return bool(source)
