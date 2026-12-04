# Federation operator runbook

Single guide for **mesh sync**, **signed registry**, and **registry intake** (apply → verify → staff publish).

Technical sync service reference (compose, auth, pytest): [federation/README.md](../README.md).

Registry signing key paths: [secrets/registry/README.md](../secrets/registry/README.md).

---

## 1. Concept

**Federation sync** shares *metadata* (datasets/captures in OpenSearch `fed-*` indexes), not file blobs. When a site publishes a public asset, it indexes locally, signals Redis, and sync notifies peers; peers index a read-only copy for search.

**Signed registry** is a separate mesh bootstrap: the mothership publishes `sites.json` + signature; member sync containers poll `/.well-known/sds-registry/` and merge peers without hand-editing every `[[peers]]` block.

**Registry intake** is gateway UI + DB on the flagship host: applicants prove DNS via well-known JSON; staff approve and publish the manifest on flagship sync.

---

## 2. Architecture

```text
Applicant site                         Mothership (e.g. sds.crc.nd.edu)
--------------                         ---------------------------------
sync serves                            gateway: intake UI + RegistryApplication DB
  GET /.well-known/sds-federation.json   staff approve / Publish registry
  (FEDERATION_REGISTRY_CHALLENGE_TOKEN)        |
         ^                                       v
         |                              flagship sync:
         |                                POST /internal/registry/verify
         |                                POST /internal/registry/publish (sign)
         +-- HTTPS well-known ------------- GET /.well-known/sds-registry/
                                              sites.json, .sig, sds-registry.pub.pem

Members: [registry] url → poll manifest → verify sig → merge peers → bootstrap
```

| Component | Owns |
|-----------|------|
| **Gateway** | Applications, challenge hash, staff UI, applicant email on **published**, HTTP client to sync |
| **Flagship sync** | Verify fetch, Ed25519 sign, manifest files, public well-known + registry URLs |
| **Applicant sync** | Site identity well-known + challenge token env |
| **All member sync** | Poll registry, trust signature, auto-add peers |

Internal API: `POST /internal/registry/*` on sync (Docker network + `FEDERATION_SYNC_ADMIN_TOKEN`). Traefik must **not** expose `/internal` on the public hostname.

---

## 3. Flagship first-time setup

Prerequisites: Traefik, gateway, federation sync on the mothership host ([federation/README.md](../README.md) production start order).

### Gateway (intake)

In `gateway/.envs/<env>/django.env`:

| Variable | Notes |
|----------|--------|
| `SDS_SITE_FQDN` | `sds.crc.nd.edu` on the mothership (peer sites use their own FQDN) |
| `FEDERATION_REGISTRY_INTAKE_ENABLED` | `true` on mothership gateway only; UI is served only for HTTP `Host: sds.crc.nd.edu` or `sds-dev.crc.nd.edu` (QA; hardcoded, not env-spoofable) |
| `FEDERATION_SYNC_INTERNAL_URL` | e.g. `http://sds-federation-prod-sync:8000` |
| `FEDERATION_REGISTRY_PREFLIGHT_PUBLISH_HEALTH` | Optional; warn if applicant `/sync/health` fails at publish; default `false` |
| `FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS` | Optional, comma-separated; who is emailed when an application reaches `pending_approval`. Unset: active staff users, then `ADMINS` |

`FEDERATION_SYNC_ADMIN_TOKEN` lives in repo-root **`federation-shared.env`** (gateway + sync compose).

### Sync (publish)

| Step | Action |
|------|--------|
| Signing key | `federation/secrets/registry/sign.pem` (see [secrets/registry/README.md](../secrets/registry/README.md)) |
| Config | `[registry.publish] enabled = true` / `FEDERATION_REGISTRY_PUBLISH_ENABLED=true` |
| Volume | Named volume for `manifest_dir` |
| Public key | `federation/certs/sds-registry.pub.pem`; optional fingerprint in `site.env` |
| Traefik | `Host()` + `/.well-known/sds-federation.json` and `/.well-known/sds-registry/*` → sync |

```bash
cd federation
uv run sds-federation-registry keygen --out-dir secrets/registry
uv run sds-federation-registry fingerprint --public-key-path certs/sds-registry.pub.pem
just federation-doctor
# or: FEDERATION_DOCTOR_CHECK=registry ./scripts/bin/federation-doctor.sh
```

---

## 4. New peer setup

Production order: **network (Traefik)** → **gateway secrets** → **`federation-onboard`** → **`federation-preflight-apply`**.

```bash
cd federation
SDS_ENV=production just federation-onboard
SDS_ENV=production just federation-preflight-apply
```

Preflight prints:

```text
Registry application FQDN (use exactly): <SDS_SITE_FQDN>
```

Use that FQDN on the mothership application form.

Onboard/render sets consumer `[registry]` when not flagship publish (`site.example.env`):

- `FEDERATION_REGISTRY_URL` — mothership registry well-known base
- Fetch verifying PEM: `just federation-fetch-registry-pubkey` (or automatic during render)
- Optional OOB pin: `FEDERATION_REGISTRY_PUBKEY_FINGERPRINT`

---

## 5. Registry join (applicant)

### One command (recommended)

```bash
cd federation
just federation-init            # onboard + apply + token + preflight
just federation-init --wait     # ...then block until approval is published
```

1. Onboards this site and starts sync (same as `just federation-onboard`; skip with `--skip-onboard`).
2. Opens the mothership apply page with **FQDN**, **display name** and **site id** pre-filled (`--no-browser` prints the URL instead). Submit; copy the one-time **verification token**.
3. Prompts for the token (input hidden), writes it to `site.env`, recreates sync, runs the registry preflight.
4. Click **Verify domain** on the application page → staff emailed → **Approve** publishes the site.
5. No `[[peers]]` edits: this site and every peer pick each other up from the signed registry on their next refresh.

Wait later with `just federation-init --wait-only`. Unattended: `FEDERATION_NONINTERACTIVE=1` plus `FEDERATION_REGISTRY_CHALLENGE_TOKEN=<token>` (prompts take their defaults).

### Apply (manual)

1. Mothership gateway → `/users/federation/registry/` → **New application**
2. **FQDN** must match applicant `SDS_SITE_FQDN` / well-known `fqdn` (doctor enforces alignment)
3. Copy the **verification token** (shown once)

### Challenge + preflight (manual)

```bash
cd federation
just federation-join-registry --site-env              # prompts for token; recreates sync; preflight
just federation-join-registry --preflight --site-env  # re-run preflight only
```

`--no-recreate` (or `--peer` / `--env-file`) only writes the token and prints the recreate command.

Local lab: add `127.0.0.1 <fqdn>` to `/etc/hosts`, or run preflight with `FEDERATION_DOCTOR_SKIP_DNS=1` (challenge check still needs sync up and well-known on `:8001` or in-container).

Lower-level: `FEDERATION_REGISTRY_CHALLENGE_TOKEN=... ./scripts/bin/set-registry-challenge.sh --site-env` (`--token` also works but lands in shell history)

| Deployment | Env file | Recreate |
|------------|----------|----------|
| Local lab | `.env.local` | `compose.local.yaml` sync service |
| Sync-only peer | `.env.peer` | `compose.peer.*.yaml` |
| Production | `site.env` | production compose sync |

Confirm:

```bash
curl -sS "https://<fqdn>/.well-known/sds-federation.json" | jq '{fqdn, registry_challenge}'
```

### Verify (UI)

Application detail → **Verify domain**. Success → **`pending_approval`** and staff are emailed (`FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS`, else active staff users, else `ADMINS`; needs Celery/mail). Staff **Approve** (see §6).

---

## 6. Staff workflow

Requires `is_staff` on flagship gateway. List: `/users/federation/registry/`.

| Status | Action |
|--------|--------|
| `pending_approval` | **Approve** (site id) or **Reject** |
| `approved` (publish failed) or re-sign manifest | **Publish registry** on the list page |

Each **Approve** automatically publishes the signed manifest (all approved + published sites), marks newly approved rows **`published`**, and emails those applicants (when Celery/mail is configured).

Leave **CA cert file** and **client cert fingerprints** blank unless a peer uses a private CA for HTTPS (see §7 troubleshooting). Break-glass: `sds-federation-registry publish` on flagship sync; reconcile DB manually.

### After approve — checklist

Use this right after staff **Approve** (or after a successful list **Publish registry**).

1. **Gateway UI** — Application detail shows **`published`** and a manifest serial. Flash text should include publish success, or **`Registry publish failed:`** (application may stay **`approved`**).
2. **Flagship sync manifest** — site appears in signed JSON:

   Production:

   ```bash
   curl -sS "https://<mothership-fqdn>/.well-known/sds-registry/sites.json" | jq '.sites[] | {name, fqdn}'
   ```

   Local lab (host port **8001**, no Traefik):

   ```bash
   curl -sS http://localhost:8001/.well-known/sds-registry/sites.json | jq '.sites[] | {name, fqdn}'
   ```

3. **Applicant email** — One message when status becomes **`published`**; skip in local lab if Celery is not running.
4. **Single-host lab** — Registry intake E2E is done when step 2 lists the site. Consumer **`[registry]`** polling is optional until you test mesh bootstrap from the manifest.
5. **Peer mesh (optional, separate)** — Static `[[peers]]` / `just deploy-local-peer-2-peer` (§8) is not required for registry approve/publish to succeed.
6. **If publish failed on approve** — Fix sync (`[registry.publish]`, `sign.pem`, `FEDERATION_SYNC_INTERNAL_URL`, `FEDERATION_SYNC_ADMIN_TOKEN` in `federation-shared.env`), then **Publish registry** on the list page.

Other members pick up the site on **`registry.refresh_secs`** when they have a consumer **`[registry]`** block (§4).

---

## 7. Commands and troubleshooting

### Just recipes (`cd federation`)

| Recipe | Purpose |
|--------|---------|
| `just federation-onboard` | Site wizard |
| `just federation-preflight-apply` | Pre-apply gate (Traefik, public URLs, registry consumer) |
| `just federation-init` | Join end to end: onboard, apply, token, preflight (`--wait`, `--wait-only`, `--skip-onboard`) |
| `just federation-join-registry` | Challenge token + post-recreate preflight |
| `just e2e-registry-join` | Lab E2E: apply → verify → approve → newpeer joins (`--keep`, `--no-build`) |
| `just federation-doctor` | Identity, token, registry, optional checks |
| `just federation-fetch-registry-pubkey` | Pull `sds-registry.pub.pem` from mothership |
| `just federation-render-config` | Templates → `site.env`, `federation.toml`, Traefik |
| `just federation-add-peer` | Static `[[peers]]` (non-registry path) |

Doctor profiles: `FEDERATION_DOCTOR_CHECK=preflight_apply`, `registry`, `identity`, etc. Skips: `FEDERATION_DOCTOR_SKIP_DNS`, `FEDERATION_DOCTOR_SKIP_PUBLIC`, `FEDERATION_PREFLIGHT_SKIP=1` (local only).

### Registry troubleshooting

| Symptom | What to check |
|---------|----------------|
| `registry_challenge` null | Token on **applicant** sync; container **recreated** after env edit |
| Challenge mismatch | Env token ≠ apply token; re-issue or re-apply |
| `fqdn` mismatch | Application FQDN ≠ `SDS_SITE_FQDN` / well-known `fqdn` |
| Verify fetch error | HTTPS/DNS/TLS from **sync** container to applicant |
| **Publish registry** disabled | Signing key, `[registry.publish]`, doctor `registry` |
| Peers missing new site | Staff did not publish; wrong `registry.url`; signature/fingerprint |
| Applicant no email | Celery worker; status must be `published` (not approve alone) |
| Staff no email on verify | Celery worker; recipients (`FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS` / staff users / `ADMINS`); sent once per transition to `pending_approval` |
| Pubkey fetch fail | `GET …/sds-registry/sds-registry.pub.pem` on mothership; fingerprint pin |

Sync mesh troubleshooting: [federation/README.md#troubleshooting](../README.md#troubleshooting).

---

## 8. Local lab

**Single machine:** `just deploy-local-peer-2-peer`, `just seed-peer` — [scripts/local_e2e/README.md](../scripts/local_e2e/README.md).

**Registry lab:** Use HTTP `Host: sds.localhost` with Django `DEBUG` for local intake UI. Same join flow; optional `FEDERATION_REGISTRY_LOCAL_LAB` on sync for verify fetch.

**Registry join E2E (no browser):** `just e2e-registry-join` starts a third site, `newpeer.local` (sync on **:8003**, `compose.newpeer.local.yaml`). That site knows only crc and polls crc's signed registry. The recipe then drives the join through the gateway's own functions:

1. Application and token
2. `set-registry-challenge.sh`
3. Verify, then the MailHog staff email (a warning only if it's missing)
4. Approve, which auto-publishes

It passes when crc adds `newpeer.local` and both site-hellos are accepted. On exit it deletes the application, republishes, and stops newpeer; `--keep` leaves them in place. To let crc verify the lab peer over Docker DNS, crc's sync gets `FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS=newpeer.local=http://sds-federation-newpeer-sync:8000`, which is ignored unless `FEDERATION_REGISTRY_LOCAL_LAB` is true. Needs the gateway stack up, a staff user, `[registry.publish]` in `federation.toml` and `secrets/registry/sign.pem`.

**Two-server peer (sync-only remote host):**

1. Remote: Traefik TLS for peer FQDN → `compose.peer.remote.yaml` + `federation.peer.toml` + `.env.peer`
2. Dev host: gateway + sync; reciprocal `[[peers]]` using public `https://<fqdn>/sync`
3. Order: both `/sync/health` OK → restart peer sync (site-hello) → restart dev sync (bootstrap `list-*`)
4. OpenSearch `site_name` in docs = **FQDN**, not short `name`

| Field | Dev (example) | Remote peer (example) |
|-------|---------------|------------------------|
| `[site].name` | `crc` | `fed1` |
| `[site].fqdn` | `sds-dev.example.edu` | `sds-fed1.example.edu` |

Use `env.peer.example` → `.env.peer`; not `peer.env`.

---

## Settings quick reference

| Setting | Where | Purpose |
|---------|--------|---------|
| `FEDERATION_REGISTRY_CHALLENGE_TOKEN` | Applicant sync env only | Well-known challenge |
| `FEDERATION_REGISTRY_URL` | Peer `site.env` | Registry poll base URL |
| `FEDERATION_REGISTRY_VERIFY_FETCH_HOSTS` | Flagship sync env, lab only | `fqdn=http://host:port,...` verify fetch map; needs `FEDERATION_REGISTRY_LOCAL_LAB` |
| `FEDERATION_REGISTRY_PUBLISH_ENABLED` | Flagship `site.env` | Signing on sync |
| `FEDERATION_REGISTRY_PREFLIGHT_PUBLISH_HEALTH` | Gateway django.env | Warn on unhealthy peer at publish |
| `FEDERATION_REGISTRY_STAFF_NOTIFY_EMAILS` | Gateway django.env | Staff recipients for pending-approval email |
