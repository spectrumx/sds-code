#!/usr/bin/env bash
# Shared helpers for federation onboarding and local p2p deploy scripts.
set -euo pipefail

if [[ -z "${FEDERATION_ROOT:-}" ]]; then
	FEDERATION_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
	export FEDERATION_ROOT
fi

# Registry public key: served by the flagship, pinned by consumers in certs/.
REGISTRY_PUBKEY_FILENAME="sds-registry.pub.pem"
# shellcheck disable=SC2034 # used by the scripts that source this file
REGISTRY_PUBKEY_CONTAINER_PATH="/etc/sds/certs/${REGISTRY_PUBKEY_FILENAME}"

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
info() { printf '==> %s\n' "$*"; }

require_file() {
	[[ -f "$1" ]] || die "missing $1"
}

is_true() {
	case "$1" in
	1 | true | True | TRUE | yes | Yes | YES) return 0 ;;
	esac
	return 1
}

is_noninteractive() {
	[[ "${FEDERATION_NONINTERACTIVE:-0}" == "1" ]]
}

container_running() {
	docker ps --format '{{.Names}}' | grep -qx -- "$1"
}

# Last KEY=value in an env file; strips the double quotes write_site_env.py adds.
env_value() {
	local file=$1 key=$2 line raw
	[[ -f "${file}" ]] || return 0
	line="$(grep -E "^${key}=" "${file}" 2>/dev/null | tail -1)" || return 0
	[[ -n "${line}" ]] || return 0
	raw="${line#*=}"
	if [[ "${raw}" == \"*\" && "${raw}" == *\" ]]; then
		raw="${raw:1:${#raw}-2}"
		raw="${raw//\\\"/\"}"
		raw="${raw//\\\\/\\}"
	fi
	printf '%s\n' "${raw}"
}

# Value of KEY in [TABLE] of a TOML file: a quoted string, or a bare word.
toml_table_value() {
	local file=$1 table=$2 key=$3
	awk -v table="[${table}]" -v key="${key}" '
		$0 == table { found = 1; next }
		/^\[/ { found = 0 }
		found && $0 ~ "^" key "[[:space:]]*=" {
			sub(/^[^=]+=[[:space:]]*/, "")
			if (sub(/^"/, "")) sub(/".*$/, ""); else sub(/[[:space:]#].*$/, "")
			print
			exit
		}' "${file}" 2>/dev/null
}

# Run CMD every INTERVAL seconds until it succeeds; fail after WAIT seconds.
poll_until() {
	local wait_secs=$1 interval=$2 deadline
	shift 2
	deadline=$((SECONDS + wait_secs))
	while ((SECONDS < deadline)); do
		"$@" && return 0
		sleep "${interval}"
	done
	return 1
}

# Prompt for VAR unless already set. FEDERATION_NONINTERACTIVE=1 takes the default.
ask() {
	local __var=$1 __prompt=$2 __default=${3:-} __reply
	if [[ -n "${!__var:-}" ]]; then
		return 0
	fi
	if is_noninteractive; then
		printf -v "${__var}" '%s' "${__default}"
		return 0
	fi
	read -rp "$(printf '%s%s: ' "${__prompt}" "${__default:+ [${__default}]}")" __reply
	printf -v "${__var}" '%s' "${__reply:-${__default}}"
}

ensure_docker_network() {
	local name=$1
	if docker network inspect "${name}" >/dev/null 2>&1; then
		return 0
	fi
	info "Creating docker network ${name}"
	docker network create --driver bridge "${name}" >/dev/null
}

wait_http_ok() {
	local url=$1 label=$2 wait_secs=${WAIT_SECS:-180}
	info "Waiting for ${label} (${url})"
	poll_until "${wait_secs}" 2 curl -fsS -o /dev/null --max-time 3 "${url}" ||
		die "${label} not healthy after ${wait_secs}s: ${url}"
	info "${label} is up"
}

# /sync/health JSON says status "ok" (not merely HTTP 200/503).
sync_health_ok() {
	curl -fsS --max-time 3 "$1" 2>/dev/null |
		grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'
}

wait_sync_operational() {
	local url=$1 label=$2 wait_secs=${WAIT_SECS:-180}
	info "Waiting for ${label} operational (${url})"
	poll_until "${wait_secs}" 2 sync_health_ok "${url}" ||
		die "${label} not operational after ${wait_secs}s: ${url}"
	info "${label} operational"
}

restart_and_wait_sync() {
	local container=$1 url=$2 label=$3
	info "Restarting ${container} so site-hello/bootstrap see a live peer"
	docker restart "${container}" >/dev/null
	wait_sync_operational "${url}" "${label}"
}
