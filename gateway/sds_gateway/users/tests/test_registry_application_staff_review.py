from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse

from sds_gateway.api_methods.federation.registry_challenge import (
    hash_registry_challenge_token,
)
from sds_gateway.api_methods.models import RegistryApplicationStatus
from sds_gateway.api_methods.tests.factories import RegistryApplicationFactory
from sds_gateway.users.tests.factories import UserFactory

_STAFF_CHALLENGE_HASH = hash_registry_challenge_token("staff-review")


@pytest.mark.django_db
def test_staff_can_approve_from_detail_post(registry_client, user, settings) -> None:
    applicant = user
    staff = UserFactory(is_staff=True)
    application = RegistryApplicationFactory(
        contact=applicant,
        proposed_site_name="mysite",
        challenge_token_hash=_STAFF_CHALLENGE_HASH,
        status=RegistryApplicationStatus.PENDING_APPROVAL.value,
    )

    registry_client.force_login(staff)
    url = reverse("users:registry_application_approve", kwargs={"pk": application.pk})
    response = registry_client.post(url, {"site_name": "mysite"})

    assert response.status_code == HTTPStatus.FOUND
    application.refresh_from_db()
    assert application.status == RegistryApplicationStatus.APPROVED.value
    assert application.site_name == "mysite"
    assert application.reviewed_by_id == staff.pk


@pytest.mark.django_db
def test_non_staff_cannot_approve(registry_client, user, settings) -> None:
    application = RegistryApplicationFactory(
        contact=user,
        proposed_site_name="mysite",
        challenge_token_hash=_STAFF_CHALLENGE_HASH,
        status=RegistryApplicationStatus.PENDING_APPROVAL.value,
    )

    registry_client.force_login(user)
    url = reverse("users:registry_application_approve", kwargs={"pk": application.pk})
    response = registry_client.post(url, {"site_name": "mysite"})

    assert response.status_code == HTTPStatus.FORBIDDEN
    application.refresh_from_db()
    assert application.status == RegistryApplicationStatus.PENDING_APPROVAL.value
