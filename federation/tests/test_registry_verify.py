"""Tests ported from gateway registry verify fetch (SSRF boundary)."""

from __future__ import annotations

import asyncio
import socket
from unittest.mock import MagicMock
from unittest.mock import patch

import pytest
from sds_federation.models import FederationConfig
from sds_federation.models import SiteInfo
from sds_federation.services.registry_verify import RegistryVerifyFetchError
from sds_federation.services.registry_verify import fetch_well_known_json
from sds_federation.services.registry_verify import lab_verify_fetch_hosts
from sds_federation.services.registry_verify import resolve_well_known_fetch_url
from sds_federation.services.registry_verify import (
    validate_applicant_hostname_for_verify,
)


def _mothership_config() -> FederationConfig:
    return FederationConfig(
        site=SiteInfo(name="crc", fqdn="sds.crc.nd.edu", display_name="CRC"),
        gateway_api_base="https://sds.crc.nd.edu/api/v1",
        sync_service_url="https://sds.crc.nd.edu/sync",
        peers=[],
    )


def test_rejects_private_literal_ip() -> None:
    with pytest.raises(RegistryVerifyFetchError, match="not allowed"):
        validate_applicant_hostname_for_verify("10.0.0.1")


def test_rejects_loopback_literal_ip() -> None:
    with pytest.raises(RegistryVerifyFetchError, match="not allowed"):
        validate_applicant_hostname_for_verify("127.0.0.1")


def test_rejects_private_resolved_ip() -> None:
    with (
        patch(
            "sds_federation.services.registry_verify.socket.getaddrinfo",
            return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443)),
            ],
        ),
        pytest.raises(RegistryVerifyFetchError, match="not allowed"),
    ):
        validate_applicant_hostname_for_verify("evil.example.edu")


@patch(
    "sds_federation.services.registry_verify._pinned_https_get",
    return_value=b'{"fqdn":"public.example.edu"}',
)
@patch(
    "sds_federation.services.registry_verify.socket.getaddrinfo",
    return_value=[
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
    ],
)
def test_fetch_uses_pinned_https(
    mock_getaddrinfo: MagicMock,
    mock_pinned_get: MagicMock,
) -> None:
    import asyncio

    config = _mothership_config()
    payload = asyncio.run(fetch_well_known_json("public.example.edu", config))
    assert payload["fqdn"] == "public.example.edu"
    mock_pinned_get.assert_called_once()
    assert mock_pinned_get.call_args.args[2] == ["93.184.216.34"]


@patch(
    "sds_federation.services.registry_verify.socket.getaddrinfo",
)
def test_fetch_dns_rebind_does_not_use_second_resolution(
    mock_getaddrinfo: MagicMock,
) -> None:
    import asyncio

    mock_getaddrinfo.return_value = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
    ]
    config = _mothership_config()

    with patch(
        "sds_federation.services.registry_verify._pinned_https_get",
        return_value=b'{"fqdn":"public.example.edu"}',
    ) as mock_pinned_get:
        asyncio.run(fetch_well_known_json("public.example.edu", config))

    assert mock_getaddrinfo.call_count == 1
    mock_pinned_get.assert_called_once_with(
        "https://public.example.edu/.well-known/sds-federation.json",
        "public.example.edu",
        ["93.184.216.34"],
        30,
    )


@patch(
    "sds_federation.services.registry_verify.socket.getaddrinfo",
    return_value=[
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
    ],
)
def test_fetch_error_message_is_generic(mock_getaddrinfo: MagicMock) -> None:
    import asyncio

    config = _mothership_config()
    with (
        patch(
            "sds_federation.services.registry_verify._pinned_https_get",
            side_effect=OSError("connection refused"),
        ),
        pytest.raises(RegistryVerifyFetchError, match="Could not fetch"),
    ):
        asyncio.run(fetch_well_known_json("public.example.edu", config))
    assert mock_getaddrinfo.called


_LAB_MAP = "newpeer.local=http://sds-federation-newpeer-sync:8000"


@pytest.mark.parametrize("lab", ["", "false"])
def test_lab_fetch_map_ignored_without_local_lab(
    monkeypatch: pytest.MonkeyPatch,
    lab: str,
) -> None:
    monkeypatch.setenv("FEDERATION_REGISTRY_LOCAL_LAB", lab)
    monkeypatch.setenv("FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS", _LAB_MAP)
    assert lab_verify_fetch_hosts() == {}
    assert (
        resolve_well_known_fetch_url("newpeer.local", _mothership_config())
        == "https://newpeer.local/.well-known/sds-federation.json"
    )
    private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.18.0.5", 443))]
    with (
        patch(
            "sds_federation.services.registry_verify.socket.getaddrinfo",
            return_value=private,
        ),
        pytest.raises(RegistryVerifyFetchError, match="not allowed"),
    ):
        asyncio.run(fetch_well_known_json("newpeer.local", _mothership_config()))


def test_lab_fetch_map_routes_only_listed_hosts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEDERATION_REGISTRY_LOCAL_LAB", "true")
    monkeypatch.setenv("FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS", _LAB_MAP + "/")
    config = _mothership_config()
    assert (
        resolve_well_known_fetch_url("NewPeer.Local.", config)
        == "http://sds-federation-newpeer-sync:8000/.well-known/sds-federation.json"
    )
    assert (
        resolve_well_known_fetch_url("other.local", config)
        == "https://other.local/.well-known/sds-federation.json"
    )


@pytest.mark.parametrize(
    "entry",
    [
        "newpeer.local",
        "newpeer.local=ftp://x:21",
        "newpeer.local=http://x:8000/path",
        "newpeer.local=http://user@x:8000",
        "bad host=http://x:8000",
    ],
)
def test_lab_fetch_map_drops_malformed_entries(
    monkeypatch: pytest.MonkeyPatch,
    entry: str,
) -> None:
    monkeypatch.setenv("FEDERATION_REGISTRY_LOCAL_LAB", "1")
    monkeypatch.setenv("FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS", entry)
    assert lab_verify_fetch_hosts() == {}


def test_lab_fetch_map_fetches_over_plain_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FEDERATION_REGISTRY_LOCAL_LAB", "true")
    monkeypatch.setenv("FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS", _LAB_MAP)
    response = MagicMock(content=b'{"fqdn":"newpeer.local"}')
    with (
        patch(
            "sds_federation.services.registry_verify.httpx.get",
            return_value=response,
        ) as mock_get,
        patch(
            "sds_federation.services.registry_verify._pinned_https_get",
        ) as mock_pinned_get,
    ):
        payload = asyncio.run(
            fetch_well_known_json("newpeer.local", _mothership_config())
        )
    assert payload == {"fqdn": "newpeer.local"}
    assert mock_get.call_args.args[0] == (
        "http://sds-federation-newpeer-sync:8000/.well-known/sds-federation.json"
    )
    assert mock_get.call_args.kwargs["follow_redirects"] is False
    mock_pinned_get.assert_not_called()
