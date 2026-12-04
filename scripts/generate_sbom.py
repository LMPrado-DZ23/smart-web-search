"""Generate a deterministic CycloneDX SBOM for the current Python environment."""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from collections.abc import Iterable
from importlib import metadata
from pathlib import Path


def _component(distribution) -> dict:
    name = distribution.metadata.get("Name", distribution.name)
    version = distribution.version
    normalized = name.lower().replace("_", "-")
    component = {
        "type": "library",
        "bom-ref": f"pkg:pypi/{normalized}@{version}",
        "name": name,
        "version": version,
        "purl": f"pkg:pypi/{normalized}@{version}",
    }
    license_name = distribution.metadata.get("License")
    if license_name:
        component["licenses"] = [{"license": {"name": license_name}}]
    return component


def build_bom(distributions: Iterable) -> dict:
    """Build a stable CycloneDX 1.5 document from installed distributions."""
    components = sorted(
        (_component(distribution) for distribution in distributions),
        key=lambda item: (item["name"].lower(), item["version"]),
    )
    fingerprint = hashlib.sha256(
        json.dumps(components, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"https://searchlight.local/sbom/{fingerprint}")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {
            "tools": [{"vendor": "Searchlight", "name": "generate_sbom.py", "version": "1"}],
        },
        "components": components,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    bom = build_bom(metadata.distributions())
    args.output.write_text(json.dumps(bom, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(bom['components'])} components to {args.output}")


if __name__ == "__main__":
    main()
