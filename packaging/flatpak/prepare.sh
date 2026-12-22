#!/usr/bin/env bash
# Prepares the manifest for a build: the msol version, and the newest Edge
# (verified against Microsoft's repository signature by `msol edge-latest`).
#   prepare.sh <msol version> [edge version file to write]
set -euo pipefail
version="$1" edge_file="${2:-}"
here="$(cd "$(dirname "$0")" && pwd)" root="$(cd "$(dirname "$0")/../.." && pwd)"
manifest="$here/io.github.LemcheNET.msol.yml"

latest="$("$root/msol" edge-latest)"
read -r edge url sha size <<<"$latest"
[[ "$url" == https://packages.microsoft.com/* && "$sha" =~ ^[0-9a-f]{64}$ && "$size" =~ ^[0-9]+$ ]] ||
  { echo "prepare.sh: unexpected Edge details: $latest" >&2; exit 1; }
sed -i \
  -e "s|^\( *url: \)https://packages\.microsoft\.com/repos/edge/pool/.*|\1$url|" \
  -e "/filename: edge.deb/,/x-checker-data/ { s|^\( *sha256: \).*|\1$sha|; s|^\( *size: \).*|\1$size| }" \
  "$manifest"
grep -q "$sha" "$manifest" && grep -qF "$url" "$manifest" ||
  { echo "prepare.sh: the manifest was not updated" >&2; exit 1; }

echo "$version" > "$root/VERSION"
sed -i "s|<release version=\"[^\"]*\" date=\"[^\"]*\"/>|<release version=\"$version\" date=\"$(date -u +%F)\"/>|" \
  "$here/io.github.LemcheNET.msol.metainfo.xml"
[[ -z "$edge_file" ]] || echo "$edge" > "$edge_file"
echo "Prepared msol $version with Edge $edge"
