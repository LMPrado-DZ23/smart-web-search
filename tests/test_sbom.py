"""Tests for the deterministic distribution SBOM generator."""

from scripts.generate_sbom import build_bom


class _Distribution:
    def __init__(self, name, version, license_name=""):
        self.name = name
        self.version = version
        self.metadata = {"Name": name, "License": license_name}


def test_sbom_is_cyclonedx_and_deterministic():
    distributions = [
        _Distribution("Demo_B", "2.0"),
        _Distribution("Demo_A", "1.0", "MIT"),
    ]
    first = build_bom(distributions)
    second = build_bom(list(reversed(distributions)))

    assert first == second
    assert first["bomFormat"] == "CycloneDX"
    assert first["specVersion"] == "1.5"
    assert [item["name"] for item in first["components"]] == ["Demo_A", "Demo_B"]
    assert first["components"][0]["purl"] == "pkg:pypi/demo-a@1.0"
    assert first["components"][0]["licenses"] == [{"license": {"name": "MIT"}}]
