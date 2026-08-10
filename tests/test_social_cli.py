"""Operational tests for the standalone Telegram dispatcher command."""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

from pmn.social import cli


def test_send_due_defers_cleanly_when_the_production_writer_owns_sqlite(monkeypatch, capsys) -> None:
    def locked_connect(_: str):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(cli, "connect", locked_connect)
    args = SimpleNamespace(db="pmn-live.db", gap=300, token="", chat_id="", dry_run=False)

    assert cli.cmd_send_due(args) == 0
    assert "dispatcher will retry next interval" in capsys.readouterr().out
