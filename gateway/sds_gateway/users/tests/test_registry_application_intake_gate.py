from __future__ import annotations

from http import HTTPStatus

import pytest
from config.settings.utils import FEDERATION_FLAGSHIP_GATEWAY_FQDN
from config.settings.utils import FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN
from django.urls import reverse


@pytest.mark.django_db
def test_registry_list_404_when_intake_disabled(client, user, settings) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = False
    client.force_login(user)

    response = client.get(
        reverse("users:registry_application_list"),
        HTTP_HOST=FEDERATION_FLAGSHIP_GATEWAY_FQDN,
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.django_db
def test_registry_list_ok_on_flagship_host(client, user, settings) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    client.force_login(user)

    response = client.get(
        reverse("users:registry_application_list"),
        HTTP_HOST=FEDERATION_FLAGSHIP_GATEWAY_FQDN,
    )

    assert response.status_code == HTTPStatus.OK


@pytest.mark.django_db
def test_registry_list_ok_on_qa_flagship_host(client, user, settings) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    client.force_login(user)

    response = client.get(
        reverse("users:registry_application_list"),
        HTTP_HOST=FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN,
    )

    assert response.status_code == HTTPStatus.OK


@pytest.mark.django_db
def test_registry_list_404_on_peer_host_even_when_intake_switch_on(
    client,
    user,
    settings,
) -> None:
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    client.force_login(user)

    response = client.get(
        reverse("users:registry_application_list"),
        HTTP_HOST="peer.example.edu",
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
