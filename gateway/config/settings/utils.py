import os
from socket import gethostname

from loguru import logger as log
from sentry_sdk.types import Event
from sentry_sdk.types import Hint

# Federation registry mothership HTTP names; not overridable via env (anti-spoof).
FEDERATION_FLAGSHIP_GATEWAY_FQDN = "sds.crc.nd.edu"
FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN = "sds-dev.crc.nd.edu"
_FEDERATION_FLAGSHIP_LAB_HTTP_HOST = "sds.localhost"
_FEDERATION_REGISTRY_INTAKE_HTTP_HOSTS = frozenset(
    {
        FEDERATION_FLAGSHIP_GATEWAY_FQDN,
        FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN,
    }
)


def _is_staging_guess() -> bool:
    """Determines if the current environment is staging based on hostname."""
    # any of these substrings in hostname or SENTRY_ENVIRONMENT
    # is enough to hint a staging environment
    staging_hints_lower = {
        "staging",
        "-qa",
        ".qa",
    }
    hostname: str = gethostname().lower()
    is_staging_hostname = any(hint in hostname for hint in staging_hints_lower)
    sentry_env = os.getenv("SENTRY_ENVIRONMENT", "").lower()
    is_staging_sentry = any(hint in sentry_env for hint in staging_hints_lower)

    is_staging = is_staging_hostname or is_staging_sentry
    log.debug(f"{is_staging=}")

    return is_staging


def guess_best_sentry_env() -> str:
    return "staging" if _is_staging_guess() else "production"


def before_send(event: Event, hint: Hint) -> Event | None:
    """Before send callback for Sentry."""
    # drop events in test environments
    if is_test_env():
        return None
    # how to add extra data:
    # event["extra"]["foo"] = "bar"    # noqa: ERA001
    return event


def is_test_env() -> bool:
    """Returns whether the current environment is a test environment.

    Useful for:
        + Whether to report errors to Sentry or not.
    """
    env_var = os.getenv("PYTEST_CURRENT_TEST", default=None)
    return env_var is not None


def guess_max_web_download_size() -> int:
    """Determine max web download size based on hostname.

    Returns:
        int: Maximum download size in bytes
            - Production: 20GB
            - Dev/QA (staging): 5GB
    """
    # Production: 20GB, Staging (dev/qa): 5GB
    return (
        20 * 1024 * 1024 * 1024 if not _is_staging_guess() else 5 * 1024 * 1024 * 1024
    )


def guess_admin_console_env(*, is_debug: bool) -> str:
    """Determine the admin console environment label.

    Returns:
        str: One of "production", "staging", or "local".
    """
    if _is_staging_guess():
        return "staging"
    if is_debug:
        return "local"
    # safer default
    return "production"


def is_flagship_gateway_http_host(
    host: str | None,
    *,
    allow_lab_hosts: bool = False,
) -> bool:
    """True when clients reached the gateway on a mothership HTTP hostname."""
    # Imported here: settings modules import this file before Django is set up.
    from django.http.request import split_domain_port

    normalized, _port = split_domain_port((host or "").strip())
    if normalized in _FEDERATION_REGISTRY_INTAKE_HTTP_HOSTS:
        return True
    return allow_lab_hosts and normalized == _FEDERATION_FLAGSHIP_LAB_HTTP_HOST


def federation_registry_intake_active(
    *,
    intake_enabled: bool,
    http_host: str | None,
    allow_lab_hosts: bool = False,
) -> bool:
    """Registry UI/API intake is only served on the mothership HTTP hostname."""
    if not intake_enabled:
        return False
    return is_flagship_gateway_http_host(
        http_host,
        allow_lab_hosts=allow_lab_hosts,
    )


def registry_intake_active_for_request(request) -> bool:
    """``federation_registry_intake_active`` for this request and the settings."""
    from django.conf import settings

    return federation_registry_intake_active(
        intake_enabled=getattr(settings, "FEDERATION_REGISTRY_INTAKE_ENABLED", False),
        http_host=request.get_host(),
        allow_lab_hosts=settings.DEBUG,
    )
