#!/usr/bin/env bash
# One command to join the SDS federation: onboard -> apply -> token -> preflight -> (wait).
set -euo pipefail

usage() {
	cat <<'EOF'
Usage: federation-init.sh [--skip-onboard] [--no-browser] [--wait]
       federation-init.sh --wait-only

  1. Configure and start federation sync for this site (onboard-site.sh).
  2. Open the registry application on the mothership with this site's details
     pre-filled. Submit it; the page shows a one-time verification token.
  3. Paste the token here (input hidden). Sync is recreated and the registry
     preflight runs.
  4. Click "Verify domain" on the application page. Staff are emailed to approve.
  5. With --wait: block until this site appears in the published registry.

After approval the site joins the mesh automatically; no manual peer config.

Options:
  --skip-onboard   Site already onboarded (site.env exists); start at step 2.
  --no-browser     Print the application URL instead of opening a browser.
  --wait           After step 4, wait until the site is published.
  --wait-only      Only wait for publication (application already verified).

Environment (unattended runs):
  FEDERATION_NONINTERACTIVE=1           take prompt defaults; requires the token below
  FEDERATION_REGISTRY_CHALLENGE_TOKEN   verification token (skips the prompt)
  FEDERATION_REGISTRY_HOST              mothership host (default sds.crc.nd.edu)
  FEDERATION_INIT_WAIT_SECS             --wait timeout (default 86400)
EOF
}

# shellcheck source=../lib/common.sh
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/../lib/common.sh"
# shellcheck source=../lib/bootstrap.sh
source "${FEDERATION_ROOT}/scripts/lib/bootstrap.sh"
federation_script_init
# shellcheck source=../lib/site_env.sh
source "${FEDERATION_ROOT}/scripts/lib/site_env.sh"
# shellcheck source=../lib/registry_join.sh
source "${FEDERATION_ROOT}/scripts/lib/registry_join.sh"

SKIP_ONBOARD=0
WAIT=0
WAIT_ONLY=0
while [[ $# -gt 0 ]]; do
	case "$1" in
	--skip-onboard) SKIP_ONBOARD=1 ;;
	--no-browser) export FEDERATION_NO_BROWSER=1 ;;
	--wait) WAIT=1 ;;
	--wait-only)
		WAIT=1
		WAIT_ONLY=1
		SKIP_ONBOARD=1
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
	shift
done

site_value() {
	local key=$1
	if [[ -n "${!key:-}" ]]; then
		printf '%s\n' "${!key}"
	else
		site_env_value "${key}"
	fi
}

if [[ "${SKIP_ONBOARD}" == "0" ]]; then
	info "Step 1/4: configure and start federation sync"
	FEDERATION_INIT_RUNNING=1 "${FEDERATION_ROOT}/scripts/bin/onboard-site.sh"
fi

require_file "$(site_env_path)"
SITE_FQDN="$(site_value SDS_SITE_FQDN)"
SITE_NAME="$(site_value SDS_SITE_NAME)"
SITE_DISPLAY_NAME="$(site_value SDS_SITE_DISPLAY_NAME)"
[[ -n "${SITE_FQDN}" && -n "${SITE_NAME}" ]] ||
	die "SDS_SITE_FQDN / SDS_SITE_NAME missing from $(site_env_path); run without --skip-onboard"

wait_for_publication() {
	local registry_url
	registry_url="$(site_value FEDERATION_REGISTRY_URL)"
	registry_url="${registry_url:-$(registry_scheme)://$(registry_host)/.well-known/sds-registry}"
	wait_until_published "${registry_url}" "${SITE_FQDN}"
	cat <<EOF

This site is published. Its sync adds every peer from the registry on the next
refresh (registry.refresh_secs, default 15 min) and peers add it the same way.
Check progress: docker logs ${SYNC_CONTAINER} 2>&1 | grep -i registry
EOF
}

if [[ "${WAIT_ONLY}" == "1" ]]; then
	wait_for_publication
	exit 0
fi

APPLY_URL="$(build_apply_url "${SITE_FQDN}" "${SITE_DISPLAY_NAME:-${SITE_NAME}}" "${SITE_NAME}")"

info "Step 2/4: submit the registry application on $(registry_host)"
cat <<EOF

  A browser window will open on $(registry_host). Sign in if asked; the form is
  pre-filled with this site's details:

    FQDN:          ${SITE_FQDN}
    Display name:  ${SITE_DISPLAY_NAME:-${SITE_NAME}}
    Site id:       ${SITE_NAME}

  Submit it. The next page shows a one-time verification token: copy it and
  come back here. Keep that page open; you will click "Verify domain" on it.

EOF
if ! open_url_in_browser "${APPLY_URL}"; then
	printf '  Open this URL in a browser:\n\n    %s\n\n' "${APPLY_URL}"
fi

info "Step 3/4: set the verification token on this site's sync"
"${FEDERATION_ROOT}/scripts/bin/federation-join-registry.sh" --site-env

info "Step 4/4: click \"Verify domain\" on the application page"
if [[ "${WAIT}" == "1" ]]; then
	if ! is_noninteractive; then
		read -rp 'Press Enter after clicking "Verify domain" to start waiting for approval... ' _ </dev/tty || true
	fi
	wait_for_publication
else
	echo "To wait for approval later: ./scripts/bin/federation-init.sh --wait-only"
fi
