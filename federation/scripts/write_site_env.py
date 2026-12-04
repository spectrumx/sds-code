#!/usr/bin/env python3
"""Write federation/site.env with double-quoted values safe for bash source and compose.

Keys this script owns are rewritten from the environment. Other assignments already in
the file (e.g. FEDERATION_REGISTRY_CHALLENGE_TOKEN from set-registry-challenge.sh) are
kept, so re-rendering never drops them.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

SITE_ENV_KEYS = (
    "SDS_SITE_NAME",
    "SDS_SITE_FQDN",
    "SDS_SITE_DISPLAY_NAME",
    "FEDERATION_SYNC_SERVICE_URL",
    "GATEWAY_INTERNAL_BASE_URL",
    "REDIS_URL",
    "FEDERATION_PEER_CA_PATH",
    "FEDERATION_REGISTRY_PUBLISH_ENABLED",
    "FEDERATION_REGISTRY_URL",
    "FEDERATION_REGISTRY_PUBKEY_PATH",
    "FEDERATION_REGISTRY_REFRESH_SECS",
    "FEDERATION_REGISTRY_CONSUMER_ENABLED",
    "FEDERATION_REGISTRY_WELL_KNOWN_URL",
    "FEDERATION_REGISTRY_PUBKEY_FINGERPRINT",
)


_ASSIGNMENT = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=")


def quote_shell_value(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("$", "\\$")
        .replace("`", "\\`")
    )
    return f'"{escaped}"'


def _foreign_assignments(existing: str) -> list[str]:
    """Assignment lines for keys this script does not own, in file order."""
    kept: list[str] = []
    for line in existing.splitlines():
        match = _ASSIGNMENT.match(line.strip())
        if match and match.group(1) not in SITE_ENV_KEYS:
            kept.append(line.strip())
    return kept


def render_site_env_lines(existing: str = "") -> list[str]:
    lines = [
        f"{key}={quote_shell_value(os.environ.get(key, ''))}" for key in SITE_ENV_KEYS
    ]
    return lines + _foreign_assignments(existing)


def write_site_env(dest: Path | str) -> None:
    path = Path(dest)
    existing = path.read_text() if path.exists() else ""
    path.write_text("\n".join(render_site_env_lines(existing)) + "\n")


def main() -> None:
    write_site_env(sys.argv[1])


if __name__ == "__main__":
    main()
