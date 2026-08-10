from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "ops" / "nginx" / "oddsq.conf"


def test_nginx_retires_story_pages():
    text = CONFIG.read_text(encoding="utf-8")
    assert "location ^~ /stories/ { return 410; }" in text
    assert "out/current/stories" not in text


def test_nginx_contract_has_all_official_windows_and_legacy_redirect():
    text = CONFIG.read_text(encoding="utf-8")
    for window in ("1h", "6h", "24h", "7d", "30d"):
        assert f"location = /{window}" in text
    assert "location = /8h { return 301 /6h; }" in text


def test_production_nginx_contract_does_not_expose_preview_port():
    text = CONFIG.read_text(encoding="utf-8")
    assert "listen 8080" not in text
    assert "out/candidates/" not in text
