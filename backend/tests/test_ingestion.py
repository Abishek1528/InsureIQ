from pathlib import Path

import ingestion
from langchain_core.documents import Document


class FakePdfLoader:
    def __init__(self, _file_path):
        pass

    def lazy_load(self):
        for page_number in range(5):
            yield Document(
                page_content=f"Policy content on page {page_number}",
                metadata={"page": page_number},
            )

    def load(self):
        raise AssertionError("PDF ingestion must use lazy_load")


class FakeTextSplitter:
    @classmethod
    def from_tiktoken_encoder(cls, **_kwargs):
        return cls()

    def split_documents(self, pages):
        return pages


class FakeVectorStore:
    calls = []

    def __init__(self, **_kwargs):
        self.fail_once = True

    def add_documents(self, documents, ids):
        self.calls.append((len(documents), list(ids)))
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("temporary embedding failure")


def test_pdf_ingestion_streams_pages_batches_and_retries(tmp_path, monkeypatch):
    source = tmp_path / "policy.pdf"
    source.write_bytes(b"test PDF placeholder")
    FakeVectorStore.calls = []
    progress = []

    monkeypatch.setattr(ingestion, "PdfReader", lambda _path: type("Reader", (), {"pages": range(5)})())
    monkeypatch.setattr(ingestion, "PyPDFLoader", FakePdfLoader)
    monkeypatch.setattr(ingestion, "RecursiveCharacterTextSplitter", FakeTextSplitter)
    monkeypatch.setattr(ingestion, "HuggingFaceEmbeddings", lambda **_kwargs: object())
    monkeypatch.setattr(ingestion, "Chroma", FakeVectorStore)
    monkeypatch.setattr(ingestion, "EMBEDDING_BATCH_SIZE", 2)
    monkeypatch.setattr(ingestion.time, "sleep", lambda _delay: None)

    ingestion.ingest_policy(
        str(source),
        metadata={"policy_name": "Test policy"},
        progress_callback=progress.append,
    )

    assert [call[0] for call in FakeVectorStore.calls] == [2, 2, 2, 1]
    saved_ids = [chunk_id for _, ids in FakeVectorStore.calls[1:] for chunk_id in ids]
    assert saved_ids == [f"policy.pdf:{page}:0" for page in range(5)]
    assert progress[-1] == {
        "pages_processed": 5,
        "total_pages": 5,
        "chunks_embedded": 5,
    }


def test_ingestion_rejects_missing_file(tmp_path):
    missing_file = Path(tmp_path) / "missing.pdf"

    try:
        ingestion.ingest_policy(str(missing_file))
    except FileNotFoundError as error:
        assert str(missing_file) in str(error)
    else:
        raise AssertionError("Missing files must fail explicitly")
