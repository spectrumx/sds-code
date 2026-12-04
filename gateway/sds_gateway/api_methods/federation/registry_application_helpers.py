"""Shared registry application helpers (no sync HTTP)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from loguru import logger

from sds_gateway.api_methods.models import RegistryApplication
from sds_gateway.api_methods.models import RegistryApplicationStatus

if TYPE_CHECKING:
    import uuid

    from celery import Task

VERIFYABLE_STATUSES = frozenset(
    {
        RegistryApplicationStatus.PENDING_VERIFICATION.value,
        RegistryApplicationStatus.VERIFICATION_FAILED.value,
    },
)

_SERVICE_URL_FIELDS = ("gateway_api_base", "sync_service_url")


def backfill_urls_from_well_known(
    application: RegistryApplication,
    well_known: dict[str, Any],
) -> list[str]:
    updated: list[str] = []
    for field in _SERVICE_URL_FIELDS:
        if getattr(application, field):
            continue
        value = well_known.get(field)
        if isinstance(value, str) and value.strip():
            setattr(application, field, value.strip())
            updated.append(field)
    return updated


def resolve_service_urls(application: RegistryApplication) -> tuple[str, str]:
    """(gateway_api_base, sync_service_url) as the registry will publish them.

    The application's own value, else the verified well-known JSON, else the
    default HTTPS URL on the application's FQDN.
    """
    fqdn = application.fqdn.strip().lower()
    defaults = (f"https://{fqdn}/api/v1", f"https://{fqdn}/sync")
    well_known = application.verified_well_known
    if not isinstance(well_known, dict):
        well_known = {}
    resolved = []
    for field, default in zip(_SERVICE_URL_FIELDS, defaults, strict=True):
        value = (getattr(application, field) or "").strip()
        if not value:
            candidate = well_known.get(field)
            value = candidate.strip() if isinstance(candidate, str) else ""
        resolved.append(value or default)
    return resolved[0], resolved[1]


def application_detail_url(application: RegistryApplication) -> str:
    """Absolute link to the application page (relative when SITE_URL is unset)."""
    path = reverse("users:registry_application_detail", kwargs={"pk": application.pk})
    site_url = str(getattr(settings, "SITE_URL", "") or "").rstrip("/")
    return f"{site_url}{path}"


def delay_on_commit(task: Task, application_pk: uuid.UUID | str) -> None:
    """Enqueue ``task(application_pk)`` after the current DB transaction commits."""
    pk = str(application_pk)
    transaction.on_commit(lambda: task.delay(pk))


def application_in_status(
    application_id: str,
    status: RegistryApplicationStatus,
    log_label: str,
) -> RegistryApplication | None:
    """The application if it still has ``status``; else log why and return None."""
    application = (
        RegistryApplication.objects.select_related("contact")
        .filter(pk=application_id)
        .first()
    )
    if application is None:
        logger.warning("{}: application {} not found", log_label, application_id)
        return None
    if application.status != status.value:
        logger.info(
            "{}: skip application {} status={}",
            log_label,
            application_id,
            application.status,
        )
        return None
    return application
