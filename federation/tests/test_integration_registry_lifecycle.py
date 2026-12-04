"""Registry lifecycle: approve -> publish -> mesh converges without manual peers.

Three in-process sites, configured the way ``render-site-config.sh`` renders
production:

* ``crc`` — flagship; ``[registry.publish]`` only, no consumer ``[registry]``.
* ``member`` — existing peer; static ``crc`` peer plus registry consumer.
* ``newsite`` — applicant; same shape as ``member``, running before approval.

Approval is modelled as the gateway's call to the flagship sync
``POST /internal/registry/publish`` with every approved site.
"""

from __future__ import annotations

import asyncio
from datetime import UTC
from datetime import datetime
from typing import TYPE_CHECKING

import pytest
from pydantic import AnyHttpUrl
from sds_federation.models import FederationConfig
from sds_federation.models import PeerInfo
from sds_federation.models import RegistryPolicy
from sds_federation.models import RegistryPublishPolicy
from sds_federation.models import SiteInfo
from sds_federation.models import snapshot_runtime_peers
from sds_federation.routes.internal_registry import internal_registry_router
from sds_federation.routes.well_known import well_known_router
from sds_federation.schemas.webhooks import AssetTypeEnum
from sds_federation.services.bootstrap import register_with_peers
from sds_federation.services.fed_index import FederatedAssetIndexer
from sds_federation.services.fed_index import doc_id
from sds_federation.services.site_registry import PeerSyncState
from sds_federation.services.site_registry import apply_peers
from sds_federation.services.site_registry import resolve_peers
from sds_federation.services.site_registry import run_registry_refresh
from sds_federation.testing.sample_data import TEST_DATASET_UUID
from sds_federation.testing.sample_data import sample_federated_dataset_doc

from tests.support.federation_mesh import build_federation_mesh
from tests.support.federation_mesh import close_mesh
from tests.test_registry_sign import write_ed25519_keypair

if TYPE_CHECKING:
    from collections.abc import AsyncIterator
    from collections.abc import Callable
    from pathlib import Path

    from tests.support.federation_mesh import FederationMesh
    from tests.support.federation_mesh import SyncSite

ADMIN_TOKEN = "lifecycle-admin-token"
POLL_SECS = 0.01

FLAGSHIP = ("crc", "crc.test")
MEMBER = ("member", "member.test")
NEWSITE = ("newsite", "newsite.test")

REGISTRY_URL = "http://crc-sync.test/.well-known/sds-registry"


def _sync_url(name: str) -> str:
    return f"http://{name}-sync.test/sync"


def _gateway_url(name: str) -> str:
    return f"http://{name}-gateway.test/api/v1"


def _site_info(name: str, fqdn: str) -> SiteInfo:
    return SiteInfo(
        name=name,
        fqdn=fqdn,
        display_name=name.title(),
        gateway_api_base=AnyHttpUrl(_gateway_url(name)),
        sync_service_url=AnyHttpUrl(_sync_url(name)),
    )


def _peer_info(name: str, fqdn: str) -> PeerInfo:
    return PeerInfo(
        name=name,
        fqdn=fqdn,
        display_name=name.title(),
        gateway_api_base=AnyHttpUrl(_gateway_url(name)),
        sync_service_url=AnyHttpUrl(_sync_url(name)),
    )


def _registry_site_json(name: str, fqdn: str) -> dict:
    return {
        "name": name,
        "fqdn": fqdn,
        "display_name": name.title(),
        "gateway_api_base": _gateway_url(name),
        "sync_service_url": _sync_url(name),
    }


def _flagship_config(tmp_path: Path, signing_key: Path) -> FederationConfig:
    name, fqdn = FLAGSHIP
    return FederationConfig(
        site=_site_info(name, fqdn),
        gateway_api_base=_gateway_url(name),
        sync_service_url=_sync_url(name),
        peers=[],
        registry=RegistryPolicy(
            cache_dir=str(tmp_path / name / "cache"),
            publish=RegistryPublishPolicy(
                enabled=True,
                signing_key_path=str(signing_key),
                manifest_dir=str(tmp_path / name / "publish"),
            ),
        ),
    )


def _consumer_config(
    tmp_path: Path,
    site: tuple[str, str],
    public_key: Path,
) -> FederationConfig:
    name, fqdn = site
    return FederationConfig(
        site=_site_info(name, fqdn),
        gateway_api_base=_gateway_url(name),
        sync_service_url=_sync_url(name),
        peers=[_peer_info(*FLAGSHIP)],
        registry=RegistryPolicy(
            url=AnyHttpUrl(REGISTRY_URL),
            public_key_path=str(public_key),
            cache_dir=str(tmp_path / name / "cache"),
            refresh_secs=0,
        ),
    )


@pytest.fixture
async def lifecycle_mesh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[FederationMesh]:
    monkeypatch.setenv("FEDERATION_SYNC_ADMIN_TOKEN", ADMIN_TOKEN)
    signing_key, public_key = write_ed25519_keypair(tmp_path)
    mesh = build_federation_mesh(
        configs={
            FLAGSHIP[0]: _flagship_config(tmp_path, signing_key),
            MEMBER[0]: _consumer_config(tmp_path, MEMBER, public_key),
            NEWSITE[0]: _consumer_config(tmp_path, NEWSITE, public_key),
        },
    )
    flagship = mesh.site(FLAGSHIP[0])
    # main.lifespan sets these on the root app, where internal routes live.
    flagship.app.state.config = flagship.config
    flagship.app.state.http = mesh.http
    flagship.app.state.fed_indexer = FederatedAssetIndexer(flagship.opensearch)
    flagship.app.include_router(well_known_router)
    flagship.app.include_router(internal_registry_router)
    try:
        yield mesh
    finally:
        await close_mesh(mesh)


async def _publish(mesh: FederationMesh, *sites: tuple[str, str]) -> None:
    """Gateway approve -> flagship sync internal publish (approved sites only)."""
    resp = await mesh.http.post(
        "http://crc-sync.test/internal/registry/publish",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
        json={"sites": [_registry_site_json(*site) for site in sites]},
    )
    resp.raise_for_status()


async def _start_consumer(mesh: FederationMesh, site: SyncSite) -> None:
    """Same peer resolution as ``main.lifespan`` at sync start."""
    await apply_peers(site.config, await resolve_peers(mesh.http, site.config))


def _seed_dataset(site: SyncSite) -> None:
    FederatedAssetIndexer(site.opensearch).apply_asset_event(
        event_at=datetime(2026, 6, 11, 11, 0, 0, tzinfo=UTC),
        site_name=site.config.site.fqdn,
        asset=sample_federated_dataset_doc(site_name=site.config.site.fqdn),
        asset_type=AssetTypeEnum.DATASET,
    )


def _indexed_ids(site: SyncSite) -> set[str]:
    return {call["id"] for call in site.opensearch.index_calls}


def _runtime_fqdns(site: SyncSite) -> set[str]:
    return {peer.fqdn for peer in snapshot_runtime_peers(site.config)}


async def _refresh_until(
    mesh: FederationMesh,
    done: Callable[[], bool],
    *loops: SyncSite | tuple[SyncSite, PeerSyncState],
    timeout: float = 5.0,
) -> bool:
    """Drive real ``run_registry_refresh`` loops (one per site) until ``done()``."""
    stop = asyncio.Event()
    tasks = []
    for loop in loops:
        site, state = loop if isinstance(loop, tuple) else (loop, None)
        tasks.append(
            asyncio.create_task(
                run_registry_refresh(
                    mesh.http,
                    site.config,
                    FederatedAssetIndexer(site.opensearch),
                    stop,
                    state,
                ),
            ),
        )
    try:
        for _ in range(int(timeout / POLL_SECS)):
            if done():
                return True
            await asyncio.sleep(POLL_SECS)
        return done()
    finally:
        stop.set()
        await asyncio.gather(*tasks)


async def _existing_mesh_with_new_applicant(mesh: FederationMesh) -> None:
    """Member already published; applicant's sync is up before approval."""
    await _publish(mesh, MEMBER)
    await _start_consumer(mesh, mesh.site(MEMBER[0]))
    await _start_consumer(mesh, mesh.site(NEWSITE[0]))
    _seed_dataset(mesh.site(NEWSITE[0]))


@pytest.mark.integration
async def test_member_peer_adds_newly_published_site_on_refresh(
    lifecycle_mesh: FederationMesh,
) -> None:
    mesh = lifecycle_mesh
    member = mesh.site(MEMBER[0])
    newsite = mesh.site(NEWSITE[0])
    await _existing_mesh_with_new_applicant(mesh)

    # Before approval the applicant already knows the mesh from the manifest,
    # but no member knows the applicant.
    assert _runtime_fqdns(newsite) == {FLAGSHIP[1], MEMBER[1]}
    assert NEWSITE[1] not in _runtime_fqdns(member)

    await _publish(mesh, MEMBER, NEWSITE)

    newsite_doc = doc_id(NEWSITE[1], TEST_DATASET_UUID)
    converged = await _refresh_until(
        mesh,
        lambda: newsite.registry.get(MEMBER[1]) is not None,
        member,
    )
    assert converged, "member never sent an accepted site-hello to newsite"
    assert NEWSITE[1] in _runtime_fqdns(member)
    assert newsite_doc in _indexed_ids(member)


@pytest.mark.integration
async def test_flagship_adds_newly_published_site_without_manual_peers(
    lifecycle_mesh: FederationMesh,
) -> None:
    """Flagship has no consumer [registry]; publish itself must update its peers."""
    mesh = lifecycle_mesh
    flagship = mesh.site(FLAGSHIP[0])
    newsite = mesh.site(NEWSITE[0])
    await _existing_mesh_with_new_applicant(mesh)
    assert NEWSITE[1] not in _runtime_fqdns(flagship)

    await _publish(mesh, MEMBER, NEWSITE)

    assert NEWSITE[1] in _runtime_fqdns(flagship), (
        "flagship runtime peers missing newly published site"
    )
    assert newsite.registry.get(FLAGSHIP[1]) is not None, (
        "flagship never sent site-hello to newly published site"
    )
    assert doc_id(NEWSITE[1], TEST_DATASET_UUID) in _indexed_ids(flagship), (
        "flagship never indexed newly published site's datasets"
    )


@pytest.mark.integration
async def test_flagship_dry_run_publish_leaves_peers_unchanged(
    lifecycle_mesh: FederationMesh,
) -> None:
    mesh = lifecycle_mesh
    flagship = mesh.site(FLAGSHIP[0])
    resp = await mesh.http.post(
        "http://crc-sync.test/internal/registry/publish",
        headers={"Authorization": f"Bearer {ADMIN_TOKEN}"},
        json={
            "sites": [_registry_site_json(*NEWSITE)],
            "dry_run": True,
        },
    )
    resp.raise_for_status()
    assert _runtime_fqdns(flagship) == set()


async def _startup_peer_fqdns(mesh: FederationMesh, site: SyncSite) -> set[str]:
    """Peers a freshly started sync for ``site`` would hold (same disk state)."""
    restarted = site.config.model_copy(
        update={"peers": list(site.config.static_peers)},
        deep=True,
    )
    await apply_peers(restarted, await resolve_peers(mesh.http, restarted))
    return {peer.fqdn for peer in snapshot_runtime_peers(restarted)}


@pytest.mark.integration
async def test_flagship_restart_keeps_published_peers(
    lifecycle_mesh: FederationMesh,
) -> None:
    """Publish-time peers are in memory; restart must rebuild them from disk."""
    mesh = lifecycle_mesh
    flagship = mesh.site(FLAGSHIP[0])

    # Nothing published yet: static federation.toml peers only (none here).
    assert await _startup_peer_fqdns(mesh, flagship) == set()

    await _publish(mesh, MEMBER, NEWSITE)

    assert await _startup_peer_fqdns(mesh, flagship) == {MEMBER[1], NEWSITE[1]}


def _sync_host(site: SyncSite) -> str:
    return str(site.config.sync_service_url).split("/")[2]


@pytest.mark.integration
async def test_new_peer_reconnects_once_it_sees_itself_published(
    lifecycle_mesh: FederationMesh,
) -> None:
    """Startup site-hellos are refused before approval; publication retries them."""
    mesh = lifecycle_mesh
    flagship = mesh.site(FLAGSHIP[0])
    member = mesh.site(MEMBER[0])
    newsite = mesh.site(NEWSITE[0])
    await _existing_mesh_with_new_applicant(mesh)

    # Same as main.lifespan: startup hellos, before anyone knows newsite (403s).
    refused = await register_with_peers(mesh.http, newsite.config)
    assert refused == {FLAGSHIP[1], MEMBER[1]}
    newsite_sync = PeerSyncState(pending=refused, self_listed=False)

    await _publish(mesh, MEMBER, NEWSITE)

    converged = await _refresh_until(
        mesh,
        lambda: (
            flagship.registry.get(NEWSITE[1]) is not None
            and member.registry.get(NEWSITE[1]) is not None
            and not newsite_sync.pending
        ),
        (newsite, newsite_sync),
        member,
    )
    assert converged, f"newsite still pending: {sorted(newsite_sync.pending)}"
    assert newsite_sync.self_listed is True


@pytest.mark.integration
async def test_refresh_retries_peer_that_was_unreachable_when_added(
    lifecycle_mesh: FederationMesh,
) -> None:
    """A failed bootstrap is retried on the next refresh, not only on restart."""
    mesh = lifecycle_mesh
    member = mesh.site(MEMBER[0])
    newsite = mesh.site(NEWSITE[0])
    await _existing_mesh_with_new_applicant(mesh)
    await _publish(mesh, MEMBER, NEWSITE)

    newsite_app = mesh.sync_apps_by_host.pop(_sync_host(newsite))
    member_sync = PeerSyncState(self_listed=True)
    added_while_down = await _refresh_until(
        mesh,
        lambda: NEWSITE[1] in member_sync.pending,
        (member, member_sync),
    )
    assert added_while_down, "member never tried (and failed) to sync newsite"
    assert NEWSITE[1] in _runtime_fqdns(member)

    mesh.sync_apps_by_host[_sync_host(newsite)] = newsite_app
    newsite_doc = doc_id(NEWSITE[1], TEST_DATASET_UUID)
    recovered = await _refresh_until(
        mesh,
        lambda: newsite_doc in _indexed_ids(member) and not member_sync.pending,
        (member, member_sync),
    )
    assert recovered, "member never retried newsite after it came back"
