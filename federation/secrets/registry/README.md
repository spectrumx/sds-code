# Registry signing key (flagship only)

Only the flagship's sync needs this. The flagship signs the federation registry with the
private key kept here, and other sites check the signature with the matching public key.

Full setup: [Set up the flagship](../../docs/federation-operator-runbook.md#3-set-up-the-flagship).

## Files

| File | What it is | Where it goes |
|------|------------|---------------|
| `secrets/registry/sign.pem` | Private signing key. **Keep secret** | Stays here. Sync reads it at `/etc/sds/secrets/registry/sign.pem` |
| `secrets/registry/registry.pub.pem` | Public key, written next to `sign.pem` | Copy it to `certs/sds-registry.pub.pem`, which sync serves to other sites |

## Create the keys

Run this from `federation/`:

```bash
uv run sds-federation-registry keygen --out-dir secrets/registry
```

```bash
chmod 600 secrets/registry/sign.pem
```

```bash
cp secrets/registry/registry.pub.pem certs/sds-registry.pub.pem
```

Print the fingerprint so other sites can pin the key with
`FEDERATION_REGISTRY_PUBKEY_FINGERPRINT`:

```bash
uv run sds-federation-registry fingerprint --public-key-path certs/sds-registry.pub.pem
```

To keep the key somewhere else in the container, set `FEDERATION_REGISTRY_SIGNING_KEY_PATH`.

This directory is gitignored except for this README. **Never commit `sign.pem`.**
