import logging
import os
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger("RAG-Ingestion")

load_dotenv()

PERSIST_DIRECTORY = os.getenv(
    "CHROMA_PERSIST_DIRECTORY",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "chroma_db"),
)
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_BATCH_SIZE = 64
MAX_BATCH_ATTEMPTS = 3


def _iter_documents(file_path: str, file_ext: str) -> Iterable[Document]:
    if file_ext == "pdf":
        yield from PyPDFLoader(file_path).lazy_load()
    elif file_ext == "json":
        import json

        with open(file_path, "r", encoding="utf-8") as file:
            content = json.load(file)
        yield Document(page_content=json.dumps(content), metadata={"page": 0})
    else:
        yield from TextLoader(file_path, encoding="utf-8").lazy_load()


def ingest_policy(
    file_path: str,
    metadata: Optional[Dict[str, Any]] = None,
    progress_callback: Optional[Callable[[Dict[str, int]], None]] = None,
) -> None:
    """Parse, chunk, and persist a policy without retaining the whole PDF in memory."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {file_path}")

    file_name = path.name
    file_ext = path.suffix.lower().lstrip(".")
    if file_ext not in {"pdf", "json", "txt"}:
        raise ValueError(f"Unsupported file type: .{file_ext}")

    total_pages = len(PdfReader(file_path).pages) if file_ext == "pdf" else 1
    progress = {"pages_processed": 0, "total_pages": total_pages, "chunks_embedded": 0}
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    vector_store = Chroma(
        persist_directory=PERSIST_DIRECTORY,
        embedding_function=embeddings,
    )
    text_splitter = RecursiveCharacterTextSplitter.from_tiktoken_encoder(
        model_name="gpt-4",
        chunk_size=700,
        chunk_overlap=100,
        add_start_index=True,
    )

    batch: List[Document] = []
    batch_ids: List[str] = []

    def save_batch() -> None:
        if not batch:
            return
        for attempt in range(MAX_BATCH_ATTEMPTS):
            try:
                vector_store.add_documents(batch, ids=batch_ids)
                progress["chunks_embedded"] += len(batch)
                batch.clear()
                batch_ids.clear()
                return
            except Exception:
                if attempt + 1 == MAX_BATCH_ATTEMPTS:
                    logger.exception(
                        "Embedding batch failed after %s attempts for %s",
                        MAX_BATCH_ATTEMPTS,
                        file_name,
                    )
                    raise
                delay = 2 ** attempt
                logger.warning(
                    "Embedding batch attempt %s failed for %s; retrying in %s seconds",
                    attempt + 1,
                    file_name,
                    delay,
                    exc_info=True,
                )
                time.sleep(delay)

    for page_index, page in enumerate(_iter_documents(file_path, file_ext)):
        page_number = int(page.metadata.get("page", page_index))
        page_chunks = text_splitter.split_documents([page])
        for chunk_index, chunk in enumerate(page_chunks):
            chunk.metadata.update(metadata or {})
            chunk.metadata["source"] = file_name
            chunk.metadata["chunk_id"] = (
                f"{file_name}:{page_number}:{chunk.metadata.get('start_index', chunk_index)}"
            )
            batch.append(chunk)
            batch_ids.append(chunk.metadata["chunk_id"])
            if len(batch) >= EMBEDDING_BATCH_SIZE:
                save_batch()

        progress["pages_processed"] = page_index + 1
        if progress_callback:
            progress_callback(dict(progress))

    save_batch()
    if progress_callback:
        progress_callback(dict(progress))
    if progress["chunks_embedded"] == 0:
        raise ValueError(f"No extractable text found in {file_name}")

    logger.info(
        "Successfully ingested %s pages and %s chunks from %s",
        progress["pages_processed"],
        progress["chunks_embedded"],
        file_name,
    )
