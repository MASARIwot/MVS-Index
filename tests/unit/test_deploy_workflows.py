from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PUBLISH = (ROOT / ".github/workflows/docker-publish.yml").read_text()
DEPLOY = (ROOT / ".github/workflows/deploy-ovh.yml").read_text()
DEPLOY_DOC = (ROOT / "docs/deploy.md").read_text()

SSH_SECRET_NAMES = (
    "OVH_SSH_HOST",
    "OVH_SSH_USER",
    "OVH_SSH_KEY",
    "OVH_SSH_KNOWN_HOSTS",
)


def test_publish_workflow_builds_api_and_nginx_on_main() -> None:
    assert "branches: [main]" in PUBLISH
    assert "ghcr.io/masariwot/mvs-index-api" in PUBLISH
    assert "ghcr.io/masariwot/mvs-index-nginx" in PUBLISH
    assert "Dockerfile.nginx" in PUBLISH
    assert "pytest -q" in PUBLISH


def test_deploy_workflow_requires_manual_confirm_and_ssh_secret_names() -> None:
    assert "confirm_target" in DEPLOY
    assert 'Type "ovh-test" to confirm' in DEPLOY
    for name in SSH_SECRET_NAMES:
        assert name in DEPLOY
        assert name in DEPLOY_DOC
    assert "secrets.OVH_SSH_HOST" in DEPLOY
    assert "secrets.OVH_SSH_USER" in DEPLOY
    assert "secrets.OVH_SSH_KEY" in DEPLOY
    assert "secrets.OVH_SSH_KNOWN_HOSTS" in DEPLOY


def test_deploy_recreates_only_mvs_index_services() -> None:
    assert "docker compose up -d --no-build --force-recreate api worker nginx" in DEPLOY
    assert "test -f .env" in DEPLOY
    assert "Do not echo secrets" in DEPLOY
    assert "docker network connect" not in DEPLOY
    assert "Do not reconnect" in DEPLOY
    assert "docker compose up -d --no-build --force-recreate --no-deps yuko" not in DEPLOY
    assert "/home/ubuntu/anime_bot" not in DEPLOY
    assert "scp" in DEPLOY
    assert ".env" in DEPLOY
    # Compose sync copies only docker-compose.yml, never .env.
    assert "docker-compose.yml \\" in DEPLOY
    assert "${DEPLOY_PATH}/.env" not in DEPLOY


def test_deploy_docs_name_secrets_without_storing_values() -> None:
    assert "They cannot be read from the `anime_bot` repository" in DEPLOY_DOC
    assert "127.0.0.1:8080" in DEPLOY_DOC
    assert "port 80" in DEPLOY_DOC
    for name in SSH_SECRET_NAMES:
        assert f"`{name}`" in DEPLOY_DOC
