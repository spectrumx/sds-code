from config.settings.utils import FEDERATION_FLAGSHIP_GATEWAY_FQDN
from config.settings.utils import FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN
from config.settings.utils import federation_registry_intake_active
from config.settings.utils import is_flagship_gateway_http_host
from config.settings.utils import normalize_gateway_http_host


def test_normalize_gateway_http_host_strips_port() -> None:
    assert (
        normalize_gateway_http_host("SDS.CRC.ND.EDU:443")
        == FEDERATION_FLAGSHIP_GATEWAY_FQDN
    )


def test_flagship_http_host_only_on_mothership_name() -> None:
    assert is_flagship_gateway_http_host(FEDERATION_FLAGSHIP_GATEWAY_FQDN)
    assert is_flagship_gateway_http_host(FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN)
    assert not is_flagship_gateway_http_host("peer.example.edu")
    assert is_flagship_gateway_http_host(
        "sds.localhost",
        allow_lab_hosts=True,
    )


def test_registry_intake_active_requires_flagship_host() -> None:
    assert federation_registry_intake_active(
        intake_enabled=True,
        http_host=FEDERATION_FLAGSHIP_GATEWAY_FQDN,
    )
    assert federation_registry_intake_active(
        intake_enabled=True,
        http_host=FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN,
    )
    assert not federation_registry_intake_active(
        intake_enabled=True,
        http_host="peer.example.edu",
    )
    assert not federation_registry_intake_active(
        intake_enabled=False,
        http_host=FEDERATION_FLAGSHIP_GATEWAY_FQDN,
    )
