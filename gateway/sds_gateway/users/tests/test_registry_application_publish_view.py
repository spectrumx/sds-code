from __future__ import annotations

from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.urls import reverse

from sds_gateway.api_methods.federation.registry_application_staff_ops import (
    StaffOpResult,
)
from sds_gateway.api_methods.federation.registry_application_staff_ops import (
    StaffPublishUIState,
)
from sds_gateway.api_methods.federation.registry_challenge import (
    hash_registry_challenge_token,
)
from sds_gateway.api_methods.models import RegistryApplicationStatus
from sds_gateway.api_methods.tests.factories import RegistryApplicationFactory
from sds_gateway.users.tests.factories import UserFactory


@pytest.mark.django_db
def test_staff_publish_registry_post(registry_client, user, settings) -> None:
    staff = UserFactory(is_staff=True)
    RegistryApplicationFactory(
        fqdn="peer.example.edu",
        display_name="Peer",
        contact=user,
        site_name="peer",
        gateway_api_base="https://peer.example.edu/api/v1",
        sync_service_url="https://peer.example.edu/sync",
        challenge_token_hash=hash_registry_challenge_token("p"),
        status=RegistryApplicationStatus.APPROVED.value,
    )

    registry_client.force_login(staff)
    url = reverse("users:registry_application_publish_manifest")
    with (
        patch(
            "sds_gateway.users.views.registry_application.registry_staff_publish_ui",
            return_value=StaffPublishUIState(
                show_controls=True,
                publish_enabled=True,
                disabled_hint="",
            ),
        ),
        patch(
            "sds_gateway.users.views.registry_application.publish_registry_manifest",
            return_value=StaffOpResult(
                ok=True,
                message="Published registry manifest serial 2 (peer).",
                serial=2,
                site_names=("peer",),
            ),
        ),
    ):
        response = registry_client.post(url)

    assert response.status_code == HTTPStatus.FOUND
    assert response.url == reverse("users:registry_application_list")


@pytest.mark.django_db
def test_non_staff_cannot_publish(registry_client, user, settings) -> None:
    registry_client.force_login(user)
    url = reverse("users:registry_application_publish_manifest")
    response = registry_client.post(url)
    assert response.status_code == HTTPStatus.FORBIDDEN
