#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [[ -f ".env" ]]; then
  set -a
  source ".env"
  set +a
fi

export_legacy_secret() {
  local name="$1" service="$2" value
  if [[ -z "${!name:-}" && -n "${USER:-}" ]] &&
    value="$(/usr/bin/security find-generic-password -a "$USER" -s "$service" -w 2>/dev/null)" &&
    [[ -n "$value" ]]; then
    export "$name=$value"
  fi
}

export_legacy_secret MINERU_API_TOKEN mineru.api.token
export_legacy_secret COMPAT_API_KEY compat.api.key

if [[ ! -f "src/litgleaner/server/static/index.html" ]]; then
  (cd web && pnpm install && pnpm build)
fi

exec uv run litgleaner serve "$@"
