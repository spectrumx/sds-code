"""Apply URL pre-fill (``federation-init`` opens it with site identity params)."""

from __future__ import annotations

from http import HTTPStatus
from urllib.parse import parse_qs
from urllib.parse import urlsplit

import pytest
from django.urls import reverse

_PREFILL = {
    "fqdn": "sds.example.edu",
    "display_name": "Example University",
    "proposed_site_name": "example",
}


@pytest.mark.django_db
def test_apply_url_redirect_keeps_prefill_and_drops_unknown_params(
    registry_client,
    user,
) -> None:
    registry_client.force_login(user)

    response = registry_client.get(
        reverse("users:registry_application"),
        {**_PREFILL, "status": "approved"},
    )

    assert response.status_code == HTTPStatus.FOUND
    location = urlsplit(response.url)
    assert location.path == reverse("users:registry_application_list")
    query = {key: values[0] for key, values in parse_qs(location.query).items()}
    assert query == {"new": "1", **_PREFILL}


@pytest.mark.django_db
def test_list_apply_modal_form_uses_prefill_as_initial(
    registry_client, user, settings
) -> None:
    registry_client.force_login(user)

    response = registry_client.get(
        reverse("users:registry_application_list"),
        {"new": "1", **_PREFILL},
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["open_apply_modal"] is True
    form = response.context["form"]
    assert not form.is_bound
    assert form.initial == _PREFILL
    assert 'value="sds.example.edu"' in response.content.decode()


@pytest.mark.django_db
def test_list_form_has_no_initial_without_prefill(
    registry_client, user, settings
) -> None:
    registry_client.force_login(user)

    response = registry_client.get(
        reverse("users:registry_application_list"),
    )

    assert response.status_code == HTTPStatus.OK
    assert response.context["form"].initial == {}
