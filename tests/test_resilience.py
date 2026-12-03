import asyncio

from searchlight.search.resilience import CircuitBreaker, RequestPacer


def test_circuit_opens_after_threshold(monkeypatch):
    clock = iter([100.0, 100.0, 100.0, 100.0])
    monkeypatch.setattr("searchlight.search.resilience.time.monotonic", lambda: next(clock))
    circuit = CircuitBreaker(failure_threshold=2, recovery_seconds=60)
    circuit.record_failure()
    assert circuit.is_open is False
    circuit.record_failure()
    assert circuit.is_open is True


def test_circuit_recovers_after_window(monkeypatch):
    now = {"value": 100.0}
    monkeypatch.setattr("searchlight.search.resilience.time.monotonic", lambda: now["value"])
    circuit = CircuitBreaker(failure_threshold=1, recovery_seconds=10)
    circuit.record_failure()
    assert circuit.is_open is True
    now["value"] = 111.0
    assert circuit.is_open is False


def test_request_pacer_does_not_sleep_when_idle():
    asyncio.run(RequestPacer(min_interval_seconds=0).wait())
