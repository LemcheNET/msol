#!/usr/bin/env bash
# Builds dist/msol-<version>-steamos.tar.gz. Run from the repository root:
#   VERSION=1.2.3 packaging/steamos/build.sh
set -euo pipefail
: "${VERSION:?set VERSION}"
name="msol-$VERSION-steamos"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
out="$work/$name"
mkdir -p "$out/icons" "$out/plasmoid" "$out/bash-completion" dist
cp msol msol-*.py apps.conf LICENSE README.md "$out/"
cp -r extension "$out/"
cp icons/msol.svg "$out/icons/"
cp -r packaging/plasmoid/io.github.lemchenet.msol.teams "$out/plasmoid/"
cp packaging/bash-completion/msol "$out/bash-completion/"
cp packaging/steamos/install.sh packaging/steamos/requirements.txt "$out/"
echo "$VERSION" > "$out/VERSION"
chmod 755 "$out/msol" "$out/install.sh" "$out/msol-launcher.py" "$out/msol-native-host.py" "$out/msol-open.py"
tar -C "$work" --owner=0 --group=0 -czf "dist/$name.tar.gz" "$name"
echo "dist/$name.tar.gz"
