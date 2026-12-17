#!/usr/bin/env bash
# Push gitignored TradingAgents secrets/state from the canonical checkout
# to peer hosts that keep ~/dev/TradingAgents updated like other ~/dev repos
# (Mac: update-dev-repos LaunchAgent; yamato: ~/.local/bin/dev-sync).
#
# Synced paths (mode 0600 for env files):
#   .env
#   state/mlx_mac_serve.env
#   state/site_install.json   (optional; skipped if missing)
#
# Does NOT sync reports/, data/, logs/, .venv/, or run artifacts.
#
# Usage (from shimazu, typically):
#   ./scripts/sync_ta_peer_secrets.sh
#   ./scripts/sync_ta_peer_secrets.sh --dry-run
#   PEERS='master@macminim4pro marckoby@yamato' ./scripts/sync_ta_peer_secrets.sh
#
# Env overrides:
#   TA_ROOT          canonical local checkout (default: repo root of this script)
#   PEERS            space-separated user@host list
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TA_ROOT="${TA_ROOT:-$ROOT}"
DRY_RUN=0
# Prefer Tailscale MagicDNS FQDN for the Mac — short name can time out on some hosts.
PEERS_DEFAULT="master@macminim4pro.brill-bicolor.ts.net marckoby@yamato"

usage() {
  sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//'
  exit "${1:-0}"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage 0 ;;
    *) echo "Unknown arg: $1" >&2; usage 1 ;;
  esac
done

PEERS="${PEERS:-$PEERS_DEFAULT}"

require_file() {
  local f="$1"
  if [[ ! -f "$f" ]]; then
    echo "missing required file: $f" >&2
    exit 1
  fi
}

require_file "$TA_ROOT/.env"
require_file "$TA_ROOT/state/mlx_mac_serve.env"
chmod 600 "$TA_ROOT/.env" "$TA_ROOT/state/mlx_mac_serve.env" 2>/dev/null || true

THIS_HOST="$(hostname -s 2>/dev/null || hostname)"

push_one() {
  local peer="$1"
  local host remote_root
  host="${peer#*@}"

  if [[ "$host" == "$THIS_HOST" || "$host" == "$(hostname -f 2>/dev/null || true)" ]]; then
    echo "skip self: $peer"
    return 0
  fi

  remote_root="$(ssh -o BatchMode=yes -o ConnectTimeout=15 "$peer" 'printf %s "$HOME/dev/TradingAgents"')"
  echo "==> $peer:$remote_root"

  ssh -o BatchMode=yes -o ConnectTimeout=15 "$peer" \
    "mkdir -p '$remote_root/state' && chmod 700 '$remote_root/state'"

  local rsync_common=(rsync -az)
  if [[ "$DRY_RUN" -eq 1 ]]; then
    rsync_common+=( --dry-run -v )
  fi

  "${rsync_common[@]}" --chmod=F600 \
    "$TA_ROOT/.env" \
    "$peer:$remote_root/.env"

  "${rsync_common[@]}" --chmod=F600 \
    "$TA_ROOT/state/mlx_mac_serve.env" \
    "$peer:$remote_root/state/mlx_mac_serve.env"

  if [[ -f "$TA_ROOT/state/site_install.json" ]]; then
    "${rsync_common[@]}" \
      "$TA_ROOT/state/site_install.json" \
      "$peer:$remote_root/state/site_install.json" || true
  fi

  if [[ "$DRY_RUN" -eq 0 ]]; then
    ssh -o BatchMode=yes -o ConnectTimeout=15 "$peer" \
      "chmod 600 '$remote_root/.env' '$remote_root/state/mlx_mac_serve.env' && \
       ls -la '$remote_root/.env' '$remote_root/state/mlx_mac_serve.env'"
  fi
}

echo "canonical: $TA_ROOT"
echo "peers: $PEERS"
[[ "$DRY_RUN" -eq 1 ]] && echo "(dry-run)"

for peer in $PEERS; do
  push_one "$peer"
done

echo "done."
