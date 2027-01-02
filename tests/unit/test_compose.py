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


def test_production_compose_names_published_images() -> None:
    text = (ROOT / "docker-compose.yml").read_text()
    assert "image: ghcr.io/masariwot/mvs-index-api:latest" in text
    assert text.count("image: ghcr.io/masariwot/mvs-index-api:latest") == 2
    assert "image: ghcr.io/masariwot/mvs-index-nginx:latest" in text
    assert "build: ." in text
    assert "dockerfile: Dockerfile.nginx" in text
    assert "mvs_posters:/var/lib/mvs-index/posters" in text
    assert "POSTER_DIR: /var/lib/mvs-index/posters" in text


def test_https_is_production_only() -> None:
    text = (ROOT / "docker-compose.yml").read_text()
    local = (ROOT / "docker-compose.local.yml").read_text()
    assert '"443:8443"' in text
    assert "-d melvoice.com -d www.melvoice.com" in text
    assert 'profiles: ["disabled"]' in local
    assert "443" not in local
