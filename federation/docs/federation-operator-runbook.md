# Federation operator guide

How to join a site to the SDS federation, approve new sites, run the flagship, and test
it all locally. For what federation is, see the [federation README](../README.md).

Run every command from the `federation/` directory unless a step says otherwise.

## Terms used here

| Term | Meaning |
|------|---------|
| **Flagship** | `sds.crc.nd.edu`. It reviews applications and signs the registry |
| **Registry** | The flagship's signed list of member sites. Every site polls it to find its peers |
| **Sync** | The federation service each site runs next to its gateway |
| **Applicant** | A site asking to join |
| **Site id / FQDN** | A site's short name (`crc`) and its hostname (`sds.crc.nd.edu`). See [Site identity](../README.md#site-identity) |

**Contents**

1. [Join a site](#1-join-a-site)
2. [Approve applications (staff)](#2-approve-applications-staff)
3. [Set up the flagship](#3-set-up-the-flagship)
4. [Local lab](#4-local-lab)
5. [Commands](#5-commands)
6. [Troubleshooting](#6-troubleshooting)
7. [How it works](#7-how-it-works)
8. [Settings reference](#8-settings-reference)

---

## 1. Join a site

### Before you start

- **Docker** and **`just`** are installed.
- **DNS:** your FQDN has A/AAAA records pointing to this host, and ports 80 and 443 are open
  so Let's Encrypt can issue certificates.
- **Traefik is running:** `cd network && just up`.
- **Gateway is running**, with secrets created:

  ```bash
  cd gateway
  ```

  ```bash
  ./scripts/generate-secrets.sh production && just up
  ```

- **A flagship account:** you can sign in on `sds.crc.nd.edu`.

### One command (recommended)

```bash
just federation-init --wait
```

It walks you through four steps:

1. **Configure this site.** It asks for:
   - your FQDN;
   - a short site id;
   - a display name.

   Then it writes the config and starts sync. Skip this with `--skip-onboard` if the site is
   already set up.
2. **Apply.** A browser window opens on `sds.crc.nd.edu` with your details filled in. Submit
   the form. The next page shows a **verification token** once only, so copy it. With
   `--no-browser`, the URL is printed instead.
3. **Paste the token.** Your input is hidden. The token is saved to `site.env`, sync restarts
   to serve it, and a preflight check runs.
4. **Click Verify domain** on the application page. Staff are emailed to approve.

With `--wait`, the command then waits until your site is published. To wait later instead,
run `just federation-init --wait-only`.

**After approval you don't need to do anything.** Your site and every member site add each
other from the registry on their next refresh, which defaults to every 15 minutes. To follow
it:

```bash
docker logs sds-federation-prod-sync 2>&1 | grep -i registry
```

**Unattended runs:** set `FEDERATION_NONINTERACTIVE=1`, which makes every prompt take its
default, and `FEDERATION_REGISTRY_CHALLENGE_TOKEN=<token>`.

### Step by step

Use this if you'd rather run each part yourself, or if `federation-init` stopped partway.

#### 1. Configure and start sync

```bash
SDS_ENV=production just federation-onboard
```

The wizard:

- asks for your FQDN, site id, display name, bootstrap peer (`sds.crc.nd.edu`) and an
  optional CA file;
- writes `site.env`, `federation.toml`, the federation block in the gateway's `django.env`,
  and a Traefik route if needed;
- checks the config, creates secrets, builds and starts sync, and waits until it's healthy.

It checks health on `http://127.0.0.1:8001/sync/health`, not your public URL, so the first
start doesn't depend on TLS. To skip the prompts, export the answers first:

```bash
export SDS_SITE_FQDN=your-site.example.edu
export SDS_SITE_NAME=your-site
export SDS_SITE_DISPLAY_NAME="Your Site"
export FEDERATION_PEER_FQDN=sds.crc.nd.edu
# optional: export FEDERATION_PEER_CA_PATH=/path/to/ca.pem
SDS_ENV=production just federation-onboard
```

#### 2. Check you're ready to apply

```bash
SDS_ENV=production just federation-preflight-apply
```

It prints the exact FQDN to use on the application form:

```text
Registry application FQDN (use exactly): <SDS_SITE_FQDN>
```

#### 3. Apply

On `sds.crc.nd.edu`, go to **Federation registry** (`/users/federation/registry/`)
→ **New application**. The FQDN must match this site's `SDS_SITE_FQDN` exactly. Copy the
verification token, which is shown only once.

#### 4. Set the token

```bash
just federation-join-registry --site-env
```

It asks for the token, saves it, restarts sync and runs the preflight. To rerun only the
preflight, add `--preflight`. Check that sync is serving the token:

```bash
curl -sS "https://<your-fqdn>/.well-known/sds-federation.json" | jq '{fqdn, registry_challenge}'
```

Where the token is saved depends on how the site is deployed:

| Deployment | Token saved in | Container restarted |
|------------|----------------|---------------------|
| Production | `site.env` | production sync |
| Sync-only peer | `.env.peer` (`--env-file .env.peer`) | `compose.peer.*.yaml` sync |
| Local lab | `.env.local` (`--env-file .env.local`) | `compose.local.yaml` sync |

With `--env-file` or `--no-recreate`, the token is only saved, and the restart command is
printed for you to run.

**5. Click Verify domain** on the application page. The status becomes `pending_approval`
and staff are emailed.

### Other setup tasks

- **Regenerate config without restarting anything:** set the `SDS_SITE_*` variables, then run
  `SDS_ENV=production just federation-render-config`. Add `RENDER_TRAEFIK_SYNC=0` to skip
  the Traefik route.
- **Check the config:** run `just federation-doctor`. Add `FEDERATION_DOCTOR_SKIP_DNS=1` or
  `FEDERATION_DOCTOR_SKIP_DB=1` to skip those checks.
- **Registry key:** onboarding fetches the flagship's public key for you. To fetch it again,
  run `just federation-fetch-registry-pubkey`. To pin it, set
  `FEDERATION_REGISTRY_PUBKEY_FINGERPRINT` in `site.env`.
- **Add a peer by hand.** Only do this for a site that isn't in the registry:

  ```bash
  # Read the details from the peer's gateway:
  SDS_ENV=production just federation-add-peer --fqdn peer.example.edu --discover
  ```

  ```bash
  # Or give them yourself:
  SDS_ENV=production just federation-add-peer \
    --name peer-id --fqdn peer.example.edu \
    --sync-url https://peer.example.edu/sync/ \
    --gateway-api-base https://peer.example.edu/api/v1
  ```

  Add `--ca-cert-path` for a peer with a private CA. The file must be in `federation/certs/`.
  The other site has to add you the same way.
- **Set up production by hand** (for debugging):
  1. Copy `site.example.env` to `site.env`.
  2. Copy `federation.example.toml` to `federation.toml`.
  3. Make `[site]` match the gateway's `django.env`.
  4. Run `init_federation_sync_token` in `sds-gateway-prod-app`.
  5. Run `SDS_ENV=production just build && just up`.

  Check it with `curl -sS https://<fqdn>/sync/health | jq .`, which should show
  `"status":"ok"`.

---

## 2. Approve applications (staff)

You need a staff account on the flagship gateway. Applications are listed at
`/users/federation/registry/`.

| Status | What it means | What to do |
|--------|---------------|------------|
| `pending_verification` | The applicant hasn't verified their domain yet | Nothing |
| `pending_approval` | The domain is verified, and you were emailed | **Approve** (you can change the site id) or **Reject** |
| `approved` | Approved, but publishing failed | Fix the cause (see below), then click **Publish registry** |
| `published` | In the signed registry | Nothing |
| `verification_failed` | The applicant's last verify failed. The reason is on the application page | Nothing. The applicant fixes it and verifies again |
| `rejected` / `withdrawn` | Closed by staff, or by the applicant | Nothing |

**Approve publishes the registry automatically.** It signs a new registry containing every
approved site, marks the site `published`, and emails the applicant.

Leave **CA cert file** and **client cert fingerprints** blank unless the applicant uses a
private certificate authority for HTTPS.

### After approving

1. **The application page** shows `published` and a registry serial number. If the message
   says `Registry publish failed:`, the site stays `approved`. See step 4.
2. **The registry lists the site:**

   ```bash
   curl -sS https://sds.crc.nd.edu/.well-known/sds-registry/sites.json | jq '.sites[] | {name, fqdn}'
   ```

3. **The site joins on its own.** The flagship adds it right away. Other sites add it on their
   next registry refresh. The new site reconnects to all its peers as soon as it sees itself
   in the registry.
4. **If publishing failed,** check these on the flagship:
   - the `[registry.publish]` block in `federation.toml`;
   - `secrets/registry/sign.pem`;
   - the gateway's `FEDERATION_SYNC_INTERNAL_URL`;
   - `FEDERATION_SYNC_ADMIN_TOKEN` in `federation-shared.env`.

   Then click **Publish registry** on the list page.

**Emergency publish, bypassing the gateway:** run `sds-federation-registry publish` inside
flagship sync. After that, update the application statuses in the database by hand.

---

## 3. Set up the flagship

Only `sds.crc.nd.edu` (and the QA host `sds-dev.crc.nd.edu`) does this. Traefik, the gateway
and sync must already be running.

### Gateway

In `gateway/.envs/<env>/django.env`:

| Setting | Value |
|---------|-------|
| `SDS_SITE_FQDN` | `sds.crc.nd.edu` |
| `FEDERATION_REGISTRY_INTAKE_ENABLED` | `true`. The application pages only appear when the request's host is `sds.crc.nd.edu` or `sds-dev.crc.nd.edu`. These hosts are fixed in code and can't be changed through the environment |
| `FEDERATION_SYNC_INTERNAL_URL` | The sync URL on the Docker network, for example `http://sds-federation-prod-sync:8000` |
| `FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS` | Optional, comma-separated. Who is emailed when an application is verified. If unset, all active staff are emailed, or `ADMINS` if there are none |
| `FEDERATION_REGISTRY_PREFLIGHT_PUBLISH_HEALTH` | Optional, default `false`. Warns at publish time if an applicant's sync is unhealthy |

`FEDERATION_SYNC_ADMIN_TOKEN` goes in the repo-root `federation-shared.env`, which both the
gateway and sync read. Emails need the Celery worker and outgoing mail configured.

### Sync

1. **Create the signing key and publish its public half:**

   ```bash
   uv run sds-federation-registry keygen --out-dir secrets/registry
   ```

   ```bash
   cp secrets/registry/registry.pub.pem certs/sds-registry.pub.pem
   ```

   Keep `sign.pem` private: mode `600`, never committed. Sync serves the public key to
   other sites.
2. **Turn on publishing.** Set `FEDERATION_REGISTRY_PUBLISH_ENABLED=true` in `site.env` and
   run onboarding or `render-config`. Or add this to `federation.toml` yourself:

   ```toml
   [registry.publish]
   enabled = true
   signing_key_path = "/etc/sds/secrets/registry/sign.pem"
   manifest_dir = "/var/lib/sds/registry-publish"
   ```

   Keep `manifest_dir` on a named Docker volume so the registry survives restarts.
3. **Print the fingerprint** and share it, so sites can pin the key:

   ```bash
   uv run sds-federation-registry fingerprint --public-key-path certs/sds-registry.pub.pem
   ```

4. **Route the public paths.** Traefik sends `/.well-known/sds-federation.json` and
   `/.well-known/sds-registry/*` on the flagship host to sync. Traefik must **not** expose
   `/internal/*`.
5. **Check it:**

   ```bash
   FEDERATION_DOCTOR_CHECK=registry ./scripts/bin/federation-doctor.sh
   ```

More on the key files: [secrets/registry/README.md](../secrets/registry/README.md).

---

## 4. Local lab

Everything runs on one machine. On the lab's sync URLs (`http://localhost:8001`, `:8002`,
`:8003`), sync is reached directly rather than through Traefik.

### Set up the local site (crc)

**With the wizard:**

```bash
cd gateway
```

```bash
./scripts/generate-secrets.sh local && just up
```

```bash
cd ../federation
```

```bash
SDS_ENV=local just federation-onboard
```

This sets up `crc` / `sds.localhost`. Sync advertises itself to other containers as
`http://sds-federation-local-sync:8000/sync`, and you reach it at `http://localhost:8001/sync`.

**By hand:**

1. In `gateway/.envs/local/django.env`, set:
   - `FEDERATION_ENABLED=true`
   - `FEDERATION_SITE_NAME=crc`
   - `SDS_SITE_FQDN=sds.localhost`
   - `FEDERATION_SYNC_HEALTH_URL=http://sds-federation-local-sync:8000/sync/health`
   - `FEDERATION_SYNC_USER_EMAIL=federation-sync@internal.local`
2. Start the gateway and create the sync token:

   ```bash
   cd gateway
   ```

   ```bash
   ./scripts/generate-secrets.sh local && just up
   ```

   ```bash
   docker compose -f compose.local.yaml exec sds-gateway-local-app uv run manage.py init_federation_sync_token
   ```

3. Configure and start sync:

   ```bash
   cd ../federation
   ```

   ```bash
   cp federation.example.toml federation.toml   # make [site] match the gateway
   ```

   ```bash
   just build && just up
   ```

4. Check it with `curl -s http://localhost:8001/sync/health | jq .`.

Leave `FEDERATION_SYNC_SERVER_API_KEY` empty in `federation-shared.env`, so sync creates its
own key. If the gateway starts before sync, set `FEDERATION_SKIP_SYNC_HEALTH_PROBE=true`.

To make the local site the registry **flagship**, add the `[registry.publish]` block and
signing key from [§3](#sync), using `.env.local` in place of `site.env`. The registry pages
are at `http://sds.localhost/users/federation/registry/`. They need Django `DEBUG` on.

### Test the full join: `just e2e-registry-join`

This runs the whole join with no browser: application, verify, staff email, approve,
publish, and the new site connecting to crc.

**You need:**

- the gateway stack running;
- an active staff user. If you have none, create one with:

  ```bash
  cd gateway
  ```

  ```bash
  just dc exec sds-gateway-local-app uv run manage.py createsuperuser
  ```

- crc set up as the flagship: `[registry.publish]` in `federation.toml` and
  `secrets/registry/sign.pem`;
- a gateway image that matches your code. After changing gateway code, rebuild it:

  ```bash
  cd gateway
  ```

  ```bash
  just build sds-gateway-local-app && just dc up -d --force-recreate --no-deps sds-gateway-local-app celery-worker celery-beat
  ```

**Run it:**

```bash
just e2e-registry-join
```

Add `--no-build` to reuse the existing sync image. It takes 1–3 minutes and ends with
`PASS` or `ERROR: …`.

**What it does:**

1. Starts a third site, `newpeer.local`, with sync on `:8003`. That site knows only crc and
   polls crc's registry every 5 seconds.
2. Creates the application and gets the token.
3. Saves the token with `set-registry-challenge.sh` and restarts newpeer.
4. Verifies the domain. crc fetches newpeer's token over the Docker network.
5. Looks in MailHog (`http://localhost:8025`) for the staff email. If the email is missing,
   it only warns.
6. Approves, which publishes the registry.
7. Waits until crc adds newpeer, newpeer sees itself in the registry, and both sites accept
   each other.

When it finishes, it removes the application, republishes the registry and stops newpeer.
To look around first, run it with `--keep`. Run it again without `--keep` to clean up.

If it fails, it prints the last log lines from the container it was waiting on. Read more
with `docker logs sds-federation-local-sync` or `docker logs sds-federation-newpeer-sync`.

The lab compose file gives crc's sync
`FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS=newpeer.local=http://sds-federation-newpeer-sync:8000`.
Without it, crc couldn't check newpeer's token, because a real check only fetches public
HTTPS addresses. The setting is ignored unless `FEDERATION_REGISTRY_LOCAL_LAB` is true.

### Two sites with static peers

This tests sync between two sites without the registry:

```bash
just deploy-local-peer-2-peer   # crc on :8001, peer.local on :8002
```

```bash
just seed-peer                  # add sample documents to the peer
```

```bash
docker restart sds-federation-local-sync
```

`federation.toml` (crc) and `federation.peer.toml` (peer) must each list the other in
`[[peers]]`. Stop both sites with `just down-peer-2-peer`. The peer has no gateway, so
errors about `GATEWAY_INTERNAL_BASE_URL` in its logs are expected.

More checks, including publishing your own data: [scripts/local_e2e/README.md](../scripts/local_e2e/README.md).

### Two machines

To run the peer on a second machine with its own FQDN:

1. **On the remote machine:** set up a Traefik TLS route for the peer's FQDN, then start
   `compose.peer.remote.yaml` with `federation.peer.toml` and `.env.peer`. Copy `.env.peer`
   from `env.peer.example`. Don't use `peer.env`.
2. **On the dev machine:** run the gateway and sync, and list the peer in `[[peers]]` using its
   public `https://<fqdn>/sync`. The peer lists the dev machine the same way.
3. **Start-up order:** check that both `/sync/health` endpoints are OK, restart the peer's sync,
   then restart the dev machine's sync.

| Field | Dev machine (example) | Remote peer (example) |
|-------|-----------------------|-----------------------|
| `[site].name` | `crc` | `fed1` |
| `[site].fqdn` | `sds-dev.example.edu` | `sds-fed1.example.edu` |

### Check the export API key

```bash
TOKEN=$(grep '^FEDERATION_SYNC_DRF_TOKEN=' ../federation-shared.env | cut -d= -f2-)
curl -sS http://localhost:8000/users/get-federation-sync-api-key/ -H "Authorization: Token $TOKEN"
```

When you use the key, send it as `Authorization: Api-Key: <key>`. Note the colon after
`Api-Key`.

---

## 5. Commands

Run `just --list` for the full list. Set `SDS_ENV=local` or `SDS_ENV=production` to choose
the environment. Run `just env` to see which one is selected.

### Joining and setup

| Command | What it does |
|---------|--------------|
| `just federation-init` | Joins this site end to end. Options: `--wait`, `--wait-only`, `--skip-onboard`, `--no-browser` |
| `just federation-onboard` | Runs the setup wizard: config and starts sync |
| `just federation-preflight-apply` | Checks the site is ready to apply |
| `just federation-join-registry` | Saves the verification token and runs the preflight |
| `just federation-doctor` | Checks identity, tokens, URLs and the registry |
| `just federation-render-config` | Regenerates the config files without restarting anything |
| `just federation-fetch-registry-pubkey` | Fetches the flagship's registry public key |
| `just federation-add-peer` | Adds a static `[[peers]]` entry and restarts sync |

### Running sync

| Command | What it does |
|---------|--------------|
| `just build` / `just up` / `just down` | Builds, starts or stops the sync container |

### Testing

| Command | What it does |
|---------|--------------|
| `just e2e-registry-join` | Lab test of the full join. Options: `--keep`, `--no-build` |
| `just deploy-local-peer-2-peer` / `just down-peer-2-peer` | Starts or stops the two-site lab |
| `just seed-peer` | Adds sample documents to the lab peer |
| `just verify-federation-live` | Checks the live pipeline |
| `just simulate-redis` | Sends a test federation event |
| `just test` / `just test-regression` / `just test-integration` | Runs pytest |

### Doctor options

- Pick one check with `FEDERATION_DOCTOR_CHECK`: `preflight_apply`, `registry`, `identity` and
  others.
- Skip parts with `FEDERATION_DOCTOR_SKIP_DNS=1`, `FEDERATION_DOCTOR_SKIP_PUBLIC=1` or
  `FEDERATION_DOCTOR_SKIP_DB=1`.
- `FEDERATION_PREFLIGHT_SKIP=1` skips the preflight. Use it in the local lab only.

---

## 6. Troubleshooting

### Joining the registry

| Problem | What to check |
|---------|---------------|
| `registry_challenge` is null in the well-known file | The token is set on the **applicant's sync**, not the gateway, and sync was restarted after the change |
| Challenge mismatch | The saved token isn't the one from the application. Issue a new one on the application page, or apply again |
| `fqdn` mismatch | The application FQDN must equal `SDS_SITE_FQDN` and the `fqdn` in the well-known file |
| Verify can't fetch the well-known file | Check HTTPS, DNS and TLS from the flagship's **sync** container to the applicant |
| **Publish registry** is greyed out | Check the signing key and `[registry.publish]`. Run doctor with `FEDERATION_DOCTOR_CHECK=registry` |
| Peers don't add a new site | Was it published? Is `registry.url` right? Does the signature or fingerprint match? |
| Staff get no email on verify | Is the Celery worker running? Check the recipients (see [§3](#gateway)). It's sent once, when the status changes to `pending_approval` |
| Applicant gets no email | Is the Celery worker running? It's sent when the status becomes `published`, not at approval |
| Public key fetch fails | Check `GET https://sds.crc.nd.edu/.well-known/sds-registry/sds-registry.pub.pem`, and the fingerprint pin if you set one |
| Local lab: the FQDN doesn't resolve | Add `127.0.0.1 <fqdn>` to `/etc/hosts`, or set `FEDERATION_DOCTOR_SKIP_DNS=1` |

### Sync

| Problem | What to check |
|---------|---------------|
| Export returns `503` | Sync health URL, the API key, Redis and `FEDERATION_ENABLED` |
| Sync can't get its API key at startup | `FEDERATION_SYNC_DRF_TOKEN` is 40 characters, `init_federation_sync_token` was run, and the gateway URL is right |
| The two names don't match | Run `just federation-doctor` |
| `list-*` is empty but search has documents | The documents' `site_name` must be the **FQDN**, not the short id |
| `/sync` returns 404 publicly | Traefik needs a route in `conf.d` for your FQDN. Restart `network` after changing routes |
| Peers miss each other at startup | Restart sync, with `docker restart <sync-container>` |
| Events don't arrive | Unset `FEDERATION_EVENTS_CHANNEL`, so the channel defaults to `federation:events:<site id>` |
| A gateway code change has no effect | The gateway image contains the code. Rebuild it |
| Sync image build fails | Build from the repo root, because the image needs `common/` |

---

## 7. How it works

**Three parts:**

- **Sync** shares *metadata* about public datasets and captures, never the files. When a site
  publishes something, sync indexes it locally and tells its peers. Peers keep a read-only
  copy for search.
- **The registry** is how sites find each other. The flagship publishes a signed list of
  members (`sites.json` and its signature). Every site polls the list, checks the signature,
  and adds any site it doesn't already know.
- **Intake** is the application process on the flagship's gateway. Applicants prove they
  control their domain, and staff approve them.

```text
Applicant site                          Flagship (sds.crc.nd.edu)
--------------                          -------------------------
sync serves                             gateway: application pages + database
  /.well-known/sds-federation.json        staff approve → publish
  (includes the verification token)              |
         ^                                       v
         |                               flagship sync:
         |                                 POST /internal/registry/verify
         |                                 POST /internal/registry/publish (signs)
         +-- HTTPS fetch of the token ---- serves /.well-known/sds-registry/
                                             sites.json, .sig, sds-registry.pub.pem

Every site: poll registry → check signature → add new peers → exchange data
```

| Part | Responsible for |
|------|-----------------|
| **Flagship gateway** | Applications, the hashed token, staff pages, emails, calls to flagship sync |
| **Flagship sync** | Fetching the applicant's token, signing the registry, serving it |
| **Applicant sync** | Serving its identity and token at `/.well-known/sds-federation.json` |
| **Every site's sync** | Polling the registry, checking signatures, adding peers |

The gateway reaches sync's `/internal/registry/*` API over the Docker network, using
`FEDERATION_SYNC_ADMIN_TOKEN`.

---

## 8. Settings reference

| Setting | Where | What it does |
|---------|-------|--------------|
| `FEDERATION_REGISTRY_CHALLENGE_TOKEN` | Applicant sync (`site.env`) | The verification token served in the well-known file |
| `FEDERATION_REGISTRY_URL` | Member `site.env` | The registry each site polls |
| `FEDERATION_REGISTRY_PUBKEY_FINGERPRINT` | Member `site.env` | Optional pin for the registry public key |
| `FEDERATION_REGISTRY_PUBLISH_ENABLED` | Flagship `site.env` | Turns on registry signing |
| `FEDERATION_REGISTRY_INTAKE_ENABLED` | Flagship gateway `django.env` | Turns on the application pages |
| `FEDERATION_SYNC_INTERNAL_URL` | Flagship gateway `django.env` | Where the gateway reaches sync |
| `FEDERATION_SYNC_ADMIN_TOKEN` | `federation-shared.env` | Auth for sync's internal registry API |
| `FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS` | Flagship gateway `django.env` | Who is emailed when an application is verified |
| `FEDERATION_REGISTRY_PREFLIGHT_PUBLISH_HEALTH` | Flagship gateway `django.env` | Warns at publish time about unhealthy applicants |
| `FEDERATION_REGISTRY_LOCAL_LAB` | Lab sync only | Allows the lab-only verify shortcuts below |
| `FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS` | Lab flagship sync only | `fqdn=http://host:port,...`: where to fetch lab sites' tokens. Needs `FEDERATION_REGISTRY_LOCAL_LAB` |
| `FEDERATION_NONINTERACTIVE` | Shell, when running `just` | `1` makes every prompt take its default |
