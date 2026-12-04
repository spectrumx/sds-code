#!/usr/bin/env bash
# Registry join helpers (federation-init / federation-join-registry). Requires common.sh.

# token_urlsafe(32) from the gateway: base64url, no padding.
REGISTRY_CHALLENGE_TOKEN_PATTERN='^[A-Za-z0-9_-]{20,128}$'

is_noninteractive() {
	[[ "${FEDERATION_NONINTERACTIVE:-0}" == "1" ]]
}

valid_registry_challenge_token() {
	[[ "$1" =~ ${REGISTRY_CHALLENGE_TOKEN_PATTERN} ]]
}

# Read a secret without echo. Uses $VAR when already set (CI / unattended).
ask_secret() {
	local __var=$1 __prompt=$2 __reply
	if [[ -n "${!__var:-}" ]]; then
		return 0
	fi
	if is_noninteractive || [[ ! -r /dev/tty ]]; then
		die "${__var} is required (non-interactive: export it before running)"
	fi
	read -rsp "${__prompt}: " __reply </dev/tty
	printf '\n' >/dev/tty
	printf -v "${__var}" '%s' "${__reply}"
}

url_encode() {
	python3 -c 'import sys, urllib.parse; print(urllib.parse.quote(sys.argv[1], safe=""))' "$1"
}

# Registry host the applicant applies on (default: CRC mothership).
registry_host() {
	if [[ -n "${FEDERATION_REGISTRY_HOST:-}" ]]; then
		printf '%s\n' "${FEDERATION_REGISTRY_HOST}"
	elif [[ "${SDS_ENV_TYPE:-production}" == "production" ]]; then
		printf '%s\n' "sds.crc.nd.edu"
	else
		printf '%s\n' "sds.localhost"
	fi
}

registry_scheme() {
	if [[ "${SDS_ENV_TYPE:-production}" == "production" ]]; then
		printf 'https\n'
	else
		printf 'http\n'
	fi
}

# Apply page with fqdn / display_name / proposed_site_name pre-filled.
build_apply_url() {
	local fqdn=$1 display_name=$2 site_name=$3
	local base
	base="${FEDERATION_REGISTRY_APPLY_URL:-$(registry_scheme)://$(registry_host)/users/federation/registry/apply/}"
	printf '%s?fqdn=%s&display_name=%s&proposed_site_name=%s\n' \
		"${base}" \
		"$(url_encode "${fqdn}")" \
		"$(url_encode "${display_name}")" \
		"$(url_encode "${site_name}")"
}

# Open URL in a browser when one is available; return 1 when not opened.
open_url_in_browser() {
	local url=$1
	if [[ "${FEDERATION_NO_BROWSER:-0}" == "1" ]] || is_noninteractive; then
		return 1
	fi
	case "$(uname -s)" in
	Darwin)
		command -v open >/dev/null 2>&1 && open "${url}" >/dev/null 2>&1
		;;
	*)
		[[ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]] || return 1
		command -v xdg-open >/dev/null 2>&1 && xdg-open "${url}" >/dev/null 2>&1
		;;
	esac
}

# True when the manifest JSON on stdin lists FQDN as an active site.
# Progress signal only: the sync service verifies the signature before trusting it.
manifest_lists_fqdn() {
	local fqdn=$1
	python3 -c '
import json, sys
fqdn = sys.argv[1].strip().lower().rstrip(".")
try:
    doc = json.load(sys.stdin)
except ValueError:
    sys.exit(1)
sites = doc.get("sites", []) if isinstance(doc, dict) else []
for site in sites:
    if not isinstance(site, dict):
        continue
    status = str(site.get("status", "active")).lower()
    if status == "active" and str(site.get("fqdn", "")).strip().lower().rstrip(".") == fqdn:
        sys.exit(0)
sys.exit(1)
' "${fqdn}"
}

# Poll <registry>/sites.json until FQDN appears. Default: up to 24h, every 60s.
wait_until_published() {
	local registry_url=$1 fqdn=$2
	local wait_secs=${FEDERATION_INIT_WAIT_SECS:-86400}
	local poll_secs=${FEDERATION_INIT_WAIT_POLL_SECS:-60}
	local deadline=$((SECONDS + wait_secs))
	local sites_url="${registry_url%/}/sites.json"
	info "Waiting for ${fqdn} to appear in ${sites_url} (Ctrl-C to stop; safe to re-run with --wait)"
	while ((SECONDS < deadline)); do
		if curl -fsS --max-time 10 "${sites_url}" 2>/dev/null | manifest_lists_fqdn "${fqdn}"; then
			info "${fqdn} is published in the federation registry"
			return 0
		fi
		sleep "${poll_secs}"
	done
	die "${fqdn} not published after ${wait_secs}s (still awaiting approval?)"
}

# Recreate the sync container so it picks up env changes, then wait for health.
recreate_sync_and_wait() {
	info "Recreating ${SYNC_CONTAINER} to load the verification token"
	(
		cd "${FEDERATION_ROOT}" || exit 1
		COMPOSE_FILE="${COMPOSE_FILE}" docker compose up -d --force-recreate "${SYNC_CONTAINER}"
	)
	wait_sync_operational "$(public_sync_health_url)" "public sync"
}
