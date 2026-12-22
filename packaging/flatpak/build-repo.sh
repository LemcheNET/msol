#!/usr/bin/env bash
# Builds the msol Flatpak repository and its one-click install file from a bundle.
#   build-repo.sh <msol.flatpak> <output dir>
# Signs it when APT_SIGNING_KEY (an armored private key, the same one the APT
# repository uses) is set. FLATPAK_URL is where <output dir> will be served.
set -euo pipefail
bundle="$1" out="$2"
here="$(cd "$(dirname "$0")" && pwd)"
url="${FLATPAK_URL:-https://products.lemche.net/msol/flatpak}"
app=io.github.LemcheNET.msol

sign=()
if [[ -n "${APT_SIGNING_KEY:-}" ]]; then
  export GNUPGHOME; GNUPGHOME="$(mktemp -d)"
  trap 'rm -rf "$GNUPGHOME"' EXIT
  gpg --batch --quiet --import <<<"$APT_SIGNING_KEY"
  fpr="$(gpg --batch --with-colons --list-secret-keys | awk -F: '/^fpr:/{print $10; exit}')"
  sign=("--gpg-sign=$fpr" "--gpg-homedir=$GNUPGHOME")
else
  echo "APT_SIGNING_KEY not set: repository left unsigned" >&2
fi

mkdir -p "$out"
ostree init --mode=archive-z2 --repo="$out/repo"
flatpak build-import-bundle "${sign[@]}" "$out/repo" "$bundle"
flatpak build-update-repo "${sign[@]}" --title=msol --default-branch=stable "$out/repo"

{
  cat <<REF
[Flatpak Ref]
Title=msol: Microsoft 365 web apps
Name=$app
Branch=stable
Url=$url/repo
SuggestRemoteName=msol
IsRuntime=false
RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo
REF
  [[ ${#sign[@]} -eq 0 ]] || echo "GPGKey=$(base64 -w0 "$here/../apt/msol-archive-keyring.gpg")"
} > "$out/msol.flatpakref"
