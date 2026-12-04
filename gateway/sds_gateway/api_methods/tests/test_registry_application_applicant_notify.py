from __future__ import annotations

import pytest
from django.core import mail
from django.test import override_settings

from sds_gateway.api_methods.federation.registry_application_applicant_notify import (
    build_published_applicant_context,
)
from sds_gateway.api_methods.federation.registry_application_applicant_notify import (
    notify_registry_application_published,
)
from sds_gateway.api_methods.federation.registry_application_applicant_notify import (
    registry_applicant_recipient,
)
from sds_gateway.api_methods.models import RegistryApplicationStatus
from sds_gateway.api_methods.tests.factories import RegistryApplicationFactory


@pytest.mark.django_db
def test_registry_applicant_recipient_prefers_contact_email(user) -> None:
    application = RegistryApplicationFactory(
        fqdn="peer.example.edu",
        display_name="Peer",
        contact=user,
        contact_email="override@example.com",
        status=RegistryApplicationStatus.PUBLISHED.value,
    )
    assert registry_applicant_recipient(application) == "override@example.com"


@pytest.mark.django_db
def test_registry_applicant_recipient_falls_back_to_contact_user(user) -> None:
    application = RegistryApplicationFactory(
        fqdn="peer.example.edu",
        display_name="Peer",
        contact=user,
        contact_email="",
        status=RegistryApplicationStatus.PUBLISHED.value,
    )
    assert registry_applicant_recipient(application) == user.email


@pytest.mark.django_db
@override_settings(
    SITE_URL="http://testserver",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="noreply@test",
    STATIC_ROOT="",
)
def test_notify_published_task_sends_email(user) -> None:
    application = RegistryApplicationFactory(
        fqdn="peer.example.edu",
        display_name="Peer",
        contact=user,
        contact_email=user.email,
        site_name="peer",
        status=RegistryApplicationStatus.PUBLISHED.value,
        published_manifest_serial=7,
    )
    sent = notify_registry_application_published(str(application.pk))
    assert sent == 1
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert user.email in message.to
    assert "peer.example.edu" in message.subject
    assert "7" in message.body


@pytest.mark.django_db
def test_build_published_applicant_context_includes_serial(user) -> None:
    application = RegistryApplicationFactory(
        fqdn="peer.example.edu",
        display_name="Peer",
        contact=user,
        site_name="peer-id",
        status=RegistryApplicationStatus.PUBLISHED.value,
        published_manifest_serial=3,
    )
    ctx = build_published_applicant_context(application)
    assert ctx["site_name"] == "peer-id"
    assert ctx["manifest_serial"] == 3


@pytest.mark.django_db
@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
def test_notify_published_skips_when_not_published(user) -> None:
    application = RegistryApplicationFactory(
        contact=user,
        status=RegistryApplicationStatus.APPROVED.value,
    )
    assert notify_registry_application_published(str(application.pk)) == 0
    assert len(mail.outbox) == 0
