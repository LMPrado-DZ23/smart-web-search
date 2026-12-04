"""Locked benchmark dataset for the V6 benchmark (F2).

The dataset is immutable in intent: any query change must update
``dataset.lock.json`` (sha256 + counts) in the same commit. Validation fails
closed so a drifted dataset cannot silently change a published benchmark.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

CATEGORY_QUOTAS: dict[str, int] = {
    "doc_lookup": 40,
    "web_general": 30,
    "pt_br": 25,
    "science": 20,
    "news": 15,
    "documents": 10,
    "resilience": 10,
}
SPLITS = ("tuning", "holdout")
LOCK_NAME = "dataset.lock.json"
LOCK_SCHEMA = "searchlight-dataset-lock/1"


class DatasetError(ValueError):
    """Raised when the dataset or its lock is invalid or out of sync."""


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_queries(data: object, *, quotas: dict[str, int] | None = None) -> dict:
    """Validate dataset entries and category quotas; return counts."""
    quotas = CATEGORY_QUOTAS if quotas is None else quotas
    if not isinstance(data, list) or not data:
        raise DatasetError("dataset must be a non-empty list")
    seen: set[str] = set()
    counts = {category: 0 for category in quotas}
    splits = {split: 0 for split in SPLITS}
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise DatasetError(f"entry {index} is not an object")
        for field in ("id", "category", "language", "query", "split"):
            value = item.get(field)
            if not isinstance(value, str) or not value.strip():
                raise DatasetError(f"entry {index} missing string field {field}")
        domains = item.get("relevant_domains")
        if (
            not isinstance(domains, list)
            or not domains
            or not all(isinstance(domain, str) and domain for domain in domains)
        ):
            raise DatasetError(f"{item['id']} needs a non-empty relevant_domains list")
        if item["id"] in seen:
            raise DatasetError(f"duplicate id {item['id']}")
        seen.add(item["id"])
        if item["category"] not in quotas:
            raise DatasetError(f"{item['id']} unknown category {item['category']}")
        counts[item["category"]] += 1
        if item["split"] not in SPLITS:
            raise DatasetError(f"{item['id']} invalid split {item['split']}")
        splits[item["split"]] += 1
    for category, expected in quotas.items():
        if counts[category] != expected:
            raise DatasetError(
                f"category {category} has {counts[category]} entries, expected {expected}"
            )
    return {"total": len(data), "categories": counts, "splits": splits}


def build_lock(
    path: Path,
    *,
    version: str,
    created: str,
    curator: str,
    provenance: str,
    relevance_status: str,
    license_name: str,
    quotas: dict[str, int] | None = None,
) -> dict:
    """Build a lock document for a dataset file (does not write it)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    stats = validate_queries(data, quotas=quotas)
    return {
        "schema": LOCK_SCHEMA,
        "version": version,
        "created": created,
        "curator": curator,
        "provenance": provenance,
        "relevance_status": relevance_status,
        "license": license_name,
        "dataset": f"{path.parent.name}/queries.json",
        "sha256": file_sha256(path),
        "total": stats["total"],
        "categories": stats["categories"],
        "splits": stats["splits"],
        "immutability": "any dataset change must update this lock in the same commit",
    }


def verify_lock(
    path: Path,
    lock_path: Path | None = None,
    *,
    quotas: dict[str, int] | None = None,
) -> dict:
    """Fail closed unless dataset bytes and counts match the lock."""
    lock_file = lock_path or path.parent / LOCK_NAME
    if not lock_file.exists():
        raise DatasetError(f"missing lock file {lock_file}")
    lock = json.loads(lock_file.read_text(encoding="utf-8"))
    if lock.get("schema") != LOCK_SCHEMA:
        raise DatasetError("unsupported lock schema")
    if lock.get("sha256") != file_sha256(path):
        raise DatasetError("dataset hash does not match lock")
    stats = validate_queries(json.loads(path.read_text(encoding="utf-8")), quotas=quotas)
    for field in ("total", "categories", "splits"):
        if lock.get(field) != stats[field]:
            raise DatasetError(f"lock {field} does not match dataset")
    return lock


def load_locked_queries(path: Path) -> tuple[list[dict], dict]:
    """Load a dataset, verifying its lock when one exists beside it."""
    data = json.loads(path.read_text(encoding="utf-8"))
    lock_file = path.parent / LOCK_NAME
    if lock_file.exists():
        lock = verify_lock(path, lock_file)
        return data, lock
    return data, {}
