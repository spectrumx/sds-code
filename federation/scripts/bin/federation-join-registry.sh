#!/usr/bin/env bash
# Registry join helper: set verification challenge, recreate sync, preflight, then Verify in UI.
set -euo pipefail

usage() {
	cat <<'EOF'
Usage:
  federation-join-registry.sh [--token TOKEN] [--no-recreate] (--env-file PATH | --peer | --site-env)
  federation-join-registry.sh --preflight (--env-file PATH | --peer | --site-env)

Without --token you are prompted for it (input hidden). FEDERATION_REGISTRY_CHALLENGE_TOKEN
in the environment is used when set (unattended runs).

With --site-env this also recreates the sync container, waits for it, and runs the
registry preflight; then click "Verify domain" on the application page.
--no-recreate (or --peer / --env-file) only writes the token and prints the next commands.

Examples:
  ./scripts/bin/federation-join-registry.sh --site-env
  ./scripts/bin/federation-join-registry.sh --preflight --site-env

EOF
}

# shellcheck source=../lib/common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../lib/common.sh"
# shellcheck source=../lib/registry_join.sh
source "${FEDERATION_ROOT}/scripts/lib/registry_join.sh"

SET_CHALLENGE="${FEDERATION_ROOT}/scripts/bin/set-registry-challenge.sh"
PREFLIGHT=0
RECREATE=1
CHALLENGE_ENV=""
TARGET_ARGS=()

while [[ $# -gt 0 ]]; do
	case "$1" in
	--preflight)
		PREFLIGHT=1
		shift
		;;
	--no-recreate)
		RECREATE=0
		shift
		;;
	--token)
		export FEDERATION_REGISTRY_CHALLENGE_TOKEN="${2:-}"
		shift 2
		;;
	--env-file)
		CHALLENGE_ENV="${2:-}"
		TARGET_ARGS=("$1" "${2:-}")
		shift 2
		;;
	--peer)
		CHALLENGE_ENV="${FEDERATION_ROOT}/.env.peer"
		TARGET_ARGS=("$1")
		shift
		;;
	--site-env)
		CHALLENGE_ENV="${FEDERATION_ROOT}/site.env"
		TARGET_ARGS=("$1")
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*)
		echo "Unknown argument: $1" >&2
		usage
		exit 1
		;;
	esac
done

run_preflight() {
	export FEDERATION_DOCTOR_CHALLENGE_ENV="${CHALLENGE_ENV}"
	export FEDERATION_DOCTOR_REQUIRE_CHALLENGE=1
	"${FEDERATION_ROOT}/scripts/bin/federation-doctor.sh" preflight_apply
}

if [[ "${PREFLIGHT}" == "1" ]]; then
	[[ -n "${CHALLENGE_ENV}" ]] || CHALLENGE_ENV="${FEDERATION_ROOT}/site.env"
	run_preflight
	exit 0
fi

if [[ ${#TARGET_ARGS[@]} -eq 0 ]]; then
	echo "ERROR: specify --env-file, --peer, or --site-env" >&2
	usage
	exit 1
fi

ask_secret FEDERATION_REGISTRY_CHALLENGE_TOKEN \
	"Paste the verification token from the application page (input hidden)"
export FEDERATION_REGISTRY_CHALLENGE_TOKEN

"${SET_CHALLENGE}" "${TARGET_ARGS[@]}"

case "${CHALLENGE_ENV}" in
*"site.env") PREFLIGHT_HINT="--site-env" ;;
*"\.env\.peer") PREFLIGHT_HINT="--peer" ;;
*) PREFLIGHT_HINT="--env-file ${CHALLENGE_ENV}" ;;
esac

if [[ "${RECREATE}" == "1" && "${PREFLIGHT_HINT}" == "--site-env" ]]; then
	# shellcheck source=../lib/bootstrap.sh
	source "${FEDERATION_ROOT}/scripts/lib/bootstrap.sh"
	federation_script_init
	# shellcheck source=../lib/site_env.sh
	source "${FEDERATION_ROOT}/scripts/lib/site_env.sh"
	recreate_sync_and_wait
	run_preflight
	cat <<'EOF'

Next: on the application page, click "Verify domain".
Staff are then emailed to approve. Approval publishes this site in the registry;
this site's sync picks that up on its next registry refresh and connects to every
peer on its own. No [[peers]] edits or restarts are needed.
EOF
	exit 0
fi

echo ""
echo "After recreating sync, run preflight (includes registry_challenge check):"
echo "  cd ${FEDERATION_ROOT}"
echo "  ./scripts/bin/federation-join-registry.sh --preflight ${PREFLIGHT_HINT}"
echo "Then click \"Verify domain\" on the application page."
