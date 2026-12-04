from __future__ import annotations

import asyncio
import json
from contextlib import suppress
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path
from typing import TYPE_CHECKING

import httpx
from cryptography.exceptions import InvalidSignature
from loguru import logger

from sds_federation.models import PeerInfo
from sds_federation.models import snapshot_runtime_peers
from sds_federation.schemas.registry import REGISTRY_SCHEMA_VERSION
from sds_federation.schemas.registry import RegistryManifest
from sds_federation.schemas.registry import RegistrySite
from sds_federation.services.bootstrap import sync_with_peer
from sds_federation.services.registry_publish import read_published_manifest_bytes
from sds_federation.services.registry_sign import MANIFEST_FILENAME
from sds_federation.services.registry_sign import SERIAL_FILENAME
from sds_federation.services.registry_sign import SIGNATURE_FILENAME
from sds_federation.services.registry_sign import RegistrySignError
from sds_federation.services.registry_sign import atomic_write_bytes
from sds_federation.services.registry_sign import decode_signature_from_well_known
from sds_federation.services.registry_sign import encode_signature_for_well_known
from sds_federation.services.registry_sign import load_verifying_public_key

if TYPE_CHECKING:
    from datetime import datetime

    from sds_federation.models import FederationConfig
    from sds_federation.models import RegistryPolicy
    from sds_federation.services.fed_index import FederatedAssetIndexer


class RegistryTrustError(Exception):
    """Manifest failed signature, freshness, or rollback checks."""


def _verify(policy: RegistryPolicy, payload: bytes, signature: bytes) -> None:
    try:
        public_key = load_verifying_public_key(policy.public_key_path)
    except RegistrySignError as exc:
        raise RegistryTrustError(str(exc)) from exc
    try:
        public_key.verify(signature, payload)
    except InvalidSignature as exc:
        msg = "registry signature verification failed"
        raise RegistryTrustError(msg) from exc


def _decode_signature(raw: bytes) -> bytes:
    try:
        return decode_signature_from_well_known(raw)
    except RegistrySignError as exc:
        raise RegistryTrustError(str(exc)) from exc


def _last_serial(policy: RegistryPolicy) -> int:
    path = Path(policy.cache_dir) / SERIAL_FILENAME
    if not path.is_file():
        return -1
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return -1


def _cached_manifest_payload(policy: RegistryPolicy) -> bytes | None:
    path = Path(policy.cache_dir) / MANIFEST_FILENAME
    if not path.is_file():
        return None
    return path.read_bytes()


def _accept(
    policy: RegistryPolicy,
    payload: bytes,
    signature: bytes,
    *,
    now: datetime | None = None,
) -> RegistryManifest:
    """Verify signature, schema, freshness, and serial monotonicity."""
    _verify(policy, payload, signature)
    manifest = RegistryManifest.model_validate(json.loads(payload))
    if manifest.schema_version != REGISTRY_SCHEMA_VERSION:
        msg = (
            f"registry schema_version {manifest.schema_version} != "
            f"{REGISTRY_SCHEMA_VERSION}"
        )
        raise RegistryTrustError(msg)
    if manifest.is_expired(now=now):
        msg = f"registry manifest expired at {manifest.expires_at.isoformat()}"
        raise RegistryTrustError(msg)
    last = _last_serial(policy)
    if manifest.serial < last:
        msg = f"registry serial {manifest.serial} older than accepted {last}"
        raise RegistryTrustError(msg)
    if manifest.serial == last:
        previous = _cached_manifest_payload(policy)
        if previous is not None and previous != payload:
            msg = (
                f"registry serial {manifest.serial} reused with "
                "different manifest bytes"
            )
            raise RegistryTrustError(msg)
    return manifest


def _cache(
    policy: RegistryPolicy, payload: bytes, signature: bytes, serial: int
) -> None:
    """Persist manifest bytes and base64-encoded Ed25519 signature (gateway .sig)."""
    cache_dir = Path(policy.cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(cache_dir / MANIFEST_FILENAME, payload)
    atomic_write_bytes(
        cache_dir / SIGNATURE_FILENAME, encode_signature_for_well_known(signature)
    )
    atomic_write_bytes(cache_dir / SERIAL_FILENAME, str(serial).encode("utf-8"))


def load_cached_manifest(policy: RegistryPolicy) -> RegistryManifest | None:
    """Last-known-good manifest, still subject to signature and expiry checks."""
    cache_dir = Path(policy.cache_dir)
    payload_path = cache_dir / MANIFEST_FILENAME
    signature_path = cache_dir / SIGNATURE_FILENAME
    if not (payload_path.is_file() and signature_path.is_file()):
        return None
    try:
        return _accept(
            policy,
            payload_path.read_bytes(),
            _decode_signature(signature_path.read_bytes()),
        )
    except (RegistryTrustError, ValueError) as exc:
        logger.error("cached registry manifest rejected: {}", exc)
        return None


async def fetch_manifest(
    http: httpx.AsyncClient,
    policy: RegistryPolicy,
) -> RegistryManifest:
    base = str(policy.url).rstrip("/")
    manifest_resp = await http.get(f"{base}/{MANIFEST_FILENAME}")
    sig_resp = await http.get(f"{base}/{SIGNATURE_FILENAME}")
    payload = manifest_resp.raise_for_status().content
    signature = _decode_signature(sig_resp.raise_for_status().content)
    manifest = _accept(policy, payload, signature)
    _cache(policy, payload, signature, manifest.serial)
    return manifest


def _peer_from_site(site: RegistrySite, policy: RegistryPolicy) -> PeerInfo:
    ca_path = ""
    if site.ca_cert_file:
        # Basename only: the manifest must not be able to select host paths.
        candidate = Path(policy.certs_dir) / Path(site.ca_cert_file).name
        if candidate.is_file():
            ca_path = str(candidate)
        else:
            logger.warning("registry CA for {} not found at {}", site.name, candidate)
    return PeerInfo(
        name=site.name,
        fqdn=site.fqdn,
        display_name=site.display_name,
        gateway_api_base=site.gateway_api_base,
        sync_service_url=site.sync_service_url,
        ca_cert_path=ca_path,
    )


def _static_peers(config: FederationConfig) -> list[PeerInfo]:
    return list(config.static_peers)


def merge_peers(
    config: FederationConfig,
    manifest: RegistryManifest,
) -> list[PeerInfo]:
    """Static peers pinned by the operator, plus active registry sites."""
    policy = config.registry
    denied = set(policy.deny)
    static_by_fqdn = {peer.fqdn: peer for peer in _static_peers(config)}
    merged = dict(static_by_fqdn)
    for site in manifest.active_sites():
        if site.fqdn == config.site.fqdn or site.name == config.site.name:
            continue
        if site.fqdn in denied or site.name in denied:
            logger.info("registry site {} skipped by local deny list", site.fqdn)
            continue
        if site.fqdn in static_by_fqdn:
            continue
        merged[site.fqdn] = _peer_from_site(site, policy)
    return list(merged.values())


def load_own_published_manifest(config: FederationConfig) -> RegistryManifest | None:
    """Publisher side: the manifest this site last signed, read from local disk.

    Used even when expired: it is still this site's list of approved peers, and
    consumers enforce expiry on their own copies. Expiry is logged so an operator
    re-publishes.
    """
    if not config.registry.publish.enabled:
        return None
    try:
        payload = read_published_manifest_bytes(config)
        if payload is None:
            return None
        manifest = RegistryManifest.model_validate(json.loads(payload))
    except (OSError, RegistrySignError, ValueError) as exc:
        logger.error("own published registry manifest unreadable: {}", exc)
        return None
    if manifest.is_expired():
        logger.warning(
            "own published registry manifest serial {} expired at {}; re-publish",
            manifest.serial,
            manifest.expires_at.isoformat(),
        )
    return manifest


@dataclass
class PeerSyncState:
    """Shared by startup, the refresh loop, and publish: what still needs syncing."""

    # Peer FQDNs whose sync-list pull or site-hello has not yet succeeded.
    pending: set[str] = field(default_factory=set)
    # Whether the last trusted manifest listed this site.
    self_listed: bool = False


def manifest_lists_site(
    manifest: RegistryManifest | None,
    config: FederationConfig,
) -> bool:
    if manifest is None:
        return False
    return any(site.fqdn == config.site.fqdn for site in manifest.active_sites())


async def resolve_registry(
    http: httpx.AsyncClient,
    config: FederationConfig,
) -> tuple[list[PeerInfo], RegistryManifest | None]:
    """Peer set for this cycle, plus the manifest it came from (None: static).

    Publisher: its own signed manifest. Consumer: registry when trusted.
    Otherwise (or when nothing is published yet): static config.
    """
    policy = config.registry
    own = load_own_published_manifest(config)
    if own is not None:
        logger.info("using own published registry manifest serial {}", own.serial)
        return merge_peers(config, own), own
    if not policy.url or not policy.public_key_path:
        return _static_peers(config), None
    try:
        manifest = await fetch_manifest(http, policy)
    except (httpx.HTTPError, RegistryTrustError, ValueError) as exc:
        logger.error("registry fetch failed: {}", exc)
        manifest = load_cached_manifest(policy)
        if manifest is None:
            if policy.required:
                msg = "no trusted registry manifest and registry.required=true"
                raise RegistryTrustError(msg) from exc
            logger.warning("continuing with static federation.toml peers only")
            return _static_peers(config), None
        logger.info("using cached registry manifest serial {}", manifest.serial)
    return merge_peers(config, manifest), manifest


async def resolve_peers(
    http: httpx.AsyncClient,
    config: FederationConfig,
) -> list[PeerInfo]:
    """Peer set for this cycle (see :func:`resolve_registry`)."""
    peers, _manifest = await resolve_registry(http, config)
    return peers


async def apply_peers(
    config: FederationConfig, peers: list[PeerInfo]
) -> list[PeerInfo]:
    """Replace runtime peers atomically (new list object) for config holders."""
    known = {peer.fqdn for peer in snapshot_runtime_peers(config)}
    config.peers = list(peers)
    return [peer for peer in peers if peer.fqdn not in known]


async def connect_peers(
    http: httpx.AsyncClient,
    config: FederationConfig,
    indexer: FederatedAssetIndexer,
    peers: list[PeerInfo],
    state: PeerSyncState | None = None,
) -> None:
    """Pull each peer's sync list, then announce ourselves; track what failed."""
    for peer in peers:
        ok = await sync_with_peer(http, peer, indexer, config)
        if state is None:
            continue
        if ok:
            state.pending.discard(peer.fqdn)
        else:
            logger.info("peer {} not fully synced; will retry on refresh", peer.fqdn)
            state.pending.add(peer.fqdn)


def _log_added(peers: list[PeerInfo]) -> None:
    for peer in peers:
        logger.info("registry added peer {} ({})", peer.name, peer.fqdn)


async def apply_published_manifest(
    http: httpx.AsyncClient,
    config: FederationConfig,
    indexer: FederatedAssetIndexer,
    payload: bytes,
    state: PeerSyncState | None = None,
) -> list[PeerInfo]:
    """Publisher side: adopt the manifest this site just signed as its peer set.

    The flagship has no consumer ``[registry]`` (it would poll itself), so without
    this it never learns about sites it publishes. Signature checks are skipped:
    the bytes come from our own signing step, not the network.
    """
    manifest = RegistryManifest.model_validate(json.loads(payload))
    new_peers = await apply_peers(config, merge_peers(config, manifest))
    _log_added(new_peers)
    await connect_peers(http, config, indexer, new_peers, state)
    return new_peers


async def _refresh_once(
    http: httpx.AsyncClient,
    config: FederationConfig,
    indexer: FederatedAssetIndexer,
    state: PeerSyncState,
) -> None:
    try:
        peers, manifest = await resolve_registry(http, config)
    except RegistryTrustError as exc:
        logger.error("registry refresh rejected: {}", exc)
        return
    new_peers = await apply_peers(config, peers)
    _log_added(new_peers)
    current = {peer.fqdn for peer in peers}
    if manifest is not None:
        listed = manifest_lists_site(manifest, config)
        if listed and not state.self_listed:
            logger.info(
                "this site ({}) is now published in the registry; "
                "reconnecting to all {} peer(s)",
                config.site.fqdn,
                len(peers),
            )
            # Startup site-hellos were refused (403) before peers knew us.
            state.pending |= current
        state.self_listed = listed
    state.pending &= current
    new_fqdns = {peer.fqdn for peer in new_peers}
    retry = [p for p in peers if p.fqdn in state.pending and p.fqdn not in new_fqdns]
    await connect_peers(http, config, indexer, [*new_peers, *retry], state)


async def run_registry_refresh(
    http: httpx.AsyncClient,
    config: FederationConfig,
    indexer: FederatedAssetIndexer,
    stop: asyncio.Event,
    state: PeerSyncState | None = None,
) -> None:
    """Every ``refresh_secs``: re-resolve peers, sync new ones, retry failures."""
    policy = config.registry
    if not policy.url and not policy.publish.enabled:
        return
    state = state if state is not None else PeerSyncState()
    while not stop.is_set():
        with suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=policy.refresh_secs)
        if stop.is_set():
            return
        await _refresh_once(http, config, indexer, state)
