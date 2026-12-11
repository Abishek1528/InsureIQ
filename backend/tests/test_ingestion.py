from pathlib import Path

import ingestion


def test_pdf_ingestion_reports_extractable_pages(tmp_path, monkeypatch):
    source = tmp_path / "policy.pdf"
    source.write_bytes(b"test PDF placeholder")
    progress = []

    pages = [
        type("Page", (), {"extract_text": lambda _page: "Policy content"})()
        for _ in range(5)
    ]
    monkeypatch.setattr(ingestion, "PdfReader", lambda _path: type("Reader", (), {"pages": pages})())

    ingestion.ingest_policy(
        str(source),
        metadata={"policy_name": "Test policy"},
        progress_callback=progress.append,
    )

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
