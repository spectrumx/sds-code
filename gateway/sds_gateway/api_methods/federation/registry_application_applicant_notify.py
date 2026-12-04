"""Applicant notification when a registry application is published in the manifest."""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any

from celery import shared_task
from django.conf import settings
from loguru import logger

from sds_gateway.api_methods.federation.registry_application_helpers import (
    application_detail_url,
)
from sds_gateway.api_methods.federation.registry_application_helpers import (
    application_in_status,
)
from sds_gateway.api_methods.federation.registry_application_helpers import (
    delay_on_commit,
)
from sds_gateway.api_methods.models import RegistryApplicationStatus

if TYPE_CHECKING:
    import uuid

    from sds_gateway.api_methods.models import RegistryApplication

_PLAIN_TEMPLATE = "emails/registry_application_published.txt"
_HTML_TEMPLATE = "emails/registry_application_published.html"


def registry_applicant_recipient(application: RegistryApplication) -> str:
    # contact is a required foreign key, so there is always a user to fall back on.
    return (application.contact_email or application.contact.email or "").strip()


def build_published_applicant_context(
    application: RegistryApplication,
) -> dict[str, Any]:
    site_name = (application.site_name or "").strip() or "(not set)"
    return {
        "fqdn": application.fqdn,
        "display_name": application.display_name,
        "site_name": site_name,
        "manifest_serial": application.published_manifest_serial,
        "application_url": application_detail_url(application),
        "site_url": settings.SITE_URL,
        "debug": settings.DEBUG,
    }


def build_published_applicant_email_subject(
    application: RegistryApplication,
) -> str:
    return f"Federation registry: your site is published ({application.fqdn})"


def schedule_registry_application_applicant_notify(
    application_pk: uuid.UUID | str,
) -> None:
    """Enqueue applicant email after the current DB transaction commits."""
    delay_on_commit(notify_registry_application_published, application_pk)


@shared_task
def notify_registry_application_published(application_id: str) -> int:
    """Email the applicant; returns 1 if sent, else 0."""
    from sds_gateway.api_methods.tasks import send_email

    application = application_in_status(
        application_id,
        RegistryApplicationStatus.PUBLISHED,
        "registry applicant notify",
    )
    if application is None:
        return 0

    recipient = registry_applicant_recipient(application)
    if not recipient:
        logger.warning(
            "registry applicant notify: no email for application {}",
            application_id,
        )
        return 0

    send_email(
        subject=build_published_applicant_email_subject(application),
        recipient_list=[recipient],
        plain_template=_PLAIN_TEMPLATE,
        html_template=_HTML_TEMPLATE,
        context=build_published_applicant_context(application),
    )
    logger.info(
        "registry applicant notify: mailed {} for {}",
        recipient,
        application.fqdn,
    )
    return 1
