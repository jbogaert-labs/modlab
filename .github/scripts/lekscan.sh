#!/usr/bin/env bash
# Leak scan for this public repo (the export scan of jbogaert-labs/.github publish-to-public.yml, now run on every push):
#   1. gitleaks over every file tracked by git (secrets, keys, tokens)
#   2. internal IPs/host names (BLOCKED_PATTERNS) in every tracked file, except lines matched by .release-allow
# Locally: .github/scripts/lekscan.sh   (gitleaks is downloaded when it is not on the PATH)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
PAT="${BLOCKED_PATTERNS:-(^|[^0-9])(10\.[0-9]{1,3}|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]{1,3}\.[0-9]{1,3}|jbogaert\.be|pikaosz4|Jonasz1996}"
GL_VERSION=8.28.0
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# Only what is tracked by git (no data/, .venv/ or other local files), copied to ./export
mkdir -p "$work/export"
git ls-files -z | xargs -0 cp --parents -t "$work/export/"

GL="$(command -v gitleaks || true)"
if [ -z "$GL" ]; then
  curl -sSL "https://github.com/gitleaks/gitleaks/releases/download/v${GL_VERSION}/gitleaks_${GL_VERSION}_linux_x64.tar.gz" \
    | tar xz -C "$work" gitleaks
  GL="$work/gitleaks"
fi
"$GL" dir "$work/export" --redact --no-banner --exit-code 1 \
  || { echo "::error::gitleaks found possible secrets"; exit 1; }

rc=0; (cd "$work/export" && grep -rnIE "$PAT" .) > "$work/hits.txt" || rc=$?
[ "$rc" -le 1 ] || { echo "::error::BLOCKED_PATTERNS is not a valid regex (grep exit $rc)"; exit 1; }
sed -i 's#^\./##' "$work/hits.txt"
if [ -f .release-allow ]; then
  # drop comments and empty lines: an empty line would allow EVERYTHING
  grep -vE '^[[:space:]]*(#|$)' .release-allow > "$work/allow.txt" || true
  if [ -s "$work/allow.txt" ]; then
    rc=0; grep -vEf "$work/allow.txt" "$work/hits.txt" > "$work/hits2.txt" || rc=$?
    [ "$rc" -le 1 ] || { echo "::error::.release-allow contains an invalid regex (grep exit $rc)"; exit 1; }
    mv "$work/hits2.txt" "$work/hits.txt"
  fi
fi
if [ -s "$work/hits.txt" ]; then
  echo "::error::Internal IPs/host names found (change them or add a regex to .release-allow):"
  head -50 "$work/hits.txt"; exit 1
fi
echo "Leak scan clean"
