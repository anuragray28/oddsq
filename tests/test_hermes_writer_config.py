from subprocess import CompletedProcess
from unittest.mock import patch

from pmn.reporter.hermes_engine import build_hermes_cli_client, build_writer


def test_build_writer_suppresses_duplicate_primary_and_fallback(monkeypatch):
    monkeypatch.setenv("PMN_HERMES_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_PROVIDER", "openai-codex")
    monkeypatch.setenv("PMN_HERMES_MODEL", "gpt-5.6-luna")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_PROVIDER", "OPENAI-CODEX")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_MODEL", "GPT-5.6-LUNA")

    with patch("pmn.reporter.hermes_engine.build_hermes_cli_client", return_value=lambda _: "{}") as factory:
        writer = build_writer()

    assert [(item.provider, item.model) for item in writer.providers] == [
        ("openai-codex", "gpt-5.6-luna")
    ]
    assert factory.call_count == 1


def test_build_writer_keeps_distinct_fallback(monkeypatch):
    monkeypatch.setenv("PMN_HERMES_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_PROVIDER", "kimi-coding")
    monkeypatch.setenv("PMN_HERMES_MODEL", "kimi-k2.7-code")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_PROVIDER", "openai-codex")
    monkeypatch.setenv("PMN_HERMES_FALLBACK_MODEL", "gpt-5.6-luna")

    with patch("pmn.reporter.hermes_engine.build_hermes_cli_client", return_value=lambda _: "{}") as factory:
        writer = build_writer()

    assert [(item.provider, item.model) for item in writer.providers] == [
        ("kimi-coding", "kimi-k2.7-code"),
        ("openai-codex", "gpt-5.6-luna"),
    ]
    assert factory.call_count == 2


def test_cli_client_uses_tool_free_isolated_editorial_posture(monkeypatch):
    monkeypatch.setenv("PMN_HERMES_ENABLED", "1")
    # Exercise the plain subprocess.run command-construction path (the pty
    # runner bypasses subprocess.run via pty.spawn, so disable it here).
    monkeypatch.setenv("PMN_HERMES_PTY", "0")
    monkeypatch.delenv("PMN_HERMES_TOOLSETS", raising=False)
    monkeypatch.delenv("PMN_HERMES_IGNORE_RULES", raising=False)
    completed = CompletedProcess(
        args=[],
        returncode=0,
        stdout='Warning: Unknown toolsets: __oddsq_no_tools__\n{"stories": []}\n',
        stderr="",
    )

    with patch("pmn.reporter.hermes_engine.subprocess.run", return_value=completed) as run:
        client = build_hermes_cli_client({
            "hermes_enabled": True,
            "hermes_command": "hermes",
        })
        assert client is not None
        response = client('{"task":"test"}')

    command = run.call_args.args[0]
    assert command[:3] == ["hermes", "chat", "-Q"]
    assert command[command.index("-t") + 1] == "__oddsq_no_tools__"
    assert "--ignore-rules" in command
    assert command[command.index("--max-turns") + 1] == "1"
    assert response == '{"stories": []}'


def test_cli_client_pty_runner_returns_clean_stdout(monkeypatch):
    # The pty path (default) must surface clean JSON stdout just like the
    # subprocess.run path, so a large batch prompt works under no-tty systemd.
    monkeypatch.setenv("PMN_HERMES_ENABLED", "1")
    monkeypatch.setenv("PMN_HERMES_PTY", "1")
    monkeypatch.delenv("PMN_HERMES_TOOLSETS", raising=False)
    monkeypatch.delenv("PMN_HERMES_IGNORE_RULES", raising=False)

    import pmn.reporter.hermes_engine as engine

    def fake_run(command, prompt, timeout_seconds):
        return CompletedProcess(
            args=command,
            returncode=0,
            stdout='Warning: Unknown toolsets: __oddsq_no_tools__\n{"stories": []}\n',
            stderr="",
        )

    monkeypatch.setattr(engine, "_run_hermes_subprocess", fake_run)
    client = build_hermes_cli_client({"hermes_enabled": True, "hermes_command": "hermes"})
    assert client is not None
    assert client('{"task":"test"}') == '{"stories": []}'
