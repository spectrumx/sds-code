"""Template render smoke tests (no writes under federation/)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

FEDERATION_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = FEDERATION_ROOT / "templates" / "federation.toml.tmpl"
_ENVSUBST_PATTERN = re.compile(r"\$\{([^}]+)\}")


def envsubst_template(text: str, env: dict[str, str]) -> str:
    """Mirror GNU envsubst for ${VAR} placeholders used in federation templates."""

    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        return env.get(key, os.environ.get(key, ""))

    return _ENVSUBST_PATTERN.sub(replace, text)


# A flagship-style site (crc) whose only static peer is itself.
_CRC_TEMPLATE_ENV = {
    "SDS_SITE_NAME": "crc",
    "SDS_SITE_FQDN": "sds.crc.nd.edu",
    "SDS_SITE_DISPLAY_NAME": "CRC",
    "FEDERATION_SYNC_SERVICE_URL": "https://sds.crc.nd.edu/sync",
    "FEDERATION_PEER_NAME": "crc",
    "FEDERATION_PEER_FQDN": "sds.crc.nd.edu",
    "FEDERATION_PEER_DISPLAY_NAME": "CRC",
    "FEDERATION_PEER_GATEWAY_API_BASE": "https://sds.crc.nd.edu/api/v1",
    "FEDERATION_PEER_SYNC_SERVICE_URL": "https://sds.crc.nd.edu/sync/",
}


def _render_toml_template(**overrides: str) -> str:
    """federation.toml template rendered with the crc values plus ``overrides``."""
    env = {**_CRC_TEMPLATE_ENV, **overrides}
    return envsubst_template(TEMPLATE.read_text(encoding="utf-8"), env)


@pytest.mark.regression
def test_federation_toml_template_omits_ca_without_peer_ca() -> None:
    rendered = _render_toml_template()
    assert 'name = "crc"' in rendered
    assert "ca_cert_path" not in rendered


@pytest.mark.regression
def test_federation_toml_template_local_peer_uses_docker_dns() -> None:
    rendered = _render_toml_template(
        SDS_SITE_FQDN="sds.localhost",
        SDS_SITE_DISPLAY_NAME="Local CRC",
        FEDERATION_SYNC_SERVICE_URL="http://sds-federation-local-sync:8000/sync",
        FEDERATION_PEER_NAME="peer",
        FEDERATION_PEER_FQDN="peer.local",
        FEDERATION_PEER_DISPLAY_NAME="Local Peer",
        FEDERATION_PEER_GATEWAY_API_BASE="http://sds-gateway-local-app:8000/api/v1",
        FEDERATION_PEER_SYNC_SERVICE_URL="http://sds-federation-peer-sync:8000/sync",
    )
    assert 'sync_service_url = "http://sds-federation-local-sync:8000/sync"' in rendered
    assert "sds-federation-peer-sync:8000/sync" in rendered


@pytest.mark.regression
def test_federation_toml_template_includes_registry_consumer() -> None:
    rendered = _render_toml_template(
        SDS_SITE_NAME="fed1",
        SDS_SITE_FQDN="fed1.example.edu",
        SDS_SITE_DISPLAY_NAME="Fed1",
        FEDERATION_SYNC_SERVICE_URL="https://fed1.example.edu/sync",
        FEDERATION_REGISTRY_PUBLISH_TOML="",
        FEDERATION_REGISTRY_CONSUMER_TOML=(
            '[registry]\nurl = "https://sds.crc.nd.edu/.well-known/sds-registry"\n'
            'public_key_path = "/etc/sds/certs/sds-registry.pub.pem"\n'
            "refresh_secs = 900\nrequired = false\n"
        ),
    )
    assert "[registry]" in rendered
    assert "sds.crc.nd.edu/.well-known/sds-registry" in rendered
    assert "[registry.publish]" not in rendered


@pytest.mark.regression
def test_federation_toml_template_flagship_omits_consumer_when_publishing() -> None:
    rendered = _render_toml_template(
        FEDERATION_REGISTRY_PUBLISH_TOML=(
            "[registry.publish]\nenabled = true\n"
            'signing_key_path = "/etc/sds/secrets/registry/sign.pem"\n'
        ),
        FEDERATION_REGISTRY_CONSUMER_TOML="",
    )
    assert "[registry.publish]" in rendered
    assert "enabled = true" in rendered
    assert "[registry]\nurl" not in rendered.replace("[registry.publish]", "")


def _render_site(tmp_path: Path, **extra: str) -> subprocess.CompletedProcess[str]:
    """Run the real render-site-config.sh against a throwaway federation/ copy."""
    root = tmp_path / "federation"
    if not root.exists():
        shutil.copytree(FEDERATION_ROOT / "scripts", root / "scripts")
        shutil.copytree(FEDERATION_ROOT / "templates", root / "templates")
        shutil.copy(FEDERATION_ROOT / "compose.production.yaml", root)
        django_env = tmp_path / "gateway" / ".envs" / "production" / "django.env"
        django_env.parent.mkdir(parents=True)
        django_env.write_text("", encoding="utf-8")
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("FEDERATION_", "SDS_"))
    }
    env.update(
        {
            "FEDERATION_ROOT": str(root),
            "SDS_ENV": "production",
            "SDS_SITE_NAME": "fed1",
            "SDS_SITE_FQDN": "fed1.example.edu",
            "RENDER_TRAEFIK_SYNC": "0",
            "FEDERATION_REGISTRY_SKIP_PUBKEY_FETCH": "1",
            **extra,
        }
    )
    return subprocess.run(  # noqa: S603
        ["/bin/bash", str(root / "scripts" / "bin" / "render-site-config.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.regression
def test_render_writes_parseable_registry_consumer_block(tmp_path: Path) -> None:
    result = _render_site(tmp_path, FEDERATION_REGISTRY_REFRESH_SECS="120")
    assert result.returncode == 0, result.stderr
    toml_text = (tmp_path / "federation" / "federation.toml").read_text(
        encoding="utf-8"
    )
    assert "${" not in toml_text
    registry = tomllib.loads(toml_text)["registry"]
    assert registry["url"] == "https://sds.crc.nd.edu/.well-known/sds-registry"
    assert registry["public_key_path"] == "/etc/sds/certs/sds-registry.pub.pem"
    assert registry["refresh_secs"] == 120


@pytest.mark.regression
def test_rerender_keeps_site_env_settings_and_challenge_token(tmp_path: Path) -> None:
    first = _render_site(
        tmp_path,
        FEDERATION_REGISTRY_REFRESH_SECS="120",
        FEDERATION_REGISTRY_PUBKEY_FINGERPRINT="sha256:abc",
    )
    assert first.returncode == 0, first.stderr
    site_env = tmp_path / "federation" / "site.env"
    # What set-registry-challenge.sh --site-env appends.
    with site_env.open("a", encoding="utf-8") as handle:
        handle.write("\nFEDERATION_REGISTRY_CHALLENGE_TOKEN=tok-123\n")

    # Re-render with only the identity set, as onboard / render-config do.
    second = _render_site(tmp_path)
    assert second.returncode == 0, second.stderr

    text = site_env.read_text(encoding="utf-8")
    assert "FEDERATION_REGISTRY_CHALLENGE_TOKEN=tok-123" in text
    assert 'FEDERATION_REGISTRY_PUBKEY_FINGERPRINT="sha256:abc"' in text
    assert 'FEDERATION_REGISTRY_REFRESH_SECS="120"' in text
    toml_text = (tmp_path / "federation" / "federation.toml").read_text(
        encoding="utf-8"
    )
    assert tomllib.loads(toml_text)["registry"]["refresh_secs"] == 120
