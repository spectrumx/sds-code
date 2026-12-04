# ruff: noqa: E402

import os
from pathlib import Path

import django
import pytest

# set DJANGO_SETTINGS_MODULE only if it's not already set, to access the models
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

# without calling setup we get the "apps aren't loaded yet" error
django.setup()

# now we can import the models and settings
from config.settings.utils import FEDERATION_FLAGSHIP_GATEWAY_FQDN
from config.settings.utils import FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN
from django.conf import settings
from django.test import Client

from sds_gateway.users.models import User
from sds_gateway.users.tests.factories import UserFactory

# Registry intake tests send mothership / peer HTTP Host headers.
_TEST_EXTRA_ALLOWED_HOSTS = (
    FEDERATION_FLAGSHIP_GATEWAY_FQDN,
    FEDERATION_FLAGSHIP_QA_GATEWAY_FQDN,
    "sds.localhost",
    ".example.edu",
)


@pytest.fixture(autouse=True)
def _media_storage(settings, tmpdir) -> None:
    settings.MEDIA_ROOT = tmpdir.strpath


@pytest.fixture(autouse=True)
def _no_live_federation_sync(settings) -> None:
    """Never reach a running sync from tests (approve publishes to it).

    The local stack sets FEDERATION_SYNC_INTERNAL_URL, so without this a test that
    approves an application would publish to the developer's lab registry. Tests that
    need the client set the URL themselves and mock the HTTP calls.
    """
    settings.FEDERATION_SYNC_INTERNAL_URL = ""


@pytest.fixture(autouse=True)
def _federation_test_allowed_hosts(settings) -> None:
    settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, *_TEST_EXTRA_ALLOWED_HOSTS]


@pytest.fixture
def user(db) -> User:
    return UserFactory()


@pytest.fixture
def registry_client(settings) -> Client:
    """Test client on the flagship host with registry intake on."""
    settings.FEDERATION_REGISTRY_INTAKE_ENABLED = True
    return Client(HTTP_HOST=FEDERATION_FLAGSHIP_GATEWAY_FQDN)


def pytest_collection_modifyitems(config, items):
    """Deselect visualization tests entirely if feature is disabled."""
    if settings.VISUALIZATIONS_ENABLED:
        return

    # Remove visualization tests from collection
    deselected = []
    remaining = []

    for item in items:
        # Check if test is in visualizations module
        item_path = Path(str(item.fspath))
        if "visualizations" in item_path.parts and "tests" in item_path.parts:
            deselected.append(item)
        else:
            remaining.append(item)

    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = remaining
