"""Hermetic access-control detector tests; no network and no solver."""

import json
from pathlib import Path

import pytest

from searchlight.access.config import AccessBudget, AccessConfig, build_access_config
from searchlight.access.detector import detect
from searchlight.access.metrics import AccessMetrics
from searchlight.access.verdict import AccessBlockedError, AccessKind

CORPUS = json.loads(
    (Path(__file__).parent / "fixtures" / "access" / "cases.json").read_text(encoding="utf-8")
)


@pytest.mark.parametrize("case", CORPUS["positive"])
def test_corpus_positive_cases(case):
    verdict = detect(case["html"], case["status"], "https://example.test")
    assert verdict.blocked is True
    assert verdict.kind.value == case["kind"]


@pytest.mark.parametrize("case", CORPUS["negative"])
def test_corpus_negative_articles_are_not_blocked(case):
    html = case["html"] + (" Valid article body." * 1000)
    verdict = detect(html, case["status"], "https://example.test/article")
    assert verdict.blocked is False
    assert verdict.kind is AccessKind.NONE


def test_turnstile_challenge_is_blocked():
    verdict = detect('<div class="cf-turnstile" data-sitekey="test"></div>', 403, "https://example.test")
    assert verdict.blocked is True
    assert verdict.kind is AccessKind.TURNSTILE
    assert verdict.challenge is True


def test_valid_article_mentioning_captcha_is_not_blocked():
    html = "<article>Captcha is a general security concept discussed in this article. " + "x" * 20000 + "</article>"
    verdict = detect(html, 200, "https://example.test/article")
    assert verdict.blocked is False
    assert verdict.kind is AccessKind.NONE


def test_paywall_is_terminal():
    verdict = detect("Subscribe to continue reading this article.", 200, "https://example.test")
    assert verdict.blocked is True
    assert verdict.kind is AccessKind.PAYWALL
    assert verdict.terminal is True


def test_rate_limit_is_typed():
    verdict = detect("Too many requests", 429, "https://example.test")
    assert verdict.blocked is True
    assert verdict.kind is AccessKind.RATE_LIMIT


def test_widget_in_a_valid_long_page_is_not_blocked_alone():
    html = '<div class="g-recaptcha"></div>' + ("<p>Valid article content.</p>" * 1000)
    verdict = detect(html, 200, "https://example.test")
    assert verdict.blocked is False


def test_config_and_budget_are_safe_defaults():
    config = build_access_config({})
    assert config.mode == "auto"
    assert config.proxies == ()
    budget = AccessBudget(1)
    assert budget.remaining <= 1
    assert budget.timeout_for(10) <= 1


def test_metrics_separate_attempts_and_blocked_counts():
    metrics = AccessMetrics()
    blocked = detect("Too many requests", 429, "https://example.test")
    allowed = detect("valid article", 200, "https://example.test")
    metrics.record(blocked)
    metrics.record(allowed)
    snapshot = metrics.snapshot()
    assert snapshot["attempts_by_kind"] == {"none": 1, "rate_limit": 1}
    assert snapshot["blocked_by_kind"]["rate_limit"] == 1
    assert snapshot["blocked_by_kind"]["none"] == 0


def test_invalid_mode_is_rejected():
    try:
        build_access_config({"mode": "solver"})
    except ValueError as exc:
        assert "Unsupported access mode" in str(exc)
    else:
        raise AssertionError("invalid mode was accepted")


def test_strict_error_keeps_typed_verdict():
    verdict = detect('<div class="cf-turnstile"></div>', 403, "https://example.test")
    error = AccessBlockedError("https://example.test", verdict, "T0")
    assert error.verdict.kind is AccessKind.TURNSTILE
    assert error.tier == "T0"


@pytest.mark.asyncio
async def test_fetch_strict_raises_but_auto_returns_partial(monkeypatch):
    from searchlight.reader import fetcher

    verdict = detect('<div class="cf-turnstile"></div>', 403, "https://example.test")

    async def fake_fetch_once(*_args, **_kwargs):
        return fetcher.FetchedPage(
            url="https://example.test",
            status_code=403,
            content_type="text/html",
            html='<div class="cf-turnstile"></div>',
            access=verdict,
            blocked=True,
            access_reason="challenge",
        )

    monkeypatch.setattr(fetcher, "resolve_host_addresses", lambda *_args: ("93.184.216.34",))
    monkeypatch.setattr(fetcher, "_fetch_once", fake_fetch_once)
    with pytest.raises(AccessBlockedError):
        await fetcher.fetch_page(
            "https://example.test",
            access=build_access_config({"mode": "strict"}),
        )
    page = await fetcher.fetch_page(
        "https://example.test",
        access=build_access_config({"mode": "auto"}),
    )
    assert page.blocked is True
    assert page.access is verdict


@pytest.mark.asyncio
async def test_fetch_stops_before_network_when_budget_expired():
    from searchlight.reader import fetcher

    with pytest.raises(TimeoutError, match="budget exhausted"):
        await fetcher.fetch_page(
            "https://example.test",
            access=AccessConfig(budget_seconds=0),
        )


@pytest.mark.asyncio
async def test_fetch_cancels_slow_validation_at_budget(monkeypatch):
    import asyncio

    from searchlight.reader import fetcher

    cancelled = False

    async def slow_validation(*_args, **_kwargs):
        nonlocal cancelled
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            cancelled = True
            raise

    monkeypatch.setattr(fetcher, "_validate_target", slow_validation)
    with pytest.raises(asyncio.TimeoutError):
        await fetcher.fetch_page(
            "https://example.test",
            timeout=1,
            access=AccessConfig(budget_seconds=0.01),
        )
    assert cancelled is True
