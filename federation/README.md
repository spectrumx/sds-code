# SDS Federation

Federation lets SDS sites find each other's **public datasets and captures**. Each site
runs a small **sync** service next to its gateway. Sync copies other sites' public
metadata into local search. It never copies the files themselves.

Sites join through a **signed registry** run by the flagship site, **sds.crc.nd.edu**.
A new site applies once and staff approve it. After that, every site adds the new one
automatically. Nobody edits peer lists by hand.

---

## Start here

| I want to… | Go to |
|------------|-------|
| **Join my site to the federation** | [Join a site](docs/federation-operator-runbook.md#1-join-a-site). In short: `cd federation && just federation-init --wait` |
| **Approve applications** (flagship staff) | [Approve applications](docs/federation-operator-runbook.md#2-approve-applications-staff) |
| **Set up the flagship** | [Set up the flagship](docs/federation-operator-runbook.md#3-set-up-the-flagship) |
| **Develop or test locally** | [Local lab](docs/federation-operator-runbook.md#4-local-lab). The full join test is [`just e2e-registry-join`](docs/federation-operator-runbook.md#test-the-full-join-just-e2e-registry-join) |
| **Fix something** | [Troubleshooting](docs/federation-operator-runbook.md#6-troubleshooting) |

All commands run from this `federation/` directory. List them with `just --list`.

---

## How sync works

When sync starts, it:

1. creates its search indexes (`fed-datasets`, `fed-captures`);
2. gets an API key from its own gateway and pulls the site's public metadata;
3. pulls each peer's public metadata;
4. says hello to each peer, so peers send it future updates;
5. listens for changes and passes them on to peers.

Set `FEDERATION_BOOTSTRAP_ON_START=false` to skip steps 2–4.

**Where sync is reachable:**

- In production, peers reach sync over HTTPS at `https://<your-fqdn>/sync`, for example
  `https://sds.crc.nd.edu/sync/health`. Traefik routes it, and the `/sync` prefix is kept.
- On a local machine it's `http://localhost:8001/sync`.

---

## Site identity

Every site has two names. Mixing them up is the most common setup mistake.

| Name | Example | Set in | Used for |
|------|---------|--------|----------|
| **Site id** (short) | `crc` | `FEDERATION_SITE_NAME`, `[site].name` in `federation.toml` | Event channel `federation:events:<id>`, registry entries |
| **FQDN** | `sds.crc.nd.edu` | `SDS_SITE_FQDN`, `[site].fqdn` | The `site_name` field in search documents, peer lookups, Traefik routing |

Search documents always store the **FQDN**, never the short id. The local lab uses
`crc` / `sds.localhost`, and its test peer uses `peer` / `peer.local`.

**Config files** (all gitignored):

- `federation.toml`: this site and its peers;
- `site.env`: production settings, written by onboarding;
- `../federation-shared.env`: secrets shared by the gateway and sync.

The gateway also needs `FEDERATION_ENABLED=true` in its `django.env`.

---

## Auth

| Secret | Where it lives | What it's for |
|--------|----------------|---------------|
| `FEDERATION_SYNC_DRF_TOKEN` | `federation-shared.env`, loaded into the gateway DB by `init_federation_sync_token` | Lets sync request its export API key (40 characters) |
| `FEDERATION_SYNC_SERVER_API_KEY` | Created by sync at startup. Leave it empty in `federation-shared.env` | Sync reads the gateway's `/federation/export/*` |
| `FEDERATION_SYNC_ADMIN_TOKEN` | `federation-shared.env` | The gateway calls sync's internal registry API (flagship only) |

There is **no** `create_federation_sync_api_key` command.

---

## Check that it works

Use `localhost:8001` locally, or `https://<fqdn>` in production.

**Sync is healthy.** The response should contain `"status":"ok"`:

```bash
curl -sS http://localhost:8001/sync/health | jq .
```

**Sync has this site's data.** This counts the datasets this site offers to peers:

```bash
curl -s http://localhost:8001/sync/api/v1/webhook/list-datasets/ | jq 'length'
```

**Search documents use the FQDN.** Each `site_name` should be an FQDN, not a short id:

```bash
curl -s 'http://localhost:9200/fed-datasets/_search' | jq '.hits.hits[]._source.site_name'
```

**To publish a test dataset**, run this from `gateway/`:

```bash
docker compose -f compose.local.yaml exec sds-gateway-local-app \
  python manage.py publish_for_federation --dataset-uuid <uuid> --capture-uuids <uuid>
```

---

## Tests

```bash
just test               # everything
just test-regression
just test-integration
```
