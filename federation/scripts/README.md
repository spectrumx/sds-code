# Federation scripts

Run these through `just` from `federation/`. `just --list` shows them all. You can also call
a script directly. The ones that take options (`federation-init`, `federation-join-registry`,
`set-registry-challenge`, `add-peer`, `e2e-registry-join`, `generate-dev-certs`) list them
with `--help`.

| Folder | Contents |
|--------|----------|
| `bin/` | Commands you run |
| `lib/` | Shared helpers that the commands load. Don't run these directly |
| `*.py` | Python helpers used by the commands |
| `local_e2e/` | [Local testing guide](local_e2e/README.md) and its example settings |

## Commands in `bin/`

| Script | `just` recipe | What it does |
|--------|---------------|--------------|
| `federation-init.sh` | `federation-init` | Joins this site end to end: setup, apply, token, preflight |
| `onboard-site.sh` | `federation-onboard` | Runs the setup wizard: config and starts sync |
| `federation-preflight-apply.sh` | `federation-preflight-apply` | Checks the site is ready to apply |
| `federation-join-registry.sh` | `federation-join-registry` | Saves the verification token and runs the preflight |
| `set-registry-challenge.sh` | (used by the two above) | Writes the verification token to an env file |
| `federation-doctor.sh` | `federation-doctor` | Checks identity, tokens, URLs and the registry |
| `render-site-config.sh` | `federation-render-config` | Regenerates config files from `templates/` |
| `fetch-registry-pubkey.sh` | `federation-fetch-registry-pubkey` | Fetches the flagship's registry public key |
| `add-peer.sh` | `federation-add-peer` | Adds a static `[[peers]]` entry |
| `deploy-local-peer-2-peer.sh` | `deploy-local-peer-2-peer` | Starts the two-site local lab |
| `e2e-registry-join.sh` | `e2e-registry-join` | Runs the local test of the full join |
| `generate-dev-certs.sh` | `gen-certs` | Creates development TLS certificates |

How and when to use them: [operator guide](../docs/federation-operator-runbook.md).
