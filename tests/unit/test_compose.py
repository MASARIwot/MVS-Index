from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_production_compose_has_no_postgres_service() -> None:
    text = (ROOT / "docker-compose.yml").read_text()
    assert "\n  postgres:" not in text
    assert "image: postgres" not in text
    assert "mvs-shared:" in text
    assert "external: true" in text


def test_production_compose_publishes_admin_on_loopback_only() -> None:
    text = (ROOT / "docker-compose.yml").read_text()
    assert "127.0.0.1:8080:8081" in text
    assert '"80:8080"' in text
    assert "mem_limit: 64m" in text
    assert "mem_limit: 256m" in text
    assert "mem_limit: 512m" in text


def test_local_overlay_is_the_only_place_that_adds_postgres() -> None:
    text = (ROOT / "docker-compose.local.yml").read_text()
    assert "image: postgres:16" in text
