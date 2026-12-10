import ingestion_jobs


def _use_test_database(monkeypatch, tmp_path):
    database_path = tmp_path / "jobs.sqlite3"
    monkeypatch.setattr(ingestion_jobs, "JOB_DB_PATH", str(database_path))
    ingestion_jobs._initialize_db()


def test_job_is_persisted_before_background_queue_runs(monkeypatch, tmp_path):
    _use_test_database(monkeypatch, tmp_path)
    queued = []
    monkeypatch.setattr(
        ingestion_jobs,
        "_enqueue",
        lambda job_id, file_path, metadata: queued.append((job_id, file_path, metadata)),
    )
    uploaded_file = tmp_path / "policy.pdf"
    uploaded_file.write_bytes(b"uploaded")

    job = ingestion_jobs.create_ingestion_job(
        str(uploaded_file),
        {"policy_name": "Test policy"},
    )

    assert job["status"] == "queued"
    assert queued == [(job["id"], str(uploaded_file.resolve()), {"policy_name": "Test policy"})]
    assert ingestion_jobs.get_ingestion_job(job["id"])["file_name"] == "policy.pdf"


def test_worker_persists_progress_and_completion(monkeypatch, tmp_path):
    _use_test_database(monkeypatch, tmp_path)
    uploaded_file = tmp_path / "policy.pdf"
    uploaded_file.write_bytes(b"uploaded")
    monkeypatch.setattr(ingestion_jobs, "_enqueue", lambda *_args: None)
    job = ingestion_jobs.create_ingestion_job(str(uploaded_file), {})

    def fake_ingest(_path, _metadata, progress_callback):
        progress_callback(
            {"pages_processed": 3, "total_pages": 3, "chunks_embedded": 7}
        )

    monkeypatch.setattr(ingestion_jobs, "ingest_policy", fake_ingest)
    ingestion_jobs._run_job(job["id"], str(uploaded_file), {})

    completed = ingestion_jobs.get_ingestion_job(job["id"])
    assert completed["status"] == "completed"
    assert completed["pages_processed"] == 3
    assert completed["chunks_embedded"] == 7
