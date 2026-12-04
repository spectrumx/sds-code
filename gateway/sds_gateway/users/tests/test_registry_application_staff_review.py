from __future__ import annotations

from http import HTTPStatus

import pytest
from config.settings.utils import FEDERATION_FLAGSHIP_GATEWAY_FQDN
from django.urls import reverse

from sds_gateway.api_methods.federation.registry_challenge import (
    hash_registry_challenge_token,
)
from sds_gateway.api_methods.models import RegistryApplication
from sds_gateway.api_methods.models import RegistryApplicationStatus

_FLAGSHIP_HTTP = {"HTTP_HOST": FEDERATION_FLAGSHIP_GATEWAY_FQDN}

_STAFF_CHALLENGE_HASH = hash_registry_challenge_token("staff-review")


@pytest.mark.django_db
def test_staff_can_approve_from_detail_post(client, user, settings) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    applicant = user
    staff = user.__class__.objects.create_user(
        email="staff@example.com",
        password="test-pass-12345",
        is_staff=True,
    )
    application = RegistryApplication.objects.create(
        fqdn="site.example.edu",
        display_name="Site",
        contact=applicant,
        proposed_site_name="mysite",
        challenge_token_hash=_STAFF_CHALLENGE_HASH,
        status=RegistryApplicationStatus.PENDING_APPROVAL.value,
    )

    client.force_login(staff)
    url = reverse("users:registry_application_approve", kwargs={"pk": application.pk})
    response = client.post(url, {"site_name": "mysite"}, **_FLAGSHIP_HTTP)

    assert response.status_code == HTTPStatus.FOUND
    application.refresh_from_db()
    assert application.status == RegistryApplicationStatus.APPROVED.value
    assert application.site_name == "mysite"
    assert application.reviewed_by_id == staff.pk


@pytest.mark.django_db
def test_non_staff_cannot_approve(client, user, settings) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    application = RegistryApplication.objects.create(
        fqdn="site.example.edu",
        display_name="Site",
        contact=user,
        proposed_site_name="mysite",
        challenge_token_hash=_STAFF_CHALLENGE_HASH,
        status=RegistryApplicationStatus.PENDING_APPROVAL.value,
    )

    client.force_login(user)
    url = reverse("users:registry_application_approve", kwargs={"pk": application.pk})
    response = client.post(url, {"site_name": "mysite"}, **_FLAGSHIP_HTTP)

    assert response.status_code == HTTPStatus.FORBIDDEN
    application.refresh_from_db()
    assert application.status == RegistryApplicationStatus.PENDING_APPROVAL.value
