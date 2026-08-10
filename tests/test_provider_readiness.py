import json
from pathlib import Path

from scripts.provider_readiness import provider_preflight_required, run_readiness


def test_preflight_is_required_after_provider_failure():
    assert provider_preflight_required({
        "status": "failed",
        "failure_reason": "editorial_provider_produced_no_accepted_copy",
    })


def test_preflight_is_not_required_after_publication():
    assert not provider_preflight_required({
        "status": "published",
        "failure_reason": None,
    })


def test_readiness_passes_exact_response(tmp_path: Path, monkeypatch):
    latest = tmp_path / "cycle.json"
    output = tmp_path / "readiness.json"
    latest.write_text(json.dumps({
        "status": "failed",
        "failure_reason": "editorial_provider_produced_no_accepted_copy",
    }), encoding="utf-8")
    monkeypatch.setenv("PMN_HERMES_PROVIDER", "kimi-for-coding")
    monkeypatch.setenv("PMN_HERMES_MODEL", "k3")

    def factory(_config, *, provider_override, model_override, timeout_override):
        assert provider_override == "kimi-for-coding"
        assert model_override == "k3"
        assert timeout_override == 300
        return lambda _prompt: "READY"

    assert run_readiness(
        latest_cycle=latest,
        output=output,
        client_factory=factory,
    ) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "passed"


def test_readiness_uses_configured_fallback_after_primary_failure(tmp_path: Path, monkeypatch):
    latest = tmp_path / "cycle.json"
    output = tmp_path / "readiness.json"
    latest.write_text(json.dumps({
        "status": "failed",
        "failure_reason": "editorial_provider_produced_no_accepted_copy",
    }), encoding="utf-8")
    monkeypatch.setenv("PMN_HERMES_PROVIDER", "gemini")
    monkeypatch.setenv("PMN_HERMES_MODEL", "primary")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_PROVIDER", "gemini")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_MODEL", "fallback")

    def factory(_config, *, model_override, **_kwargs):
        if model_override == "primary":
            return lambda _prompt: (_ for _ in ()).throw(TimeoutError("timed out"))
        return lambda _prompt: "READY"

    assert run_readiness(latest_cycle=latest, output=output, client_factory=factory) == 0
    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["model"] == "fallback"
    assert record["fallback_used"] is True


def test_readiness_accepts_hermes_session_banner(tmp_path: Path):
    latest = tmp_path / "cycle.json"
    output = tmp_path / "readiness.json"
    latest.write_text(json.dumps({
        "status": "failed",
        "failure_reason": "editorial_provider_produced_no_accepted_copy",
    }), encoding="utf-8")

    assert run_readiness(
        latest_cycle=latest,
        output=output,
        client_factory=lambda *_args, **_kwargs: (
            lambda _prompt: "session_id: safe-session-id\nREADY"
        ),
    ) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "passed"


def test_readiness_fails_closed_without_client(tmp_path: Path):
    latest = tmp_path / "cycle.json"
    output = tmp_path / "readiness.json"
    latest.write_text(json.dumps({
        "status": "failed",
        "failure_reason": "editorial_provider_produced_no_accepted_copy",
    }), encoding="utf-8")

    assert run_readiness(
        latest_cycle=latest,
        output=output,
        client_factory=lambda *_args, **_kwargs: None,
    ) == 78
    assert json.loads(output.read_text(encoding="utf-8"))["failure_kind"] == "provider_unavailable"
