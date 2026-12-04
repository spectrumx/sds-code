# Testing federation locally

Everything here runs on one machine and doesn't depend on any production site. Run commands
from `federation/` unless a step says otherwise.

| I want to test… | Do this |
|-----------------|---------|
| **The whole join**: apply, verify, approve, new site connects | [`just e2e-registry-join`](#1-test-the-whole-join) |
| **Data moving between two sites** | [Two-site lab](#2-test-data-moving-between-sites) |
| **My own site's data reaching sync** | [Publish local data](#3-publish-your-own-data) |

Set up the local site (`crc` / `sds.localhost`) first. See
[Local lab](../../docs/federation-operator-runbook.md#4-local-lab) in the operator guide.

---

## 1. Test the whole join

```bash
just e2e-registry-join
```

This starts a throwaway site, `newpeer.local`, and takes it through the full join with no
browser:

1. applies;
2. verifies;
3. checks the staff email;
4. approves, which publishes the registry;
5. waits until the new site and crc connect.

It takes 1–3 minutes and ends with `PASS` or `ERROR: …`, then cleans up after itself.

**Useful options:**

- `--no-build` reuses the existing sync image.
- `--keep` leaves newpeer running so you can look around:
    - its sync: <http://localhost:8003/sync/health>
    - the application: <http://sds.localhost/users/federation/registry/>
    - the staff email: <http://localhost:8025> (MailHog)

  Run it again without `--keep` to clean up.

**What you need first:**

- an active staff user;
- crc set up as the registry flagship;
- a gateway image that matches your code.

How to set each one up, and what to do if it fails:
[Test the full join](../../docs/federation-operator-runbook.md#test-the-full-join-just-e2e-registry-join).

---

## 2. Test data moving between sites

This lab has two sites that list each other as peers, with no registry:

- **crc** on `:8001`;
- **peer.local** on `:8002`, which has no gateway.

```bash
just deploy-local-peer-2-peer
```

```bash
just seed-peer                             # put sample documents in the peer
```

```bash
docker restart sds-federation-local-sync   # crc pulls the peer's documents
```

Check that crc now has the peer's documents. Expect `site: "peer.local"`:

```bash
curl -s 'http://localhost:9200/fed-datasets/_search' | jq '.hits.hits[]._source | {site: .site_name, name}'
```

Stop both sites with `just down-peer-2-peer`. Errors about `GATEWAY_INTERNAL_BASE_URL` in the
peer's logs are expected.

---

## 3. Publish your own data

**Before you start:**

- In the gateway's `django.env`:
    - `FEDERATION_ENABLED=true` is set;
    - `FEDERATION_SITE_NAME` and `SDS_SITE_FQDN` match `[site]` in `federation.toml`.
- Sync is running: `just up` (port 8001), or the two-site lab above.
- The gateway's capture indexes exist. Run this from `gateway/`:

  ```bash
  docker compose -f compose.local.yaml exec sds-gateway-local-app uv run manage.py init_indices
  ```

**1. Publish a dataset.** In the gateway UI, create a public, final dataset and attach any
local capture. Then, from `gateway/`, run:

```bash
docker compose -f compose.local.yaml exec sds-gateway-local-app \
  uv run manage.py publish_for_federation --dataset-uuid <dataset-uuid> --capture-uuids <capture-uuid>
```

**2. Check it reached search.** Each `site_name` should be your FQDN (`sds.localhost`),
not the short id:

```bash
curl -s 'http://localhost:9200/fed-datasets/_search' | jq '.hits.hits[]._source.site_name'
```

**3. Run the live check.** It confirms sync is healthy and the gateway's export answers.
It needs an export API key:

1. Copy the example settings. This file is gitignored; never commit keys:

   ```bash
   cp scripts/local_e2e/env.example scripts/local_e2e/.env
   ```

2. Get a key:

   ```bash
   TOKEN=$(grep '^FEDERATION_SYNC_DRF_TOKEN=' ../federation-shared.env | cut -d= -f2-)
   curl -sS http://localhost:8000/users/get-federation-sync-api-key/ -H "Authorization: Token $TOKEN" | jq -r .api_key
   ```

3. Put the key in `scripts/local_e2e/.env` as `FEDERATION_GATEWAY_API_KEY`, then run:

   ```bash
   set -a && source scripts/local_e2e/.env && set +a
   ```

   ```bash
   just verify-federation-live
   ```

To check by hand instead, compare what the gateway exports with what sync offers peers:

```bash
curl -s http://localhost:8000/api/v1/federation/export/datasets/ -H "Authorization: Api-Key: $FEDERATION_GATEWAY_API_KEY" | jq 'length'
```

```bash
curl -s http://localhost:8001/sync/api/v1/webhook/list-datasets/ | jq 'length'
```

Note the colon in `Api-Key:`.

**Optional: send a test event** to the federation event channel:

```bash
REDIS_URL=redis://localhost:<port>/0 just simulate-redis --uuid <dataset-uuid>
```

`REDIS_URL` defaults to `redis://localhost:6379/0`. The local gateway doesn't expose its Redis
(`sds-gateway-local-redis`) to your machine, so first publish its port or point `REDIS_URL`
at a Redis you can reach.

### Using real captures

Federation has no download or upload tools of its own. To copy a real capture from another
SDS host:

1. Download it with the SpectrumX SDK in `sdk/`, setting `SDS_HOST` and `SDS_SECRET_TOKEN`.
2. Upload it to your local gateway, setting `LOCAL_SDS_HOST` and `LOCAL_SDS_SECRET_TOKEN`.
   See `download_dataset` and `upload_capture` in `sdk/docs`.
3. Check the channel layout and `drf_properties.h5` match what the local gateway expects.
4. Run `publish_for_federation`.

---

## Two machines

To run the peer on a separate server with its own FQDN, see
[Two machines](../../docs/federation-operator-runbook.md#two-machines) in the operator guide.
