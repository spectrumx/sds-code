#!/usr/bin/env bash
# Requires common.sh (FEDERATION_ROOT, env_value).

site_env_path() {
	printf '%s/site.env\n' "${FEDERATION_ROOT}"
}

# Value from site.env (handles double-quoted lines from write_site_env.py).
site_env_value() {
	env_value "$(site_env_path)" "$1"
}

load_site_env_file() {
	local site_env
	site_env="$(site_env_path)"
	[[ -f "${site_env}" ]] || return 0
	# shellcheck disable=SC1090
	source "${site_env}"
}

# Operator settings in site.env that a re-render must keep. Identity and the URLs derived
# from it (sync, gateway, Redis) are left out on purpose: they follow the current inputs.
SITE_ENV_RESTORED_KEYS=(
	FEDERATION_PEER_CA_PATH
	FEDERATION_REGISTRY_URL
	FEDERATION_REGISTRY_PUBLISH_ENABLED
	FEDERATION_REGISTRY_CONSUMER_ENABLED
	FEDERATION_REGISTRY_PUBKEY_PATH
	FEDERATION_REGISTRY_REFRESH_SECS
	FEDERATION_REGISTRY_WELL_KNOWN_URL
	FEDERATION_REGISTRY_PUBKEY_FINGERPRINT
)

# Restore persisted optional vars when re-rendering; never override exported identity.
load_site_env_for_render() {
	local key stored
	for key in "${SITE_ENV_RESTORED_KEYS[@]}"; do
		if [[ -n "${!key:-}" ]]; then
			continue
		fi
		stored="$(site_env_value "${key}")" || true
		[[ -n "${stored}" ]] || continue
		export "${key}=${stored}"
	done
}

load_rendered_site_env() {
	load_site_env_file
	export FEDERATION_SYNC_SERVICE_URL
}

# Host bootstrap probe (compose maps host :8001 → sync :8000). Not peer-facing HTTPS.
operator_sync_health_url() {
	if [[ -n "${FEDERATION_OPERATOR_SYNC_HEALTH_URL:-}" ]]; then
		printf '%s\n' "${FEDERATION_OPERATOR_SYNC_HEALTH_URL}"
		return 0
	fi
	printf '%s\n' "http://127.0.0.1:8001/sync/health"
}

public_sync_health_url() {
	operator_sync_health_url
}
