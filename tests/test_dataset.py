"""Tests for the locked V6 benchmark dataset (F2)."""

import json
from pathlib import Path

import pytest

from benchmarks.benchmark_dataset import (
    CATEGORY_QUOTAS,
    LOCK_NAME,
    DatasetError,
    build_lock,
    load_locked_queries,
    validate_queries,
    verify_lock,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET = REPO_ROOT / "benchmarks" / "datasets" / "v6" / "queries.json"


def _entry(**overrides):
    base = {
        "id": "q1",
        "category": "doc_lookup",
        "language": "en",
        "query": "python asyncio docs",
        "relevant_domains": ["docs.python.org"],
        "split": "tuning",
    }
    base.update(overrides)
    return base


def _write_dataset(tmp_path: Path, entries: list[dict]) -> Path:
    path = tmp_path / "queries.json"
    path.write_text(json.dumps(entries), encoding="utf-8")
    return path


def _lock(tmp_path: Path, path: Path, quotas: dict[str, int]) -> Path:
    lock = build_lock(
        path,
        version="test",
        created="2026-12-04",
        curator="test",
        provenance="test",
        relevance_status="provisional",
        license_name="test",
        quotas=quotas,
    )
    lock_path = tmp_path / LOCK_NAME
    lock_path.write_text(json.dumps(lock), encoding="utf-8")
    return lock_path


class TestShippedDataset:
    def test_lock_verifies(self):
        lock = verify_lock(DATASET)
        assert lock["total"] == 150
        assert lock["splits"] == {"tuning": 90, "holdout": 60}
        assert lock["relevance_status"] == "provisional"

    def test_category_quotas_match_the_goal(self):
        data, _lock = load_locked_queries(DATASET)
        counts: dict[str, int] = {}
        for item in data:
            counts[item["category"]] = counts.get(item["category"], 0) + 1
        assert counts == CATEGORY_QUOTAS

    def test_ids_unique_and_queries_non_empty(self):
        data, _lock = load_locked_queries(DATASET)
        ids = [item["id"] for item in data]
        assert len(ids) == len(set(ids))
        assert all(item["query"].strip() for item in data)
        assert all(item["relevant_domains"] for item in data)


class TestValidationFailsClosed:
    def test_duplicate_id_rejected(self):
        with pytest.raises(DatasetError, match="duplicate id"):
            validate_queries([_entry(), _entry()], quotas={"doc_lookup": 2})

    def test_missing_domains_rejected(self):
        with pytest.raises(DatasetError, match="relevant_domains"):
            validate_queries([_entry(relevant_domains=[])], quotas={"doc_lookup": 1})

    def test_bad_split_rejected(self):
        with pytest.raises(DatasetError, match="invalid split"):
            validate_queries([_entry(split="train")], quotas={"doc_lookup": 1})

    def test_quota_mismatch_rejected(self):
        with pytest.raises(DatasetError, match="expected 2"):
            validate_queries([_entry()], quotas={"doc_lookup": 2})

    def test_lock_detects_a_dataset_change(self, tmp_path):
        quotas = {"doc_lookup": 2}
        path = _write_dataset(tmp_path, [_entry(), _entry(id="q2")])
        lock_path = _lock(tmp_path, path, quotas)
        assert verify_lock(path, lock_path, quotas=quotas)["total"] == 2

        path.write_text(json.dumps([_entry(query="changed"), _entry(id="q2")]), encoding="utf-8")
        with pytest.raises(DatasetError, match="hash"):
            verify_lock(path, lock_path, quotas=quotas)

    def test_missing_lock_is_an_error(self, tmp_path):
        path = _write_dataset(tmp_path, [_entry()])
        with pytest.raises(DatasetError, match="missing lock"):
            verify_lock(path)

    def test_dataset_without_lock_loads_for_legacy_paths(self, tmp_path):
        path = _write_dataset(tmp_path, [_entry()])
        data, lock = load_locked_queries(path)
        assert len(data) == 1
        assert lock == {}


class TestHarnessIntegration:
    def test_harness_loads_the_locked_dataset(self):
        from benchmarks.benchmark_compare import load_queries

        queries = load_queries(DATASET)
        assert len(queries) == 150
        assert queries[0].id == "q001"
        assert queries[-1].id == "q150"

    def test_harness_fails_closed_when_locked_dataset_changes(self, tmp_path):
        from benchmarks.benchmark_compare import load_queries

        entries = [
            _entry(
                id=f"{category}-{index}",
                category=category,
                query=f"{category} query {index}",
            )
            for category, count in CATEGORY_QUOTAS.items()
            for index in range(count)
        ]
        path = _write_dataset(tmp_path, entries)
        _lock(tmp_path, path, CATEGORY_QUOTAS)
        assert len(load_queries(path)) == 150

        entries[0]["query"] = "changed"
        path.write_text(json.dumps(entries), encoding="utf-8")
        with pytest.raises(DatasetError, match="hash"):
            load_queries(path)
