"""Staff notification when a registry application awaits approval."""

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
from sds_gateway.api_methods.federation.registry_application_helpers import (
    resolve_service_urls,
)
from sds_gateway.api_methods.models import RegistryApplicationStatus

if TYPE_CHECKING:
    import uuid

    from sds_gateway.api_methods.models import RegistryApplication

_PLAIN_TEMPLATE = "emails/registry_application_pending_approval.txt"
_HTML_TEMPLATE = "emails/registry_application_pending_approval.html"


def registry_staff_notify_recipients() -> list[str]:
    """Explicit env list, else active staff users, else ADMINS."""
    configured = (
        getattr(settings, "FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS", None) or []
    )
    emails = sorted({str(addr).strip() for addr in configured if str(addr).strip()})
    if emails:
        return emails

    from sds_gateway.users.models import User

    staff_emails = (
        User.objects.filter(is_staff=True, is_active=True)
        .exclude(email="")
        .values_list("email", flat=True)
    )
    emails = sorted({addr.strip() for addr in staff_emails if str(addr).strip()})
    if emails:
        return emails

    return sorted(
        {str(addr).strip() for _name, addr in settings.ADMINS if str(addr).strip()}
    )


def build_pending_approval_staff_context(
    application: RegistryApplication,
) -> dict[str, Any]:
    """Template context for staff pending-approval email."""
    applicant_email = (
        application.contact_email
        or getattr(application.contact, "email", "")
        or "(unknown)"
    )
    proposed = (application.proposed_site_name or "").strip() or "(not set)"
    gateway_api, sync_url = resolve_service_urls(application)
    return {
        "fqdn": application.fqdn,
        "display_name": application.display_name,
        "proposed_site_name": proposed,
        "applicant_email": applicant_email,
        "review_url": application_detail_url(application),
        "gateway_api_base": gateway_api,
        "sync_service_url": sync_url,
        "site_url": settings.SITE_URL,
        "debug": settings.DEBUG,
    }


def build_pending_approval_staff_email_subject(
    application: RegistryApplication,
) -> str:
    return (
        f"Federation registry: domain verified — pending approval ({application.fqdn})"
    )


def schedule_registry_pending_approval_staff_notify(
    application_pk: uuid.UUID | str,
) -> None:
    """Enqueue staff email after the current DB transaction commits."""
    delay_on_commit(notify_registry_pending_approval_staff, application_pk)


@shared_task
def notify_registry_pending_approval_staff(application_id: str) -> int:
    """Send staff email; returns number of recipients mailed."""
    from sds_gateway.api_methods.tasks import send_email

    application = application_in_status(
        application_id,
        RegistryApplicationStatus.PENDING_APPROVAL,
        "registry staff notify",
    )
    if application is None:
        return 0

    recipients = registry_staff_notify_recipients()
    if not recipients:
        logger.warning("registry staff notify: no staff recipients configured")
        return 0

    send_email(
        subject=build_pending_approval_staff_email_subject(application),
        recipient_list=recipients,
        plain_template=_PLAIN_TEMPLATE,
        html_template=_HTML_TEMPLATE,
        context=build_pending_approval_staff_context(application),
    )
    logger.info(
        "registry staff notify: mailed {} recipients for {}",
        len(recipients),
        application.fqdn,
    )
    return len(recipients)
