import argparse
import json
import os
import tempfile
import time
from pathlib import Path

from pypdf import PdfReader, PdfWriter


def build_repeated_pdf(source: Path, destination: Path, page_count: int) -> None:
    source_reader = PdfReader(str(source))
    if not source_reader.pages:
        raise ValueError(f"Source PDF has no pages: {source}")

    writer = PdfWriter()
    for page_index in range(page_count):
        writer.add_page(source_reader.pages[page_index % len(source_reader.pages)])
    with destination.open("wb") as output:
        writer.write(output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark incremental PDF ingestion.")
    parser.add_argument("--source", type=Path, default=Path("data/29d6f8c1_m4-5f.pdf"))
    parser.add_argument("--pages", type=int, default=300)
    args = parser.parse_args()
    if args.pages < 300:
        parser.error("--pages must be at least 300 to meet the scale-test target")
    if not args.source.is_file():
        parser.error(f"Source PDF not found: {args.source}")

    with tempfile.TemporaryDirectory(
        prefix="insureiq-scale-test-",
        ignore_cleanup_errors=True,
    ) as temp_dir:
        temporary_root = Path(temp_dir)
        document_path = temporary_root / f"synthetic-{args.pages}-page.pdf"
        build_repeated_pdf(args.source, document_path, args.pages)
        os.environ["CHROMA_PERSIST_DIRECTORY"] = str(temporary_root / "chroma")
        os.environ["INGESTION_JOBS_DB"] = str(temporary_root / "ingestion_jobs.sqlite3")

        from ingestion_jobs import create_ingestion_job, get_ingestion_job

        started = time.perf_counter()
        job = create_ingestion_job(
            str(document_path),
            {"policy_name": "Synthetic scale test", "insurer": "Benchmark"},
        )
        deadline = started + 900
        while True:
            job = get_ingestion_job(job["id"])
            if job is None:
                raise RuntimeError("Scale-test job disappeared from SQLite")
            if job["status"] not in {"queued", "running"}:
                break
            if time.perf_counter() >= deadline:
                raise TimeoutError("Scale-test ingestion exceeded 15 minutes")
            time.sleep(0.1)
        elapsed = time.perf_counter() - started
        if job["status"] != "completed":
            raise RuntimeError(f"Scale-test ingestion failed: {job['error']}")

        chroma_path = temporary_root / "chroma"
        chroma_bytes = sum(
            file_path.stat().st_size
            for file_path in chroma_path.rglob("*")
            if file_path.is_file()
        )

        print(
            json.dumps(
                {
                    "pages_requested": args.pages,
                    "pages_processed": job["pages_processed"],
                    "chunks_embedded": job["chunks_embedded"],
                    "document_bytes": document_path.stat().st_size,
                    "chroma_bytes": chroma_bytes,
                    "elapsed_seconds": round(elapsed, 2),
                    "pages_per_second": round(job["pages_processed"] / elapsed, 2),
                    "source_pdf": str(args.source),
                    "source_pages_repeated": len(PdfReader(str(args.source)).pages),
                    "temporary_directory": str(temporary_root),
                },
                sort_keys=True,
            )
        )


if __name__ == "__main__":
    main()
