"""Registry join CLI helpers (federation-init / federation-join-registry).

Runs the real shell code with no docker, browser or network: only pieces that
are pure, or that write to a temporary env file.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path
from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest

FEDERATION_ROOT = Path(__file__).resolve().parents[1]
LIB = FEDERATION_ROOT / "scripts" / "lib"
BIN = FEDERATION_ROOT / "scripts" / "bin"

TOKEN = "q9Zx-4_hT2kLmN0pQrStUvWxYz0123456789abcdEF"


def _env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("FEDERATION_", "SDS_"))
    }
    env.update({"FEDERATION_ROOT": str(FEDERATION_ROOT), **(extra or {})})
    return env


def _bash(
    snippet: str,
    *,
    extra_env: dict[str, str] | None = None,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    prelude = f"source {shlex.quote(str(LIB / 'common.sh'))}\n"
    prelude += f"source {shlex.quote(str(LIB / 'registry_join.sh'))}\n"
    return subprocess.run(  # noqa: S603
        ["/bin/bash", "-c", prelude + snippet],
        cwd=FEDERATION_ROOT,
        env=_env(extra_env),
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def _script(
    name: str,
    *args: str,
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["/bin/bash", str(BIN / name), *args],
        cwd=FEDERATION_ROOT,
        env=_env(extra_env),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.regression
def test_build_apply_url_prefills_and_encodes_site_identity() -> None:
    result = _bash(
        'build_apply_url "sds.example.edu" "Example U & Co" "example"',
        extra_env={"SDS_ENV_TYPE": "production"},
    )
    assert result.returncode == 0, result.stderr
    url = urlsplit(result.stdout.strip())
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "sds.crc.nd.edu",
        "/users/federation/registry/apply/",
    )
    assert parse_qs(url.query) == {
        "fqdn": ["sds.example.edu"],
        "display_name": ["Example U & Co"],
        "proposed_site_name": ["example"],
    }


@pytest.mark.regression
def test_build_apply_url_local_lab_uses_sds_localhost() -> None:
    result = _bash(
        'build_apply_url "peer.local" "Peer" "peer"',
        extra_env={"SDS_ENV_TYPE": "local"},
    )
    assert result.stdout.startswith(
        "http://sds.localhost/users/federation/registry/apply/?"
    )


@pytest.mark.regression
@pytest.mark.parametrize(
    ("sites", "listed"),
    [
        ([{"fqdn": "sds.example.edu", "status": "active"}], True),
        ([{"fqdn": "SDS.Example.Edu.", "status": "active"}], True),
        ([{"fqdn": "sds.example.edu", "status": "suspended"}], False),
        ([{"fqdn": "other.example.edu", "status": "active"}], False),
        ([], False),
    ],
)
def test_manifest_lists_fqdn(sites: list[dict], listed: bool) -> None:
    result = _bash(
        'manifest_lists_fqdn "sds.example.edu"',
        stdin=json.dumps({"serial": 1, "sites": sites}),
    )
    assert (result.returncode == 0) is listed


@pytest.mark.regression
def test_manifest_lists_fqdn_rejects_non_json() -> None:
    result = _bash('manifest_lists_fqdn "sds.example.edu"', stdin="<html>")
    assert result.returncode != 0


@pytest.mark.regression
def test_wait_until_published_returns_once_site_is_listed(tmp_path: Path) -> None:
    (tmp_path / "sites.json").write_text(
        json.dumps({"sites": [{"fqdn": "sds.example.edu", "status": "active"}]}),
        encoding="utf-8",
    )
    result = _bash(
        f'wait_until_published "file://{tmp_path}" "sds.example.edu"',
        extra_env={"FEDERATION_INIT_WAIT_SECS": "5"},
    )
    assert result.returncode == 0, result.stderr
    assert "is published" in result.stdout


@pytest.mark.regression
def test_wait_until_published_times_out_when_not_listed(tmp_path: Path) -> None:
    (tmp_path / "sites.json").write_text(json.dumps({"sites": []}), encoding="utf-8")
    result = _bash(
        f'wait_until_published "file://{tmp_path}" "sds.example.edu"',
        extra_env={
            "FEDERATION_INIT_WAIT_SECS": "1",
            "FEDERATION_INIT_WAIT_POLL_SECS": "1",
        },
    )
    assert result.returncode != 0
    assert "not published" in result.stderr


@pytest.mark.regression
def test_ask_noninteractive_takes_default_without_reading_stdin() -> None:
    result = _bash(
        'ask SITE "Site" "default-site"; printf "%s" "$SITE"',
        extra_env={"FEDERATION_NONINTERACTIVE": "1"},
        stdin="typed-value\n",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith("default-site")


@pytest.mark.regression
def test_ask_secret_noninteractive_requires_env() -> None:
    result = _bash(
        'ask_secret FEDERATION_REGISTRY_CHALLENGE_TOKEN "Token"',
        extra_env={"FEDERATION_NONINTERACTIVE": "1"},
    )
    assert result.returncode != 0
    assert "FEDERATION_REGISTRY_CHALLENGE_TOKEN is required" in result.stderr


@pytest.mark.regression
def test_set_registry_challenge_reads_token_from_env(tmp_path: Path) -> None:
    env_file = tmp_path / "site.env"
    env_file.write_text('SDS_SITE_FQDN="sds.example.edu"\n', encoding="utf-8")
    result = _script(
        "set-registry-challenge.sh",
        "--env-file",
        str(env_file),
        extra_env={"FEDERATION_REGISTRY_CHALLENGE_TOKEN": TOKEN},
    )
    assert result.returncode == 0, result.stderr
    assert f"FEDERATION_REGISTRY_CHALLENGE_TOKEN={TOKEN}" in env_file.read_text(
        encoding="utf-8"
    )
    assert TOKEN not in result.stdout


@pytest.mark.regression
def test_set_registry_challenge_replaces_existing_token(tmp_path: Path) -> None:
    env_file = tmp_path / "site.env"
    env_file.write_text(
        "FEDERATION_REGISTRY_CHALLENGE_TOKEN=old-token-old-token-old\n",
        encoding="utf-8",
    )
    result = _script(
        "set-registry-challenge.sh",
        "--token",
        TOKEN,
        "--env-file",
        str(env_file),
    )
    assert result.returncode == 0, result.stderr
    assert env_file.read_text(encoding="utf-8").count("CHALLENGE_TOKEN=") == 1
    assert TOKEN in env_file.read_text(encoding="utf-8")


@pytest.mark.regression
@pytest.mark.parametrize("bad", ["short", "has|pipe-chars-and-more-1234", "a&b" * 10])
def test_set_registry_challenge_rejects_malformed_token(
    tmp_path: Path,
    bad: str,
) -> None:
    env_file = tmp_path / "site.env"
    env_file.write_text("", encoding="utf-8")
    result = _script(
        "set-registry-challenge.sh",
        "--env-file",
        str(env_file),
        extra_env={"FEDERATION_REGISTRY_CHALLENGE_TOKEN": bad},
    )
    assert result.returncode != 0
    assert "unexpected characters" in result.stderr
    assert env_file.read_text(encoding="utf-8") == ""


@pytest.mark.regression
def test_join_registry_env_file_writes_token_and_prints_next_steps(
    tmp_path: Path,
) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text("", encoding="utf-8")
    result = _script(
        "federation-join-registry.sh",
        "--env-file",
        str(env_file),
        extra_env={
            "FEDERATION_REGISTRY_CHALLENGE_TOKEN": TOKEN,
            "FEDERATION_NONINTERACTIVE": "1",
        },
    )
    assert result.returncode == 0, result.stderr
    assert TOKEN in env_file.read_text(encoding="utf-8")
    assert "--preflight --env-file" in result.stdout
    assert "Verify domain" in result.stdout


@pytest.mark.regression
def test_join_registry_noninteractive_without_token_fails(tmp_path: Path) -> None:
    env_file = tmp_path / ".env.local"
    env_file.write_text("", encoding="utf-8")
    result = _script(
        "federation-join-registry.sh",
        "--env-file",
        str(env_file),
        extra_env={"FEDERATION_NONINTERACTIVE": "1"},
    )
    assert result.returncode != 0
    assert "FEDERATION_REGISTRY_CHALLENGE_TOKEN is required" in result.stderr
    assert env_file.read_text(encoding="utf-8") == ""


@pytest.mark.regression
def test_federation_init_help_lists_steps() -> None:
    result = _script("federation-init.sh", "--help", extra_env={"SDS_ENV": "local"})
    assert result.returncode == 0, result.stderr
    assert "--wait-only" in result.stdout
    assert "Verify domain" in result.stdout


@pytest.mark.regression
def test_join_registry_peer_prints_peer_instructions(tmp_path: Path) -> None:
    # --peer writes <FEDERATION_ROOT>/.env.peer, so run from a throwaway copy.
    root = tmp_path / "federation"
    shutil.copytree(FEDERATION_ROOT / "scripts", root / "scripts")
    (root / ".env.peer").write_text("", encoding="utf-8")
    result = subprocess.run(  # noqa: S603
        [
            "/bin/bash",
            str(root / "scripts" / "bin" / "federation-join-registry.sh"),
            "--peer",
        ],
        cwd=root,
        env=_env(
            {
                "FEDERATION_ROOT": str(root),
                "FEDERATION_REGISTRY_CHALLENGE_TOKEN": TOKEN,
                "FEDERATION_NONINTERACTIVE": "1",
            }
        ),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert TOKEN in (root / ".env.peer").read_text(encoding="utf-8")
    assert "Recreate peer sync" in result.stdout
    assert "--preflight --peer" in result.stdout
