"""Safety checks for the documented environment template."""

from pathlib import Path

from searchlight.search.providers import PROVIDER_ENDPOINT_ENV, PROVIDER_ENV


def test_env_example_documents_all_provider_variables_without_real_secrets():
    template = (Path(__file__).parents[1] / ".env.example").read_text(encoding="utf-8")
    for variable in (*PROVIDER_ENV.values(), *PROVIDER_ENDPOINT_ENV.values()):
        assert f"{variable}=" in template
    assert "GOOGLE_CSE_API_KEY=" in template
    assert "GOOGLE_CSE_CX=" in template
    assert "SEARXNG_URL=" in template
    assert "SEARCHLIGHT_LICENSED_PROVIDERS=" in template
    assert "sk-" not in template
    assert "pplx-" not in template
