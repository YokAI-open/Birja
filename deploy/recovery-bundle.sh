#!/usr/bin/env bash
# Producer, canonical SQL and restore consumer are one checksummed payload.
# Versioned portfolio_payload v2 adds0020 provenance/source; v1 stays immutable.
# Older immutable bundles without that field retain their original inventory.
# Select package-v10 for 0029, package-v11 for 0031, package-v12 for 0033,
# and package-v13 for 0034.
recovery_bundle_main() {
  if [[ "${1:-}" == package ]]; then
    shift
    python3 "$(dirname "${BASH_SOURCE[0]}")/backup-snapshot.py" bundle-v2 "$@"
  elif [[ "${1:-}" == package-v13 ]]; then
    shift
    python3 "$(dirname "${BASH_SOURCE[0]}")/backup-snapshot.py" bundle-v12 "$@"
  elif [[ "${1:-}" == package-v12 ]]; then
    shift
    python3 "$(dirname "${BASH_SOURCE[0]}")/backup-snapshot.py" bundle-v11 "$@"
  elif [[ "${1:-}" == package-v11 ]]; then
    shift
    python3 "$(dirname "${BASH_SOURCE[0]}")/backup-snapshot.py" bundle-v10 "$@"
  elif [[ "${1:-}" == package-v10 ]]; then
    shift
    python3 "$(dirname "${BASH_SOURCE[0]}")/backup-snapshot.py" bundle-v9 "$@"
  else
    python3 "$(dirname "${BASH_SOURCE[0]}")/verify-restore.py" bundle "$@"
  fi
}
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
  set -Eeuo pipefail
  umask 077
  recovery_bundle_main "$@"
fi
