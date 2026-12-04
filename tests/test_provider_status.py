import json

import pytest

from searchlight import server


@pytest.mark.asyncio
async def test_licensed_provider_status_is_sanitized(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.setenv("SEARCHLIGHT_LICENSED_PROVIDERS", "tavily,exa")
    payload = json.loads(await server.licensed_provider_status())
    assert payload["allowlist"] == ["exa", "tavily"]
    tavily = next(item for item in payload["providers"] if item["provider"] == "tavily")
    assert tavily["configured"] is True
    assert tavily["enabled_for_auto"] is True
    assert "test-key" not in json.dumps(payload)


@pytest.mark.asyncio
async def test_licensed_provider_status_does_not_enable_unconfigured_provider(monkeypatch):
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    monkeypatch.setenv("SEARCHLIGHT_LICENSED_PROVIDERS", "exa")
    payload = json.loads(await server.licensed_provider_status())
    exa = next(item for item in payload["providers"] if item["provider"] == "exa")
    assert exa["configured"] is False
    assert exa["enabled_for_auto"] is False
